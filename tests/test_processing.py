import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.documents.services import create_document
from apps.processing.models import JobStatus
from apps.processing.services import MAX_ATTEMPTS, InvalidTransition, transition

pytestmark = pytest.mark.django_db
PDF = b"%PDF-1.4\n%%EOF\n"


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_STORAGE_ROOT = tmp_path / "private"


@pytest.fixture
def job(uploader):
    return create_document(uploader, SimpleUploadedFile("a.pdf", PDF)).jobs.get()


def test_upload_creates_queued_job_with_log(job):
    assert job.status == JobStatus.QUEUED
    assert job.logs.count() == 1


def test_happy_path(job):
    job = transition(job, JobStatus.PROCESSING)
    assert job.attempts == 1 and job.started_at
    job = transition(job, JobStatus.NEEDS_REVIEW)
    job = transition(job, JobStatus.COMPLETED)
    assert job.finished_at


@pytest.mark.parametrize("target", [JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.NEEDS_REVIEW])
def test_invalid_transitions_rejected_from_queued(job, target):
    with pytest.raises(InvalidTransition):
        transition(job, target)


def test_completed_is_final(job):
    for s in (JobStatus.PROCESSING, JobStatus.COMPLETED):
        job = transition(job, s)
    with pytest.raises(InvalidTransition):
        transition(job, JobStatus.QUEUED)


def test_failure_records_error_and_retry_is_limited(job):
    for _ in range(MAX_ATTEMPTS):
        job = transition(job, JobStatus.PROCESSING)
        job = transition(job, JobStatus.FAILED, error="boom")
        assert job.error_message == "boom"
        if job.attempts < MAX_ATTEMPTS:
            job = transition(job, JobStatus.QUEUED)
    with pytest.raises(InvalidTransition):
        transition(job, JobStatus.QUEUED)
