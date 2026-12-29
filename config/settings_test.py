"""Settings used by pytest and scripts/run_evaluation.py.

SQLite in memory by default, so a developer's .env database is never touched.
Set TEST_DB_ENGINE=postgres (with DB_NAME, DB_USER, DB_PASSWORD, DB_HOST,
DB_PORT) to run the same suite against PostgreSQL, which is what the `postgres`
job in CI does.
"""
import os

_use_postgres = os.environ.get("TEST_DB_ENGINE", "sqlite").lower() in {"postgres", "postgresql"}

os.environ["DB_ENGINE"] = "postgres" if _use_postgres else "sqlite"
os.environ.setdefault("SECRET_KEY", "test-only-secret-key")
os.environ.setdefault("DEBUG", "False")

from .settings import *  # noqa: E402,F401,F403

if not _use_postgres:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
