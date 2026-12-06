"""Create demo users (synthetic). Run: python scripts/seed_demo_data.py"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402

from apps.accounts.models import User  # noqa: E402

DEMO_USERS = [
    ("demo_admin", User.Role.ADMIN, True),
    ("demo_reviewer", User.Role.REVIEWER, False),
    ("demo_uploader", User.Role.UPLOADER, False),
]


def main():
    password = os.environ.get("SEED_PASSWORD")
    if not password:
        sys.exit("Set SEED_PASSWORD in your .env first (see .env.example).")
    for username, role, is_staff in DEMO_USERS:
        user, created = User.objects.get_or_create(username=username, defaults={"role": role, "is_staff": is_staff})
        if created:
            user.set_password(password)
            user.save()
        print(f"{'created' if created else 'exists '} {username} ({role})")


if __name__ == "__main__":
    main()
