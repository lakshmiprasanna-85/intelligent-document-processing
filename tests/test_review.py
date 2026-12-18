"""The review screen: correct fields on a needs_review job, then complete it."""
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.audit.models import AuditEvent
from apps.documents.services import create_document
from apps.processing.models import ExtractionState, JobStatus
from apps.processing.review import MANUAL_CONFIDENCE, review_extraction
from apps.processing.services import InvalidTransition, extract_invoice_fields

pytestmark = pytest.mark.django_db

# Missing invoice date and amount, so extraction lands in needs_review.
INCOMPLETE_CSV = "invoice_number,customer_name,invoice_date,total_amount\nINV-R-1,Acme Traders,,\n"

CORRECTIONS = {
    "invoice_number": "INV-R-1",
    "customer_name": "Acme Traders",
    "invoice_date": "2026-02-03",
    "total_amount": "150.75",
}


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_STORAGE_ROOT = tmp_path / "private"


def create_document_with_job(user, text, name="invoice.csv"):
    document = create_document(user, SimpleUploadedFile(name, text.encode(), content_type="text/csv"))
    return document, extract_invoice_fields(document.jobs.first(), actor=user)


def create_review_job(user, text=INCOMPLETE_CSV, name="invoice.csv"):
    document, job = create_document_with_job(user, text, name)
    assert job.status == JobStatus.NEEDS_REVIEW
    return document, job


def test_review_screen_lists_the_extracted_fields(client, uploader, login):
    document, job = create_review_job(uploader)
    login(uploader)
    response = client.get(reverse("job_review", args=[document.pk, job.pk]))
    assert response.status_code == 200
    assert b"INV-R-1" in response.content
    assert b"Save and mark completed" in response.content


def test_corrections_are_saved_with_manual_source_and_complete_the_job(uploader):
    document, job = create_review_job(uploader)
    result = review_extraction(job, CORRECTIONS, actor=uploader, complete=True)
    assert result.blocking == []
    assert result.job.status == JobStatus.COMPLETED
    job.refresh_from_db()
    assert job.status == JobStatus.COMPLETED
    date_field = job.extracted_fields.get(name="invoice_date")
    assert date_field.value == "2026-02-03"
    assert date_field.normalized_value == "2026-02-03"
    assert date_field.source == "Manual review"
    assert date_field.confidence == MANUAL_CONFIDENCE
    assert job.extracted_fields.get(name="total_amount").normalized_value == "150.75"
    assert job.logs.filter(message__contains="Reviewer saved corrections").exists()
    assert AuditEvent.objects.filter(action=AuditEvent.Action.UPDATE, entity_id=str(job.pk)).exists()


def test_saving_without_completing_keeps_the_job_in_review(uploader):
    document, job = create_review_job(uploader)
    result = review_extraction(job, {**CORRECTIONS, "invoice_date": ""}, actor=uploader, complete=False)
    assert result.job.status == JobStatus.NEEDS_REVIEW
    job.refresh_from_db()
    assert job.status == JobStatus.NEEDS_REVIEW
    assert job.extracted_fields.get(name="total_amount").value == "150.75"


def test_completion_is_blocked_while_a_required_field_is_missing(uploader):
    document, job = create_review_job(uploader)
    result = review_extraction(job, {**CORRECTIONS, "invoice_date": ""}, actor=uploader, complete=True)
    assert result.blocking == ["invoice_date"]
    job.refresh_from_db()
    assert job.status == JobStatus.NEEDS_REVIEW
    assert job.logs.filter(level="warning", message__contains="Invoice date").exists()


def test_malformed_corrections_are_flagged_and_block_completion(uploader):
    document, job = create_review_job(uploader)
    result = review_extraction(job, {**CORRECTIONS, "invoice_date": "31/02/2026"}, actor=uploader)
    assert result.blocking == ["invoice_date"]
    field = job.extracted_fields.get(name="invoice_date")
    assert field.state == ExtractionState.MALFORMED
    assert field.normalized_value == ""


def test_duplicate_invoice_number_blocks_completion(uploader):
    create_document_with_job(
        uploader, "invoice_number,customer_name,invoice_date,total_amount\nINV-DUP-1,Other,2026-01-01,10\n"
    )
    document, job = create_review_job(uploader, name="second.csv")
    result = review_extraction(job, {**CORRECTIONS, "invoice_number": "INV-DUP-1"}, actor=uploader)
    assert result.blocking == ["invoice_number"]
    assert job.extracted_fields.get(name="invoice_number").state == ExtractionState.DUPLICATE


def test_page_flow_saves_and_marks_completed(client, uploader, login):
    document, job = create_review_job(uploader)
    login(uploader)
    response = client.post(
        reverse("job_review", args=[document.pk, job.pk]), {**CORRECTIONS, "action": "complete"}, follow=True
    )
    assert response.status_code == 200
    job.refresh_from_db()
    assert job.status == JobStatus.COMPLETED
    assert b"marked completed" in response.content


def test_page_flow_reports_fields_that_block_completion(client, uploader, login):
    document, job = create_review_job(uploader)
    login(uploader)
    response = client.post(
        reverse("job_review", args=[document.pk, job.pk]), {**CORRECTIONS, "invoice_date": "", "action": "complete"}, follow=True
    )
    assert response.status_code == 200
    assert b"Invoice date" in response.content
    assert job.extracted_fields.get(name="invoice_number").value == "INV-R-1"


def test_review_of_a_completed_job_redirects_with_an_error(client, uploader, login):
    document, job = create_review_job(uploader)
    review_extraction(job, CORRECTIONS, actor=uploader, complete=True)
    login(uploader)
    response = client.get(reverse("job_review", args=[document.pk, job.pk]), follow=True)
    assert response.status_code == 200
    assert b"Only jobs awaiting review can be corrected" in response.content


def test_completed_job_cannot_be_corrected_again(uploader):
    document, job = create_review_job(uploader)
    review_extraction(job, CORRECTIONS, actor=uploader, complete=True)
    with pytest.raises(InvalidTransition):
        review_extraction(job, CORRECTIONS, actor=uploader)


def test_other_uploader_cannot_open_the_review_screen(client, uploader, other_uploader, login):
    document, job = create_review_job(uploader)
    login(other_uploader)
    response = client.get(reverse("job_review", args=[document.pk, job.pk]))
    assert response.status_code == 404


def test_reviewer_can_review_someone_elses_job(client, uploader, reviewer, login):
    document, job = create_review_job(uploader)
    login(reviewer)
    response = client.get(reverse("job_review", args=[document.pk, job.pk]))
    assert response.status_code == 200
