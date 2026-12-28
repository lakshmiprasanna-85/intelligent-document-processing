"""Scheduled tasks, run history, retries and the Celery hand-off."""
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.automation import queue, services
from apps.automation.models import ScheduledTask, TaskKind, TaskRun
from apps.documents.services import create_document
from apps.processing.models import JobStatus
from apps.processing.services import MAX_ATTEMPTS
from apps.reports.models import Report

pytestmark = pytest.mark.django_db

GOOD_CSV = b"invoice_number,customer_name,invoice_date,total_amount\nINV-1,Acme Traders,2026-01-05,1200.5\n"
BAD_PDF = b"%PDF-1.4\nthis is not a real pdf body\n%%EOF\n"


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_STORAGE_ROOT = tmp_path / "private"
    settings.RETRY_BACKOFF_MINUTES = 5


def good_document(user, name="a.csv", raw=GOOD_CSV):
    return create_document(user, SimpleUploadedFile(name, raw))


def bad_document(user, name="broken.pdf"):
    return create_document(user, SimpleUploadedFile(name, BAD_PDF, content_type="application/pdf"))


def make_task(user, task=TaskKind.PROCESS_PENDING, minutes=60, **extra):
    return ScheduledTask.objects.create(owner=user, name="Nightly", task=task, interval_minutes=minutes, **extra)


# --- process_pending: queued work and retries -----------------------------------

def test_process_pending_extracts_queued_jobs_and_counts_failures(uploader):
    good = good_document(uploader)
    bad = bad_document(uploader)
    done, failed = services.process_pending(uploader)
    assert (done, failed) == (1, 1)
    assert good.jobs.get().status == JobStatus.COMPLETED
    assert bad.jobs.get().status == JobStatus.FAILED


def test_failed_jobs_wait_for_the_back_off_before_a_retry(uploader):
    document = bad_document(uploader)
    services.process_pending(uploader)
    job = document.jobs.get()
    assert job.attempts == 1

    services.process_pending(uploader, now=timezone.now() + timedelta(minutes=4))
    job.refresh_from_db()
    assert job.attempts == 1  # still inside the 5 minute window

    services.process_pending(uploader, now=timezone.now() + timedelta(minutes=6))
    job.refresh_from_db()
    assert job.attempts == 2


def test_retries_stop_after_the_maximum_number_of_attempts(uploader):
    document = bad_document(uploader)
    moment = timezone.now()
    for round_number in range(MAX_ATTEMPTS + 3):
        services.process_pending(uploader, now=moment + timedelta(hours=round_number + 1))
    job = document.jobs.get()
    assert job.attempts == MAX_ATTEMPTS and job.status == JobStatus.FAILED


def test_process_pending_only_touches_documents_the_user_can_see(uploader, other_uploader):
    mine = good_document(uploader, "mine.csv")
    theirs = good_document(other_uploader, "theirs.csv", GOOD_CSV.replace(b"INV-1", b"INV-2"))
    services.process_pending(uploader)
    assert mine.jobs.get().status == JobStatus.COMPLETED
    assert theirs.jobs.get().status == JobStatus.QUEUED


def test_reviewer_scope_covers_every_document(uploader, other_uploader, reviewer):
    good_document(uploader, "a.csv")
    good_document(other_uploader, "b.csv", GOOD_CSV.replace(b"INV-1", b"INV-2"))
    assert services.process_pending(reviewer) == (2, 0)


# --- run history ------------------------------------------------------------------

def test_every_run_is_recorded_with_a_readable_summary(uploader):
    good_document(uploader)
    bad_document(uploader)
    run = services.execute(TaskKind.PROCESS_PENDING, uploader, TaskRun.Trigger.MANUAL)
    assert run.status == TaskRun.Status.SUCCEEDED and run.finished_at
    assert (run.processed, run.failed) == (1, 1)
    assert "1 extracted, 1 failed" in run.message


def test_unexpected_errors_are_recorded_without_leaking_details(uploader, monkeypatch):
    def explode(*args, **kwargs):
        raise RuntimeError("secret path /srv/private/x")

    monkeypatch.setattr(services, "process_pending", explode)
    run = services.execute(TaskKind.PROCESS_PENDING, uploader, TaskRun.Trigger.MANUAL)
    assert run.status == TaskRun.Status.FAILED
    assert run.error == services.UNEXPECTED_ERROR and "secret" not in run.error


