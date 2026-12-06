"""Settings used by pytest: always SQLite, never touches a developer's .env database."""
import os

os.environ["DB_ENGINE"] = "sqlite"
os.environ.setdefault("SECRET_KEY", "test-only-secret-key")
os.environ.setdefault("DEBUG", "False")

from .settings import *  # noqa: E402,F401,F403

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
