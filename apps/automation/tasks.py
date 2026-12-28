"""Celery tasks. Celery is optional: without it (or without a broker) these are never queued."""
import logging

from django.contrib.auth import get_user_model

from apps.processing.models import JobStatus, ProcessingJob
from apps.processing.services import MAX_ATTEMPTS, ExtractionError, InvalidTransition, extract_or_retry

try:
    from celery import shared_task
except ImportError:  # pragma: no cover - exercised only when Celery is not installed
    shared_task = None

logger = logging.getLogger(__name__)
RETRY_BACKOFF_SECONDS = 60

if shared_task:

    @shared_task(bind=True, max_retries=MAX_ATTEMPTS - 1)
    def process_job(self, job_id, actor_id=None):
        """Extract one document. A failed attempt is retried with a growing delay, up to MAX_ATTEMPTS."""
        job = ProcessingJob.objects.filter(pk=job_id).first()
        if job is None or job.status not in (JobStatus.QUEUED, JobStatus.FAILED):
            return "skipped"
        actor = get_user_model().objects.filter(pk=actor_id).first() if actor_id else None
        try:
            extract_or_retry(job, actor=actor)
        except InvalidTransition:
            return "skipped"
        except ExtractionError:
            job.refresh_from_db()
            if job.attempts < MAX_ATTEMPTS and self.request.retries < self.max_retries:
                raise self.retry(countdown=RETRY_BACKOFF_SECONDS * job.attempts)
            return "failed"
        return "done"

    @shared_task
    def run_due_tasks_task():
        """Called by Celery beat every minute; the same work `manage.py run_scheduled_tasks` does."""
        from .services import run_due_tasks

        return len(run_due_tasks())
else:
    process_job = None
    run_due_tasks_task = None
