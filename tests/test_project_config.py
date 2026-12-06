from pathlib import Path

from django.conf import settings
from django.core.management import call_command


def test_system_check_passes():
    call_command("check")


def test_debug_is_off_in_tests():
    assert settings.DEBUG is False


def test_upload_limit_is_configured_and_positive():
    assert settings.MAX_UPLOAD_SIZE_BYTES > 0


def test_private_storage_is_outside_static_files():
    root = Path(settings.PRIVATE_STORAGE_ROOT).resolve()
    for static_dir in settings.STATICFILES_DIRS:
        assert not str(root).startswith(str(Path(static_dir).resolve()))
    assert not str(root).startswith(str(Path(settings.STATIC_ROOT).resolve()))
