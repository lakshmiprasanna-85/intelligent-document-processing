"""Decides whether extraction runs in the background (Celery) or inline in the request."""
import logging

from django.conf import settings

from apps.processing.models import JobStatus
from apps.processing.services import transition

from . import tasks

logger = logging.getLogger(__name__)


def background_enabled():
    return bool(settings.BACKGROUND_JOBS_ENABLED and tasks.process_job is not None)


def try_enqueue(job, actor=None):
    """
    Queue the job for a Celery worker. Returns True when it was queued.

    Returns False when background processing is off or the broker is unreachable, so
    the caller extracts inline exactly as before and the person is never left waiting
    on a job that nobody will pick up.
    """
    if not background_enabled() or job.status not in (JobStatus.QUEUED, JobStatus.FAILED):
        return False
    if job.status == JobStatus.FAILED:
        job = transition(job, JobStatus.QUEUED, actor=actor)  # may raise InvalidTransition at the retry limit
    try:
        tasks.process_job.delay(job.pk, actor.pk if actor else None)
    except Exception:
        logger.exception("Could not reach the task queue; processing job %s inline instead.", job.pk)
        return False
    return True
