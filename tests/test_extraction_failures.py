"""Unreadable files must end as a failed job with a clear message, never a 500."""
import pymupdf
import pytest
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.documents.services import create_document
from apps.processing.models import JobStatus
from apps.processing.services import ExtractionError, extract_invoice_fields

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_STORAGE_ROOT = tmp_path / "private"


def create_corrupt_pdf(user):
    """A file with a valid %PDF- signature (so upload accepts it) but an unreadable body."""
    raw = b"%PDF-1.4\nthis is not a real pdf body\n%%EOF\n"
    return create_document(user, SimpleUploadedFile("broken.pdf", raw, content_type="application/pdf"))


def test_corrupt_pdf_raises_extraction_error_and_marks_job_failed(uploader):
    job = create_corrupt_pdf(uploader).jobs.first()
    with pytest.raises(ExtractionError):
        extract_invoice_fields(job)
    job.refresh_from_db()
    assert job.status == JobStatus.FAILED
    assert "Extraction failed" in job.error_message
    assert job.logs.filter(level="error").exists()


def test_corrupt_pdf_page_reports_extraction_failed_instead_of_500(client, uploader, login):
    document = create_corrupt_pdf(uploader)
    login(uploader)
    response = client.post(reverse("document_extract", args=[document.pk]), follow=True)
    assert response.status_code == 200
    assert b"Extraction failed" in response.content
    assert document.jobs.get().status == JobStatus.FAILED


def test_corrupt_pdf_api_returns_422_with_stable_code(client, uploader, login):
    document = create_corrupt_pdf(uploader)
    login(uploader)
    response = client.post(reverse("api_document_extract", args=[document.pk]))
    assert response.status_code == 422
    assert response.json()["code"] == "extraction_failed"
    assert response.json()["status"] == JobStatus.FAILED
    assert document.jobs.get().status == JobStatus.FAILED


def test_failed_job_can_be_retried_once_the_file_is_readable(client, uploader, login):
    document = create_corrupt_pdf(uploader)
    login(uploader)
    assert client.post(reverse("document_extract", args=[document.pk]), follow=True).status_code == 200
    assert document.jobs.get().status == JobStatus.FAILED

    readable = pymupdf.open()
    page = readable.new_page()
    page.insert_text((72, 72), "Invoice No: INV-RETRY-1\nCustomer: Acme Ltd\nInvoice Date: 05/12/2026\nGrand Total: 12.00")
    document.file.save("invoice.pdf", ContentFile(readable.tobytes()), save=True)
    readable.close()

    response = client.post(reverse("document_extract", args=[document.pk]), follow=True)
    assert response.status_code == 200
    job = document.jobs.get()
    # PDF text is extracted at 0.72 confidence, so the retry lands in review rather than completed.
    assert job.status == JobStatus.NEEDS_REVIEW
    assert job.attempts == 2
    assert job.extracted_fields.get(name="invoice_number").value == "INV-RETRY-1"


def test_retry_limit_is_reported_instead_of_crashing(client, uploader, login):
    document = create_corrupt_pdf(uploader)
    login(uploader)
    for _ in range(3):
        client.post(reverse("document_extract", args=[document.pk]), follow=True)
    assert document.jobs.get().status == JobStatus.FAILED

    response = client.post(reverse("document_extract", args=[document.pk]), follow=True)
    assert response.status_code == 200
    assert b"Retry limit" in response.content
