"""Week 4 security review: the checks that back docs/security_review.md."""
import io

import pytest
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, override_settings
from django.urls import reverse

from apps.documents.services import create_document
from apps.documents.validators import sanitize_filename
from apps.processing.services import extract_invoice_fields

pytestmark = pytest.mark.django_db

# A 55-character key with plenty of variety, used only to prove the deploy checks pass.
STRONG_SECRET_KEY = "aB3dE5gH7jK9mN1pQ4sT6vW8yZ0bC2fG5hJ7kL9nP1rS3uV5xY7zA9c"


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_STORAGE_ROOT = tmp_path / "private"


def _script_csv():
    text = (
        "invoice_number,customer_name,invoice_date,total_amount\n"
        'INV-XSS-1,"<script>alert(1)</script>",2026-01-05,\n'
    )
    return SimpleUploadedFile("xss.csv", text.encode(), content_type="text/csv")


def test_deploy_check_is_clean_with_production_https_settings():
    """`manage.py check --deploy` must pass once HTTPS is switched on.

    fail_level="WARNING" makes a warning fail the test, matching the CI gate.
    """
    with override_settings(
        SECRET_KEY=STRONG_SECRET_KEY,
        SECURE_SSL_REDIRECT=True,
        SECURE_HSTS_SECONDS=31536000,
        SECURE_HSTS_INCLUDE_SUBDOMAINS=True,
        SECURE_HSTS_PRELOAD=True,
    ):
        call_command(
            "check",
            deploy=True,
            fail_level="WARNING",
            stdout=io.StringIO(),
            stderr=io.StringIO(),
        )


def test_debug_is_off_and_cookies_are_secure():
    assert settings.DEBUG is False
    assert settings.SESSION_COOKIE_SECURE is True
    assert settings.SESSION_COOKIE_HTTPONLY is True
    assert settings.SESSION_COOKIE_SAMESITE == "Lax"
    assert settings.CSRF_COOKIE_SECURE is True


def test_security_headers_are_present(client):
    response = client.get(reverse("login"))
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["X-Frame-Options"] == "DENY"
    assert response["Referrer-Policy"] == "same-origin"
    assert response["Cross-Origin-Opener-Policy"] == "same-origin"


def test_session_cookie_carries_httponly_and_secure_flags(client, uploader):
    response = client.post(reverse("login"), {"username": "alice", "password": "Test@12345"})
    cookie = response.cookies[settings.SESSION_COOKIE_NAME]
    assert cookie["httponly"] is True
    assert cookie["secure"] is True


def test_csrf_is_enforced_for_form_posts(uploader):
    client = Client(enforce_csrf_checks=True)
    client.force_login(uploader)
    response = client.post(reverse("document_upload"), {"file": SimpleUploadedFile("x.pdf", b"%PDF-1.4\n%%EOF\n")})
    assert response.status_code == 403


def test_csrf_is_enforced_for_api_posts(uploader):
    client = Client(enforce_csrf_checks=True)
    client.force_login(uploader)
    response = client.post("/api/documents/", {"file": SimpleUploadedFile("x.pdf", b"%PDF-1.4\n%%EOF\n")})
    assert response.status_code == 403


def test_uploaded_markup_is_escaped_on_detail_and_review_pages(client, uploader, login):
    document = create_document(uploader, _script_csv())
    extract_invoice_fields(document.jobs.first(), actor=uploader)
    login(uploader)

    detail = client.get(reverse("document_detail", args=[document.pk])).content
    assert b"&lt;script&gt;alert(1)&lt;/script&gt;" in detail
    assert b"<script>alert(1)</script>" not in detail

    review = client.get(reverse("job_review", args=[document.pk, document.jobs.first().pk])).content
    assert b"&lt;script&gt;alert(1)&lt;/script&gt;" in review
    assert b"<script>alert(1)</script>" not in review


def test_private_storage_files_have_no_public_url(uploader):
    document = create_document(uploader, SimpleUploadedFile("x.pdf", b"%PDF-1.4\n%%EOF\n"))
    with pytest.raises(ValueError):
        document.file.url


def test_filename_traversal_is_removed():
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("..\\..\\windows\\system32\\cmd.exe") == "cmd.exe"
    assert sanitize_filename("..hidden.pdf") == "hidden.pdf"


def test_login_next_cannot_redirect_off_site(client, uploader):
    response = client.post(
        reverse("login") + "?next=https://evil.example/steal",
        {"username": "alice", "password": "Test@12345"},
    )
    assert response.status_code == 302
    assert "evil.example" not in response.url
