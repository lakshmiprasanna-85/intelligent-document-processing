from apps.documents.selectors import documents_visible_to
from apps.processing.models import JobStatus, ProcessingJob

from .models import ScheduledTask, TaskRun


def tasks_visible_to(user):
    queryset = ScheduledTask.objects.select_related("owner")
    return queryset if user.role == "admin" else queryset.filter(owner=user)


def runs_visible_to(user):
    queryset = TaskRun.objects.select_related("owner", "scheduled_task")
    return queryset if user.role == "admin" else queryset.filter(owner=user)


def failed_jobs_visible_to(user):
    """Jobs whose latest state is 'failed', limited to documents the user may see."""
    return (
        ProcessingJob.objects.filter(document__in=documents_visible_to(user), status=JobStatus.FAILED)
        .select_related("document", "document__owner")
        .order_by("-finished_at", "-id")
    )
