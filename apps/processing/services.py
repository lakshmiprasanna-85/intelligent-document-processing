"""Job lifecycle rules. All status changes go through `transition`."""
import logging

from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.audit.services import record_event

from .models import JobLog, JobStatus, ProcessingJob

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3


class InvalidTransition(Exception):
    pass


def add_log(job, message, level=JobLog.Level.INFO):
    return JobLog.objects.create(job=job, level=level, message=message[:500])


def create_job(document, actor=None):
    job = ProcessingJob.objects.create(document=document)
    add_log(job, "Job created and queued.")
    record_event(actor, AuditEvent.Action.CREATE, "ProcessingJob", job.pk, {"document": str(document.pk)})
    return job


@transaction.atomic
def transition(job, new_status, actor=None, error=""):
    job = ProcessingJob.objects.select_for_update().get(pk=job.pk)
    old = job.status
    if not job.can_transition_to(new_status):
        raise InvalidTransition(f"Cannot move a job from '{old}' to '{new_status}'.")
    if old == JobStatus.FAILED and new_status == JobStatus.QUEUED and job.attempts >= MAX_ATTEMPTS:
        raise InvalidTransition(f"Retry limit of {MAX_ATTEMPTS} attempts reached.")

    now = timezone.now()
    if new_status == JobStatus.PROCESSING:
        job.attempts += 1
        job.started_at = now
        job.finished_at = None
        job.error_message = ""
    if new_status == JobStatus.QUEUED:
        job.error_message = ""
    if new_status in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED):
        job.finished_at = now
    if new_status == JobStatus.FAILED:
        job.error_message = error[:2000]
    job.status = new_status
    job.save()

    level = JobLog.Level.ERROR if new_status == JobStatus.FAILED else JobLog.Level.INFO
    add_log(job, f"Status changed: {old} -> {new_status}." + (f" {error}" if error else ""), level)
    record_event(actor, AuditEvent.Action.STATUS_CHANGE, "ProcessingJob", job.pk, {"from": old, "to": new_status})
    logger.info("job %s: %s -> %s", job.pk, old, new_status)
    return job
