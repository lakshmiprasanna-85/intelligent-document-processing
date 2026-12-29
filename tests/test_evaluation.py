import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.documents.services import create_document
from apps.processing.models import ExtractedField, ExtractionState, JobStatus
from apps.processing.services import extract_invoice_fields
from evaluation.cases import CASES
from evaluation.runner import (
    MIN_CHECK_ACCURACY,
    CaseResult,
    FieldResult,
    accuracy_by_field,
    accuracy_by_reader,
    case_totals,
    meets_threshold,
    overall_accuracy,
    report,
    run_cases,
    summary,
)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_STORAGE_ROOT = tmp_path / "private"


def _csv_upload(invoice, total):
    text = (
        "invoice_number,customer_name,invoice_date,total_amount\n"
        f"{invoice},Acme Traders,2026-01-05,{total}\n"
    )
    return SimpleUploadedFile("invoice.csv", text.encode(), content_type="text/csv")


def test_evaluation_set_matches_every_expected_value(uploader):
    results = run_cases(uploader)
    # Cases skipped for lack of Tesseract are not failures; only real mismatches are.
    failures = [result for result in results if result.mismatches]
    assert not failures, report(results)
    matched, checked = summary(results)
    assert matched == checked


def test_evaluation_set_covers_every_supported_input_type():
    assert {case.kind for case in CASES} == {"csv", "xlsx", "pdf", "scan_pdf", "png"}


def test_evaluation_set_covers_both_outcomes():
    assert {case.expected_status for case in CASES} == {"completed", "needs_review"}


def test_ocr_cases_are_skipped_when_tesseract_is_missing(uploader, monkeypatch):
    monkeypatch.setattr("evaluation.runner.ocr_available", lambda: False)
    results = run_cases(uploader)
    skipped = [result.name for result in results if result.skipped]
    assert sorted(skipped) == ["png-scan", "scanned-pdf"]
    assert all(result.passed for result in results if not result.skipped)


def test_check_accuracy_above_the_release_gate(uploader):
    results = run_cases(uploader)
    assert overall_accuracy(results) >= MIN_CHECK_ACCURACY
    assert meets_threshold(results)
    passed, total = case_totals(results)
    assert passed == total


def test_accuracy_is_reported_per_field_and_per_reader(uploader):
    results = run_cases(uploader)
    by_field = accuracy_by_field(results)
    assert set(by_field) == {"invoice_number", "customer_name", "invoice_date", "total_amount"}
    assert all(matched == checked for matched, checked in by_field.values())

    by_reader = accuracy_by_reader(results)
    assert set(by_reader) <= {"csv", "xlsx", "pdf", "scan_pdf", "png"}
    assert all(matched == checked for matched, checked in by_reader.values())


def test_release_gate_rejects_a_mismatch():
    """The gate must fail on a single wrong field, not just on low accuracy."""
    good = CaseResult(
        "good", kind="csv", status="completed", fields=[FieldResult("invoice_number", "A", "A")]
    )
    bad = CaseResult(
        "bad", kind="csv", status="completed", fields=[FieldResult("invoice_number", "A", "B")]
    )
    assert meets_threshold([good])
    assert not meets_threshold([good, bad])


def test_skipped_cases_do_not_count_against_the_gate():
    skipped = CaseResult("scan", kind="png", skipped="Tesseract is not installed")
    good = CaseResult(
        "good", kind="csv", status="completed", fields=[FieldResult("invoice_number", "A", "A")]
    )
    assert meets_threshold([good, skipped])
    assert case_totals([good, skipped]) == (1, 1)


def test_report_contains_accuracy_sections(uploader):
    text = report(run_cases(uploader))
    assert "accuracy by field" in text
    assert "accuracy by reader" in text


def test_duplicate_invoice_number_is_flagged_for_review(uploader):
    first = create_document(uploader, _csv_upload("INV-DUP-1", "10.00"))
    extract_invoice_fields(first.jobs.first(), actor=uploader)

    second = create_document(uploader, _csv_upload("INV-DUP-1", "20.00"))
    job = extract_invoice_fields(second.jobs.first(), actor=uploader)

    field = job.extracted_fields.get(name=ExtractedField.Name.INVOICE_NUMBER)
    assert field.state == ExtractionState.DUPLICATE
    assert job.status == JobStatus.NEEDS_REVIEW
