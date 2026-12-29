import os
import subprocess
import sys
from pathlib import Path

from django.conf import settings
from django.core.management import call_command

BASE_DIR = Path(__file__).resolve().parent.parent


def test_system_check_passes():
    call_command("check")


def test_app_refuses_to_start_without_a_secret_key():
    """With DEBUG off and no SECRET_KEY the settings module must refuse to load."""
    env = {**os.environ, "SECRET_KEY": "", "DEBUG": "False", "DJANGO_SETTINGS_MODULE": "config.settings"}
    result = subprocess.run(
        [sys.executable, "-c", "import config.settings"],
        cwd=BASE_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "SECRET_KEY must be set" in result.stderr


def test_debug_is_off_in_tests():
    assert settings.DEBUG is False


def test_upload_limit_is_configured_and_positive():
    assert settings.MAX_UPLOAD_SIZE_BYTES > 0


def test_private_storage_is_outside_static_files():
    root = Path(settings.PRIVATE_STORAGE_ROOT).resolve()
    for static_dir in settings.STATICFILES_DIRS:
        assert not str(root).startswith(str(Path(static_dir).resolve()))
    assert not str(root).startswith(str(Path(settings.STATIC_ROOT).resolve()))
