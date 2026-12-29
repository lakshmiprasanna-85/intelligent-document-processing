"""Run the evaluation set and print a score per case.

    python scripts/run_evaluation.py
    python scripts/run_evaluation.py --json evaluation-report.json
    python scripts/run_evaluation.py --min-accuracy 0.95

Creates a throwaway test database and a temporary private-storage folder, so it
never touches your development data. With TEST_DB_ENGINE=postgres the test
database is created on the PostgreSQL server named by DB_*. Exits non-zero when a case mismatches or
the overall check accuracy is below the threshold.
"""
import argparse
import json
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
from django.db import connection  # noqa: E402
from django.test.utils import setup_test_environment, teardown_test_environment  # noqa: E402

from apps.accounts.models import User  # noqa: E402
from evaluation.runner import (  # noqa: E402
    MIN_CHECK_ACCURACY,
    accuracy_by_field,
    accuracy_by_reader,
    case_totals,
    overall_accuracy,
    report,
    run_cases,
    summary,
)

# The pipeline logs every status change; the report is the interesting output here.
logging.getLogger("apps").setLevel(logging.WARNING)


def _payload(results):
    matched, checked = summary(results)
    passed, total = case_totals(results)
    return {
        "check_accuracy": {"matched": matched, "checked": checked, "share": overall_accuracy(results)},
        "cases": {"passed": passed, "total": total},
        "by_field": {name: {"matched": m, "checked": c} for name, (m, c) in accuracy_by_field(results).items()},
        "by_reader": {kind: {"matched": m, "checked": c} for kind, (m, c) in accuracy_by_reader(results).items()},
        "results": [
            {
                "name": result.name,
                "kind": result.kind,
                "status": result.status,
                "passed": result.passed,
                "skipped": result.skipped,
                "matched": result.matched,
                "checked": result.checked,
                "mismatches": [
                    {"field": name, "expected": expected, "actual": actual}
                    for name, expected, actual in result.mismatches
                ],
            }
            for result in results
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the invoice-extraction evaluation set.")
    parser.add_argument(
        "--min-accuracy",
        type=float,
        default=MIN_CHECK_ACCURACY,
        help=f"fail when overall check accuracy is below this share (default: {MIN_CHECK_ACCURACY})",
    )
    parser.add_argument("--json", dest="json_path", help="also write a machine-readable report to this path")
    args = parser.parse_args(argv)

    storage_root = Path(tempfile.mkdtemp(prefix="idp-evaluation-"))
    settings.PRIVATE_STORAGE_ROOT = storage_root
    setup_test_environment()
    # A throwaway test database, so the configured one is never migrated or written to.
    old_config = connection.creation.create_test_db(verbosity=0, autoclobber=True)
    try:
        user = User.objects.create_user(username="evaluation", password=None, role=User.Role.ADMIN)
        results = run_cases(user)
    finally:
        connection.creation.destroy_test_db(old_config, verbosity=0)
        teardown_test_environment()
        shutil.rmtree(storage_root, ignore_errors=True)

    print(report(results))
    matched, checked = summary(results)
    passed, total = case_totals(results)
    accuracy = overall_accuracy(results)
    print(f"\ncases passed: {passed}/{total}")
    print(f"check accuracy: {matched}/{checked} ({accuracy:.0%})")
    print(f"release threshold: {args.min_accuracy:.0%}")

    if args.json_path:
        Path(args.json_path).write_text(json.dumps(_payload(results), indent=2), encoding="utf-8")
        print(f"report written to {args.json_path}")

    failed_cases = [result.name for result in results if result.mismatches]
    if failed_cases:
        print(f"failed cases: {', '.join(failed_cases)}")
    if accuracy < args.min_accuracy:
        print("FAILED: accuracy is below the release threshold.")
    return 0 if not failed_cases and accuracy >= args.min_accuracy else 1


if __name__ == "__main__":
    sys.exit(main())
