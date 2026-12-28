import csv

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.audit.models import AuditEvent
from apps.audit.services import record_event

from . import services
from .forms import ScheduledTaskForm
from .queue import background_enabled
from .selectors import failed_jobs_visible_to, runs_visible_to, tasks_visible_to


@login_required
def automation_home(request):
    form = ScheduledTaskForm()
    return render(request, "automation/home.html", {
        "form": form,
        "tasks": tasks_visible_to(request.user),
        "runs": runs_visible_to(request.user)[:50],
        "background": background_enabled(),
    })


@login_required
@require_POST
def task_create(request):
    form = ScheduledTaskForm(request.POST)
    if not form.is_valid():
        return render(request, "automation/home.html", {
            "form": form, "tasks": tasks_visible_to(request.user),
            "runs": runs_visible_to(request.user)[:50], "background": background_enabled(),
        }, status=400)
    task = form.save(commit=False)
    task.owner = request.user
    task.save()
    record_event(request.user, AuditEvent.Action.CREATE, "ScheduledTask", task.pk, {"task": task.task})
    messages.success(request, f"Scheduled task '{task.name}' created. It first runs on the next scheduler check.")
    return redirect("automation_home")


def _own_task(request, pk):
    return get_object_or_404(tasks_visible_to(request.user), pk=pk)


@login_required
@require_POST
def task_toggle(request, pk):
    task = _own_task(request, pk)
    task.enabled = not task.enabled
    if task.enabled:
        task.next_run_at = timezone.now()
    task.save(update_fields=["enabled", "next_run_at"])
    record_event(request.user, AuditEvent.Action.UPDATE, "ScheduledTask", task.pk, {"enabled": task.enabled})
    messages.success(request, f"'{task.name}' is now {'enabled' if task.enabled else 'paused'}.")
    return redirect("automation_home")


@login_required
@require_POST
def task_run_now(request, pk):
    task = _own_task(request, pk)
    run = services.run_now(task, request.user)
    level = messages.success if run.status == run.Status.SUCCEEDED else messages.error
    level(request, run.message or run.error)
    return redirect("automation_home")


@login_required
@require_POST
def task_delete(request, pk):
    task = _own_task(request, pk)
    record_event(request.user, AuditEvent.Action.DELETE, "ScheduledTask", task.pk, {"name": task.name})
    task.delete()
    messages.success(request, "Scheduled task deleted. Its run history is kept.")
    return redirect("automation_home")


@login_required
def error_report(request):
    return render(request, "automation/errors.html", {
        "failed_jobs": failed_jobs_visible_to(request.user)[:200],
        "failed_runs": runs_visible_to(request.user).filter(status="failed")[:50],
    })


def _safe(value):
    """Spreadsheet programs run text that starts with = + - @ as a formula, so defuse it."""
    value = "" if value is None else str(value)
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


@login_required
def error_report_csv(request):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="error-report.csv"'
    writer = csv.writer(response)
    writer.writerow(["Document", "Owner", "Attempts", "Failed at", "Error"])
    for job in failed_jobs_visible_to(request.user):
        writer.writerow([_safe(job.document.original_name), _safe(job.document.owner.username), job.attempts,
                         job.finished_at.isoformat() if job.finished_at else "", _safe(job.error_message)])
    record_event(request.user, AuditEvent.Action.DOWNLOAD, "ErrorReport", "")
    return response
