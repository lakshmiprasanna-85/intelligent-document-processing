import json

from django.core.management.base import BaseCommand

from apps.processing.kpis import compute_kpis, format_value


class Command(BaseCommand):
    help = "Print the operational KPIs (see docs/kpis.md). Covers every user's documents, so run it as an administrator."

    def add_arguments(self, parser):
        parser.add_argument("--json", action="store_true", help="Print machine-readable JSON instead of a table.")

    def handle(self, *args, **options):
        kpis = compute_kpis()
        if options["json"]:
            self.stdout.write(json.dumps({kpi.key: kpi.value for kpi in kpis}, indent=2))
            return
        width = max(len(kpi.label) for kpi in kpis)
        for kpi in kpis:
            self.stdout.write(f"{kpi.label:<{width}}  {format_value(kpi):>9}   {kpi.detail}")
