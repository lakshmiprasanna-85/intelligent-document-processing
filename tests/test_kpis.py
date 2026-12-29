"""KPI definitions in docs/kpis.md, checked against a small known scenario."""
import json
from io import StringIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command

from apps.documents.services import create_document
from apps.processing.kpis import compute_kpis, format_value
from apps.processing.review import review_extraction
from apps.processing.services import ExtractionError, extract_invoice_fields

pytestmark = pytest.mark.django_db

GOOD = "invoice_number,customer_name,invoice_date,total_amount\nINV-K-1,Acme Traders,2026-01-05,100\n"
INCOMPLETE = "invoice_number,customer_name,invoice_date,total_amount\nINV-K-2,Acme Traders,,\n"
CORRECTIONS = {"invoice_number": "INV-K-2", "customer_name": "Acme Traders", "invoice_date": "2026-02-03", "total_amount": "150.75"}
BAD_PDF = b"%PDF-1.4\nthis is not a real pdf body\n%%EOF\n"


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_STORAGE_ROOT = tmp_path / "private"


def kpis():
    return {kpi.key: kpi for kpi in compute_kpis()}


def upload(user, name, raw):
    return create_document(user, SimpleUploadedFile(name, raw if isinstance(raw, bytes) else raw.encode()))


def test_an_empty_system_reports_na_not_zero_percent():
    values = kpis()
    assert values["jobs_processed"].value == 0
    for key in ["straight_through_rate", "review_rate", "failure_rate", "retry_rate", "extraction_time",
                "review_turnaround", "correction_rate", "task_success_rate"]:
        assert values[key].value is None and format_value(values[key]) == "n/a"


def test_rates_match_a_known_scenario(uploader):
    extract_invoice_fields(upload(uploader, "clean.csv", GOOD).jobs.get())  # straight through
    reviewed = upload(uploader, "partial.csv", INCOMPLETE).jobs.get()
    extract_invoice_fields(reviewed)  # needs review
    review_extraction(reviewed, CORRECTIONS)  # a reviewer fixes 2 of 4 fields
    with pytest.raises(ExtractionError):
        extract_invoice_fields(upload(uploader, "broken.pdf", BAD_PDF).jobs.get())  # fails

    values = kpis()
    assert values["jobs_processed"].value == 3
    assert values["straight_through_rate"].value == pytest.approx(1 / 3)
    assert values["review_rate"].value == pytest.approx(1 / 3)
    assert values["failure_rate"].value == pytest.approx(1 / 3)
    assert values["retry_rate"].value == 0
    assert values["correction_rate"].value == pytest.approx(0.5)
    assert values["extraction_time"].value >= 0
    assert values["review_turnaround"].value >= 0


def test_retries_are_counted(uploader):
    job = upload(uploader, "broken.pdf", BAD_PDF).jobs.get()
    from apps.processing.services import extract_or_retry

    for _ in range(2):
        with pytest.raises(ExtractionError):
            extract_or_retry(job)
        job.refresh_from_db()
    assert kpis()["retry_rate"].value == 1


def test_duplicate_invoice_numbers_are_counted(uploader):
    extract_invoice_fields(upload(uploader, "a.csv", GOOD).jobs.get())
    second = upload(uploader, "b.csv", GOOD.replace("Acme Traders", "Other Co"))
    extract_invoice_fields(second.jobs.get())
    assert kpis()["duplicates_flagged"].value == 1


def test_command_prints_a_table_and_json(uploader):
    extract_invoice_fields(upload(uploader, "clean.csv", GOOD).jobs.get())
    table = StringIO()
    call_command("kpi_report", stdout=table)
    assert "Straight-through rate" in table.getvalue() and "100.0%" in table.getvalue()

    raw = StringIO()
    call_command("kpi_report", "--json", stdout=raw)
    assert json.loads(raw.getvalue())["jobs_processed"] == 1
