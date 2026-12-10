import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.documents.services import create_document
from apps.processing.models import ExtractionState, JobStatus
from apps.processing.services import extract_invoice_fields


pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_STORAGE_ROOT = tmp_path / "private"


def create_csv(user, text):
    return create_document(user, SimpleUploadedFile("invoice.csv", text.encode(), content_type="text/csv"))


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


def test_duplicate_invoice_number_is_flagged(uploader, other_uploader):
    first = create_csv(uploader, "invoice_number,customer_name,invoice_date,total_amount\nINV-99,Acme,2026-01-01,1\n")
    extract_invoice_fields(first.jobs.first())
    second = create_csv(other_uploader, "invoice_number,customer_name,invoice_date,total_amount\nINV-99,Other,2026-01-01,2\n")
    job = extract_invoice_fields(second.jobs.first())
    assert job.status == JobStatus.NEEDS_REVIEW
    assert job.extracted_fields.get(name="invoice_number").state == ExtractionState.DUPLICATE
