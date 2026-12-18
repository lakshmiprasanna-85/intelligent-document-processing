"""Run the evaluation set and print a score per case.

    python scripts/run_evaluation.py

Uses the in-memory test database and a temporary private-storage folder, so it
never touches your development data. Exits non-zero when a case mismatches.
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_test")

import django  # noqa: E402

django.setup()

import logging  # noqa: E402

from django.conf import settings  # noqa: E402
from django.core.management import call_command  # noqa: E402

from apps.accounts.models import User  # noqa: E402
from evaluation.runner import report, run_cases, summary  # noqa: E402

# The pipeline logs every status change; the report is the interesting output here.
logging.getLogger("apps").setLevel(logging.WARNING)


def main():
    storage_root = Path(tempfile.mkdtemp(prefix="idp-evaluation-"))
    settings.PRIVATE_STORAGE_ROOT = storage_root
    try:
        call_command("migrate", verbosity=0, interactive=False)
        user = User.objects.create_user(username="evaluation", password=None, role=User.Role.ADMIN)
        results = run_cases(user)
    finally:
        shutil.rmtree(storage_root, ignore_errors=True)

    print(report(results))
    matched, checked = summary(results)
    print(f"\nfield accuracy: {matched}/{checked} ({(matched / checked) if checked else 0:.0%})")
    return 0 if all(result.passed for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
