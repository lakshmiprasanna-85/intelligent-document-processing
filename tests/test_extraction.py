import io
import zipfile

import pymupdf
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.documents.services import create_document
from apps.processing.models import ExtractionState, JobStatus
from apps.processing.services import ExtractionError, InvalidTransition, extract_invoice_fields


pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_STORAGE_ROOT = tmp_path / "private"


def create_csv(user, text):
    return create_document(user, SimpleUploadedFile("invoice.csv", text.encode(), content_type="text/csv"))


def create_xlsx(user):
    """Small valid workbook with shared strings, sufficient to exercise our reader."""
    shared = ["invoice_number", "customer_name", "invoice_date", "total_amount", "INV-XL-1", "Acme", "2026-01-01", "45.25"]
    worksheet = '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' + "".join(
        '<row r="%s">%s</row>' % (row, "".join(f'<c r="{col}{row}" t="s"><v>{index}</v></c>' for col, index in zip("ABCD", indexes)))
        for row, indexes in ((1, range(4)), (2, range(4, 8)))
    ) + '</sheetData></worksheet>'
    shared_xml = '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' + "".join(f"<si><t>{value}</t></si>" for value in shared) + "</sst>"
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("xl/workbook.xml", "<workbook/>")
        archive.writestr("xl/sharedStrings.xml", shared_xml)
        archive.writestr("xl/worksheets/sheet1.xml", worksheet)
    return create_document(user, SimpleUploadedFile("invoice.xlsx", raw.getvalue()))


def create_pdf(user, text):
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), text)
    raw = pdf.tobytes()
    pdf.close()
    return create_document(user, SimpleUploadedFile("invoice.pdf", raw, content_type="application/pdf"))


def test_valid_csv_is_extracted_and_completed(uploader):
    document = create_csv(uploader, "invoice_number,customer_name,invoice_date,total_amount\nINV-43,Acme Ltd,05/12/2026,1250.50\n")
    job = extract_invoice_fields(document.jobs.first(), actor=uploader)
    assert job.status == JobStatus.COMPLETED
    fields = {field.name: field for field in job.extracted_fields.all()}
    assert fields["invoice_date"].normalized_value == "2026-12-05"
    assert fields["total_amount"].normalized_value == "1250.50"
    assert all(field.state == ExtractionState.OK for field in fields.values())


def test_missing_values_require_review(uploader):
    document = create_csv(uploader, "invoice_number,customer_name\nINV-77,Acme\n")
    job = extract_invoice_fields(document.jobs.first())
    assert job.status == JobStatus.NEEDS_REVIEW
    assert job.extracted_fields.get(name="invoice_date").state == ExtractionState.MISSING


def test_duplicate_invoice_number_is_scoped_to_owner(uploader, other_uploader):
    first = create_csv(uploader, "invoice_number,customer_name,invoice_date,total_amount\nINV-99,Acme,2026-01-01,1\n")
    extract_invoice_fields(first.jobs.first())
    second = create_csv(uploader, "invoice_number,customer_name,invoice_date,total_amount\nINV-99,Acme,2026-01-01,2\n")
    job = extract_invoice_fields(second.jobs.first())
    assert job.status == JobStatus.NEEDS_REVIEW
    assert job.extracted_fields.get(name="invoice_number").state == ExtractionState.DUPLICATE

    other = create_csv(other_uploader, "invoice_number,customer_name,invoice_date,total_amount\nINV-99,Other,2026-01-01,3\n")
    other_job = extract_invoice_fields(other.jobs.first())
    assert other_job.status == JobStatus.COMPLETED
    assert other_job.extracted_fields.get(name="invoice_number").state == ExtractionState.OK


def test_xlsx_is_extracted(uploader):
    job = extract_invoice_fields(create_xlsx(uploader).jobs.first())
    assert job.status == JobStatus.COMPLETED
    assert job.extracted_fields.get(name="invoice_number").normalized_value == "INV-XL-1"


def test_pdf_uses_pymupdf_and_does_not_confuse_invoice_date_with_number(uploader):
    document = create_pdf(uploader, "Invoice Date: 05/12/2026\nInvoice No: INV-PDF-7\nCustomer: Acme Ltd\nGrand Total: 99.50")
    job = extract_invoice_fields(document.jobs.first())
    fields = {field.name: field for field in job.extracted_fields.all()}
    assert fields["invoice_number"].value == "INV-PDF-7"
    assert fields["invoice_number"].source == "PyMuPDF text"
    assert fields["invoice_date"].normalized_value == "2026-12-05"


@pytest.mark.parametrize(
    "date_value,amount,state_name",
    [("2040-01-01", "10", "invoice_date"), ("not-a-date", "ten", "invoice_date")],
)
def test_malformed_values_need_review(uploader, date_value, amount, state_name):
    document = create_csv(uploader, f"invoice_number,customer_name,invoice_date,total_amount\nINV-BAD,Acme,{date_value},{amount}\n")
    job = extract_invoice_fields(document.jobs.first())
    assert job.status == JobStatus.NEEDS_REVIEW
    assert job.extracted_fields.get(name=state_name).state == ExtractionState.MALFORMED
    if amount == "ten":
        assert job.extracted_fields.get(name="total_amount").state == ExtractionState.MALFORMED


def test_non_queued_job_cannot_be_extracted(uploader):
    job = extract_invoice_fields(create_csv(uploader, "invoice_number,customer_name,invoice_date,total_amount\nINV-1,Acme,2026-01-01,1\n").jobs.first())
    with pytest.raises(InvalidTransition):
        extract_invoice_fields(job)


def test_failure_status_and_log_persist_after_extraction_error(uploader, monkeypatch):
    document = create_csv(uploader, "invoice_number,customer_name,invoice_date,total_amount\nINV-FAIL,Acme,2026-01-01,1\n")
    monkeypatch.setattr("apps.processing.services._extract_fields", lambda *_: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(ExtractionError):
        extract_invoice_fields(document.jobs.first())
    job = document.jobs.get()
    assert job.status == JobStatus.FAILED
    assert "Extraction failed" in job.error_message
    assert job.logs.filter(level="error").exists()


def test_other_uploader_gets_404_from_extract_page_and_api(client, uploader, other_uploader, login):
    document = create_csv(uploader, "invoice_number,customer_name,invoice_date,total_amount\nINV-1,Acme,2026-01-01,1\n")
    login(other_uploader)
    assert client.post(reverse("document_extract", args=[document.pk])).status_code == 404
    assert client.post(reverse("api_document_extract", args=[document.pk])).status_code == 404


def test_extract_page_handles_document_without_job(client, uploader, login):
    document = create_csv(uploader, "invoice_number,customer_name,invoice_date,total_amount\nINV-1,Acme,2026-01-01,1\n")
    document.jobs.all().delete()
    login(uploader)
    response = client.post(reverse("document_extract", args=[document.pk]), follow=True)
    assert response.status_code == 200
    assert b"No processing job exists" in response.content


def test_detail_shows_confidence_as_percentage(client, uploader, login):
    document = create_csv(uploader, "invoice_number,customer_name,invoice_date,total_amount\nINV-1,Acme,2026-01-01,1\n")
    extract_invoice_fields(document.jobs.first())
    login(uploader)
    response = client.get(reverse("document_detail", args=[document.pk]))
    assert b"98%" in response.content
