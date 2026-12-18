import pytest

from evaluation.cases import CASES
from evaluation.runner import report, run_cases, summary

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_STORAGE_ROOT = tmp_path / "private"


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
