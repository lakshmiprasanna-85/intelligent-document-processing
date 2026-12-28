from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.reports.models import ReportFormat


class TaskKind(models.TextChoices):
    PROCESS_PENDING = "process_pending", "Process queued documents (and retry failed ones)"
    GENERATE_REPORT = "generate_report", "Generate a report"


class ScheduledTask(models.Model):
    """A recurring task. It runs with its owner's permissions, so it only ever sees their documents."""

    class Interval(models.IntegerChoices):
        QUARTER_HOUR = 15, "Every 15 minutes"
        HOURLY = 60, "Every hour"
        DAILY = 1440, "Every day"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="scheduled_tasks")
    name = models.CharField(max_length=80)
    task = models.CharField(max_length=30, choices=TaskKind.choices)
    report_format = models.CharField(max_length=10, choices=ReportFormat.choices, blank=True)
    interval_minutes = models.PositiveIntegerField(choices=Interval.choices, default=Interval.DAILY)
    enabled = models.BooleanField(default=True)
    next_run_at = models.DateTimeField(default=timezone.now, db_index=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "id"]

    def __str__(self):
        return self.name


class TaskRun(models.Model):
    """One execution of a task: the processing history people look at when something goes wrong."""

    class Trigger(models.TextChoices):
        SCHEDULE = "schedule", "Schedule"
        MANUAL = "manual", "Run now"

    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    scheduled_task = models.ForeignKey(ScheduledTask, null=True, blank=True, on_delete=models.SET_NULL, related_name="runs")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="task_runs")
    task = models.CharField(max_length=30, choices=TaskKind.choices)
    trigger = models.CharField(max_length=10, choices=Trigger.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING, db_index=True)
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    processed = models.PositiveIntegerField(default=0)
    failed = models.PositiveIntegerField(default=0)
    message = models.CharField(max_length=300, blank=True)
    error = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-started_at", "-id"]

    @property
    def duration_seconds(self):
        return (self.finished_at - self.started_at).total_seconds() if self.finished_at else None
