import time

from django.core.management.base import BaseCommand

from apps.automation.services import run_due_tasks


class Command(BaseCommand):
    help = (
        "Run every scheduled task that is due. Works without Celery or Redis: run it from "
        "cron / Windows Task Scheduler, or keep it running with --loop."
    )

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true", help="Keep running and check again every --every seconds.")
        parser.add_argument("--every", type=int, default=60, help="Seconds between checks when using --loop.")

    def handle(self, *args, **options):
        while True:
            for run in run_due_tasks():
                self.stdout.write(f"[{run.status}] {run.get_task_display()} for {run.owner}: {run.message or run.error}")
            if not options["loop"]:
                return
            time.sleep(options["every"])