def test_report_task_generates_a_report_for_its_owner(uploader):
    good_document(uploader)
    services.process_pending(uploader)
    run = services.execute(TaskKind.GENERATE_REPORT, uploader, TaskRun.Trigger.MANUAL, report_format="pdf")
    assert run.status == TaskRun.Status.SUCCEEDED and run.processed == 1
    report = Report.objects.get()
    assert report.format == "pdf" and report.owner == uploader


# --- scheduler --------------------------------------------------------------------

def test_due_tasks_run_once_and_are_rescheduled(uploader):
    task = make_task(uploader, minutes=60)
    now = timezone.now()
    runs = services.run_due_tasks(now)
    assert len(runs) == 1 and runs[0].trigger == TaskRun.Trigger.SCHEDULE and runs[0].scheduled_task == task
    task.refresh_from_db()
    assert task.last_run_at == now and task.next_run_at == now + timedelta(minutes=60)
    assert services.run_due_tasks(now + timedelta(minutes=30)) == []
    assert len(services.run_due_tasks(now + timedelta(minutes=61))) == 1


def test_paused_and_future_tasks_are_skipped(uploader):
    make_task(uploader, enabled=False)
    ScheduledTask.objects.create(owner=uploader, name="Later", task=TaskKind.PROCESS_PENDING,
                                 next_run_at=timezone.now() + timedelta(days=1))
    assert services.run_due_tasks() == []


def test_a_failing_task_does_not_stop_the_others(uploader, other_uploader, monkeypatch):
    make_task(uploader)
    second = make_task(other_uploader)
    real = services.process_pending

    def flaky(user, now=None):
        if user == uploader:
            raise RuntimeError("boom")
        return real(user, now)

    monkeypatch.setattr(services, "process_pending", flaky)
    runs = services.run_due_tasks()
    assert sorted(run.status for run in runs) == ["failed", "succeeded"]
    assert second.runs.get().status == TaskRun.Status.SUCCEEDED


def test_management_command_runs_due_tasks(uploader, capsys):
    good_document(uploader)
    make_task(uploader)
    call_command("run_scheduled_tasks")
    assert "Process queued documents" in capsys.readouterr().out
    assert TaskRun.objects.count() == 1


# --- pages ------------------------------------------------------------------------

def test_pages_require_login(client):
    for name in ["automation_home", "error_report", "error_report_csv"]:
        response = client.get(reverse(name))
        assert response.status_code == 302 and "/accounts/login/" in response["Location"]
    assert client.post(reverse("task_create")).status_code == 302


def test_create_run_pause_and_delete_a_task_through_the_pages(client, uploader, login):
    login(uploader)
    response = client.post(reverse("task_create"), {"name": "Nightly PDF", "task": "generate_report",
                                                    "report_format": "pdf", "interval_minutes": 1440}, follow=True)
    assert b"Nightly PDF" in response.content
    task = ScheduledTask.objects.get()
    assert task.owner == uploader and task.report_format == "pdf"

    client.post(reverse("task_run_now", args=[task.pk]), follow=True)
    assert task.runs.get().trigger == TaskRun.Trigger.MANUAL

    client.post(reverse("task_toggle", args=[task.pk]))
    task.refresh_from_db()
    assert not task.enabled

    client.post(reverse("task_delete", args=[task.pk]))
    assert not ScheduledTask.objects.exists() and TaskRun.objects.count() == 1  # history is kept


def test_a_report_task_needs_a_format_and_other_tasks_ignore_it(client, uploader, login):
    login(uploader)
    response = client.post(reverse("task_create"), {"name": "x", "task": "generate_report", "interval_minutes": 60})
    assert response.status_code == 400 and not ScheduledTask.objects.exists()
    client.post(reverse("task_create"), {"name": "y", "task": "process_pending", "report_format": "pdf", "interval_minutes": 60})
    assert ScheduledTask.objects.get().report_format == ""


def test_users_cannot_touch_each_others_tasks_but_admins_can(client, uploader, other_uploader, admin_user, login):
    task = make_task(uploader)
    login(other_uploader)
    for name in ["task_toggle", "task_run_now", "task_delete"]:
        assert client.post(reverse(name, args=[task.pk])).status_code == 404
    assert b"Nightly" not in client.get(reverse("automation_home")).content
    client.logout()
    login(admin_user)
    assert b"Nightly" in client.get(reverse("automation_home")).content


