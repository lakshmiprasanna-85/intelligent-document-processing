"""Operational KPIs, computed from the job table, its log and the task history.

Everything here is read-only. Definitions are written down in docs/kpis.md; keep the two in step.
A rate is None (shown as "n/a") when its denominator is zero, never 0%, so an empty system is not mistaken for a perfect one.
"""
import re
import statistics
from dataclasses import dataclass

from apps.automation.models import TaskRun
from apps.reports.models import Report

from .models import ExtractedField, ExtractionState, JobLog, JobStatus, ProcessingJob

ENTERED_REVIEW = "-> needs_review"
EXTRACTED_PREFIX = "Extracted "
CORRECTIONS = re.compile(r"corrections to (\d+) of (\d+) fields")


@dataclass(frozen=True)
class Kpi:
    key: str
    label: str
    value: float | int | None
    unit: str  # "%", "s", "count"
    detail: str = ""


def _rate(part, whole):
    return None if not whole else part / whole


def _mean(values):
    return statistics.fmean(values) if values else None


def compute_kpis():
    jobs = ProcessingJob.objects.filter(attempts__gte=1)
    processed = jobs.count()
    reviewed_ids = JobLog.objects.filter(message__contains=ENTERED_REVIEW).values("job_id")

    completed = jobs.filter(status=JobStatus.COMPLETED)
    straight_through = completed.exclude(pk__in=reviewed_ids).count()
    entered_review = jobs.filter(pk__in=reviewed_ids).count()
    failed = jobs.filter(status=JobStatus.FAILED).count()
    retried = jobs.filter(attempts__gt=1).count()

    # Extraction time: from the start of the latest attempt to its "Extracted N fields" log line.
    extraction_seconds = []
    for job in jobs.exclude(started_at=None):
        logged = (
            JobLog.objects.filter(job=job, message__startswith=EXTRACTED_PREFIX, created_at__gte=job.started_at)
            .order_by("-created_at")
            .values_list("created_at", flat=True)
            .first()
        )
        if logged:
            extraction_seconds.append((logged - job.started_at).total_seconds())

    # Review turnaround: from entering review to completion, for jobs a reviewer finished.
    turnaround_seconds = []
    for job in completed.filter(pk__in=reviewed_ids).exclude(finished_at=None):
        entered = (
            JobLog.objects.filter(job=job, message__contains=ENTERED_REVIEW)
            .order_by("-created_at")
            .values_list("created_at", flat=True)
            .first()
        )
        if entered and job.finished_at >= entered:
            turnaround_seconds.append((job.finished_at - entered).total_seconds())

    # Corrections: "Reviewer saved corrections to N of 4 fields." is written on every review save.
    saves = changed = checked = 0
    for message in JobLog.objects.filter(message__startswith="Reviewer saved corrections").values_list("message", flat=True):
        match = CORRECTIONS.search(message)
        if match:
            saves += 1
            changed += int(match.group(1))
            checked += int(match.group(2))

    duplicates = ExtractedField.objects.filter(
        name=ExtractedField.Name.INVOICE_NUMBER, state=ExtractionState.DUPLICATE
    ).count()
    task_runs = TaskRun.objects.exclude(status=TaskRun.Status.RUNNING)
    task_ok = task_runs.filter(status=TaskRun.Status.SUCCEEDED).count()

    return [
        Kpi("jobs_processed", "Jobs processed", processed, "count", "Jobs that have been attempted at least once."),
        Kpi("straight_through_rate", "Straight-through rate", _rate(straight_through, processed), "%",
            "Completed without ever needing review."),
        Kpi("review_rate", "Review rate", _rate(entered_review, processed), "%", "Jobs that needed a human at least once."),
        Kpi("failure_rate", "Failure rate", _rate(failed, processed), "%", "Jobs whose latest state is failed."),
        Kpi("retry_rate", "Retry rate", _rate(retried, processed), "%", "Jobs that needed more than one attempt."),
        Kpi("extraction_time", "Mean extraction time", _mean(extraction_seconds), "s", "Start of the latest attempt to extracted fields."),
        Kpi("review_turnaround", "Mean review turnaround", _mean(turnaround_seconds), "s", "Entering review to completion."),
        Kpi("correction_rate", "Field correction rate", _rate(changed, checked), "%",
            f"Fields a reviewer changed, over fields shown, across {saves} review save(s)."),
        Kpi("duplicates_flagged", "Duplicate invoice numbers flagged", duplicates, "count", "Current duplicate flags."),
        Kpi("task_success_rate", "Scheduled task success rate", _rate(task_ok, task_runs.count()), "%", "Finished task runs that succeeded."),
        Kpi("reports_generated", "Reports generated", Report.objects.count(), "count", "Excel and PDF reports, all users."),
    ]


def format_value(kpi):
    if kpi.value is None:
        return "n/a"
    if kpi.unit == "%":
        return f"{kpi.value * 100:.1f}%"
    if kpi.unit == "s":
        return f"{kpi.value:.2f} s"
    return str(kpi.value)
