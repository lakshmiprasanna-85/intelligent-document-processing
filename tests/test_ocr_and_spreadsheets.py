import io
from datetime import date

import pymupdf
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook

from apps.documents.services import create_document
from apps.processing.models import ExtractionState, JobStatus
from apps.processing.ocr import ocr_available
from apps.processing.services import OCR_CONFIDENCE, extract_invoice_fields

pytestmark = pytest.mark.django_db

requires_ocr = pytest.mark.skipif(not ocr_available(), reason="Tesseract is not installed")

INVOICE_TEXT = "Invoice No: INV-SCAN-1\nCustomer: Acme Ltd\nInvoice Date: 05/12/2026\nGrand Total: 99.50"


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_STORAGE_ROOT = tmp_path / "private"


def render_png(text=INVOICE_TEXT, dpi=200):
    """A page of text rasterised to PNG, i.e. what a scanner would produce."""
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), text, fontsize=13)
    png = page.get_pixmap(dpi=dpi).tobytes("png")
    document.close()
    return png


def create_png(user, name="scan.png"):
    return create_document(user, SimpleUploadedFile(name, render_png(), content_type="image/png"))


def create_scanned_pdf(user):
    """A PDF that only contains an image, so it has no text layer."""
    document = pymupdf.open()
    page = document.new_page()
    page.insert_image(page.rect, stream=render_png())
    # deflate keeps the embedded image inside the 10 MB upload limit
    raw = document.tobytes(garbage=4, deflate=True)
    document.close()
    return create_document(user, SimpleUploadedFile("scan.pdf", raw, content_type="application/pdf"))


def create_xlsx(user, rows, name="invoice.xlsx"):
    workbook = Workbook()
    sheet = workbook.active
    for row in rows:
        sheet.append(list(row))
    buffer = io.BytesIO()
    workbook.save(buffer)
    return create_document(user, SimpleUploadedFile(name, buffer.getvalue()))


@requires_ocr
def test_scanned_pdf_is_read_with_ocr_and_sent_to_review(uploader):
    job = extract_invoice_fields(create_scanned_pdf(uploader).jobs.first(), actor=uploader)
    fields = {field.name: field for field in job.extracted_fields.all()}
    assert job.status == JobStatus.NEEDS_REVIEW
    assert fields["invoice_number"].value == "INV-SCAN-1"
    assert fields["invoice_number"].source == "Tesseract OCR"
    assert fields["invoice_number"].confidence == OCR_CONFIDENCE
    assert fields["invoice_date"].normalized_value == "2026-12-05"
    assert fields["total_amount"].normalized_value == "99.50"
    assert fields["customer_name"].state == ExtractionState.LOW_CONFIDENCE


@requires_ocr
def test_png_upload_is_read_with_ocr(uploader):
    job = extract_invoice_fields(create_png(uploader).jobs.first(), actor=uploader)
    fields = {field.name: field for field in job.extracted_fields.all()}
    assert job.status == JobStatus.NEEDS_REVIEW
    assert fields["invoice_number"].value == "INV-SCAN-1"
    assert fields["invoice_number"].source == "Tesseract OCR"


@requires_ocr
def test_pdf_with_a_text_layer_is_not_ocred(uploader):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), INVOICE_TEXT, fontsize=13)
    raw = document.tobytes()
    document.close()
    job = extract_invoice_fields(
        create_document(uploader, SimpleUploadedFile("text.pdf", raw, content_type="application/pdf")).jobs.first()
    )
    assert job.extracted_fields.get(name="invoice_number").source == "PyMuPDF text"


def test_scan_without_tesseract_falls_back_to_review(uploader, monkeypatch):
    """A machine without the tesseract binary must still extract, just without OCR."""
    monkeypatch.setenv("PATH", "")
    job = extract_invoice_fields(create_scanned_pdf(uploader).jobs.first(), actor=uploader)
    assert job.status == JobStatus.NEEDS_REVIEW
    assert job.extracted_fields.get(name="invoice_number").state == ExtractionState.MISSING


def test_image_without_tesseract_falls_back_to_review(uploader, monkeypatch):
    monkeypatch.setenv("PATH", "")
    job = extract_invoice_fields(create_png(uploader).jobs.first(), actor=uploader)
    assert job.status == JobStatus.NEEDS_REVIEW
    assert all(field.state == ExtractionState.MISSING for field in job.extracted_fields.all())


def test_xlsx_typed_cells_are_normalized(uploader):
    document = create_xlsx(
        uploader,
        [
            ("Invoice No", "Client", "Date", "Total"),
            ("INV-XL-9", "Blue Orchard Ltd", date(2026, 1, 9), 845.0),
        ],
    )
    job = extract_invoice_fields(document.jobs.first(), actor=uploader)
    fields = {field.name: field for field in job.extracted_fields.all()}
    assert job.status == JobStatus.COMPLETED
    assert fields["invoice_date"].normalized_value == "2026-01-09"
    assert fields["total_amount"].normalized_value == "845.00"
    assert fields["invoice_number"].source == "Excel column 'Invoice No'"


def test_xlsx_ignores_formulas_and_empty_cells(uploader):
    document = create_xlsx(
        uploader,
        [
            ("invoice_number", "customer_name", "invoice_date", "total_amount"),
            ("INV-XL-10", "Acme", "2026-02-02", "=1+1"),
        ],
    )
    job = extract_invoice_fields(document.jobs.first(), actor=uploader)
    # A formula cell has no cached value, so the amount is treated as missing, not invented.
    assert job.extracted_fields.get(name="total_amount").state == ExtractionState.MISSING


def test_xlsx_with_only_headers_requires_review(uploader):
    document = create_xlsx(uploader, [("invoice_number", "customer_name")])
    job = extract_invoice_fields(document.jobs.first(), actor=uploader)
    assert job.status == JobStatus.NEEDS_REVIEW
    assert job.extracted_fields.count() == 4