def test_get_requests_cannot_change_tasks(client, uploader, login):
    task = make_task(uploader)
    login(uploader)
    assert client.get(reverse("task_delete", args=[task.pk])).status_code == 405


# --- error report -------------------------------------------------------------------

def test_error_report_lists_only_visible_failed_documents(client, uploader, other_uploader, login):
    bad_document(uploader, "mine.pdf")
    bad_document(other_uploader, "theirs.pdf")
    good_document(uploader)
    services.process_pending(uploader)
    services.process_pending(other_uploader)
    login(uploader)
    page = client.get(reverse("error_report")).content
    assert b"mine.pdf" in page and b"theirs.pdf" not in page and b"a.csv" not in page


def test_error_report_csv_downloads_and_defuses_formulas(client, uploader, login):
    bad_document(uploader, "=HYPERLINK(1).pdf")
    services.process_pending(uploader)
    login(uploader)
    response = client.get(reverse("error_report_csv"))
    body = response.content.decode()
    assert response["Content-Type"].startswith("text/csv") and "attachment" in response["Content-Disposition"]
    assert "'=HYPERLINK(1).pdf" in body and "Extraction failed" in body


# --- Celery hand-off ----------------------------------------------------------------

@pytest.fixture
def eager_celery(settings):
    pytest.importorskip("celery")
    from config.celery import app

    settings.BACKGROUND_JOBS_ENABLED = True
    app.conf.task_always_eager = True
    app.conf.task_eager_propagates = False
    yield app
    app.conf.task_always_eager = False


def test_without_a_broker_extraction_stays_inline(settings, uploader):
    settings.BACKGROUND_JOBS_ENABLED = False
    job = good_document(uploader).jobs.get()
    assert queue.try_enqueue(job, uploader) is False
    job.refresh_from_db()
    assert job.status == JobStatus.QUEUED


def test_enqueued_jobs_are_processed_by_the_task(eager_celery, uploader):
    job = good_document(uploader).jobs.get()
    assert queue.try_enqueue(job, uploader) is True
    job.refresh_from_db()
    assert job.status == JobStatus.COMPLETED


def test_a_failing_job_is_retried_by_the_task_up_to_the_limit(eager_celery, uploader):
    job = bad_document(uploader).jobs.get()
    assert queue.try_enqueue(job, uploader) is True
    job.refresh_from_db()
    assert job.status == JobStatus.FAILED and job.attempts == MAX_ATTEMPTS


def test_an_unreachable_broker_falls_back_to_inline(eager_celery, uploader, monkeypatch):
    from apps.automation import tasks

    def refuse(*args, **kwargs):
        raise ConnectionError("redis is down")

    monkeypatch.setattr(tasks.process_job, "delay", refuse)
    job = good_document(uploader).jobs.get()
    assert queue.try_enqueue(job, uploader) is False
    job.refresh_from_db()
    assert job.status == JobStatus.QUEUED  # the caller now extracts inline


def test_extract_page_and_api_queue_in_background_mode(eager_celery, client, uploader, login):
    document = good_document(uploader)
    login(uploader)
    response = client.post(reverse("document_extract", args=[document.pk]), follow=True)
    assert b"queued for background processing" in response.content
    assert document.jobs.get().status == JobStatus.COMPLETED

    other = good_document(uploader, "b.csv", GOOD_CSV.replace(b"INV-1", b"INV-9"))
    api = client.post(f"/api/documents/{other.pk}/extract/")
    assert api.status_code == 202 and api.json()["job_id"] == other.jobs.get().pk


def test_retry_button_requeues_a_failed_job_in_background_mode(eager_celery, client, uploader, login):
    document = bad_document(uploader)
    login(uploader)
    client.post(reverse("document_extract", args=[document.pk]))
    job = document.jobs.get()
    assert job.status == JobStatus.FAILED and job.attempts == MAX_ATTEMPTS
    # At the retry limit the person gets a clear message, not a crash.
    response = client.post(reverse("document_extract", args=[document.pk]), follow=True)
    assert response.status_code == 200 and b"Retry limit" in response.content
