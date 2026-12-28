"""Background and scheduled work. Every task runs as a user, so it only touches what that user may see."""
import logging
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from apps.documents.selectors import documents_visible_to
from apps.processing.models import JobStatus, ProcessingJob
from apps.processing.services import MAX_ATTEMPTS, ExtractionError, InvalidTransition, extract_or_retry
from apps.reports.services import generate_report

from .models import ScheduledTask, TaskKind, TaskRun

logger = logging.getLogger(__name__)
MAX_JOBS_PER_RUN = 50
UNEXPECTED_ERROR = "The task stopped unexpectedly. Details are in the application log."


def retry_delay(attempts):
    """Failed jobs wait longer after each attempt (5, 10 minutes by default)."""
    return timedelta(minutes=settings.RETRY_BACKOFF_MINUTES * max(attempts, 1))


def _jobs_to_process(user, now):
    candidates = (
        ProcessingJob.objects.filter(document__in=documents_visible_to(user))
        .filter(Q(status=JobStatus.QUEUED) | Q(status=JobStatus.FAILED, attempts__lt=MAX_ATTEMPTS))
        .select_related("document")
        .order_by("created_at", "id")
    )
    selected = []
    for job in candidates:
        if job.status == JobStatus.FAILED and (job.finished_at is None or job.finished_at + retry_delay(job.attempts) > now):
            continue  # still inside its back-off window
        selected.append(job)
        if len(selected) == MAX_JOBS_PER_RUN:
            break
    return selected


def process_pending(user, now=None):
    """Run every queued job, and retry failed jobs that are past their back-off. Returns (done, failed)."""
    now = now or timezone.now()
    done = failed = 0
    for job in _jobs_to_process(user, now):
        try:
            extract_or_retry(job, actor=user)
            done += 1
        except ExtractionError:
            failed += 1
        except InvalidTransition:
            logger.info("Skipping job %s: it changed state before it could be processed.", job.pk)
    return done, failed


def execute(task, user, trigger, scheduled=None, report_format="", now=None):
    """Run one task and record the outcome. Never raises: a broken task must not stop the scheduler."""
    run = TaskRun.objects.create(
        scheduled_task=scheduled, owner=user, task=task, trigger=trigger, started_at=now or timezone.now()
    )
    try:
        if task == TaskKind.PROCESS_PENDING:
            run.processed, run.failed = process_pending(user, now)
            run.message = f"Processed {run.processed + run.failed} job(s): {run.processed} extracted, {run.failed} failed."
        elif task == TaskKind.GENERATE_REPORT:
            report = generate_report(user, report_format or "xlsx")
            run.processed = report.record_count
            run.message = f"Generated {report.original_name} with {report.record_count} completed invoice(s)."
        else:
            raise ValueError(f"Unknown task: {task}")
        run.status = TaskRun.Status.SUCCEEDED
    except Exception:
        logger.exception("Task %s failed for %s", task, user)
        run.status = TaskRun.Status.FAILED
        run.error = UNEXPECTED_ERROR
    run.finished_at = timezone.now()
    run.save()
    return run


def run_now(scheduled, user):
    return execute(scheduled.task, scheduled.owner, TaskRun.Trigger.MANUAL, scheduled, scheduled.report_format)


def run_due_tasks(now=None):
    """Run every enabled schedule that is due. Safe to call from several workers at once."""
    now = now or timezone.now()
    runs = []
    for scheduled in ScheduledTask.objects.filter(enabled=True, next_run_at__lte=now).select_related("owner"):
        next_run = now + timedelta(minutes=scheduled.interval_minutes)
        # Claim the slot first: whichever caller moves next_run_at wins, the others skip it.
        claimed = ScheduledTask.objects.filter(pk=scheduled.pk, next_run_at=scheduled.next_run_at).update(
            next_run_at=next_run, last_run_at=now
        )
        if claimed:
            runs.append(execute(scheduled.task, scheduled.owner, TaskRun.Trigger.SCHEDULE, scheduled, scheduled.report_format, now))
    return runs
