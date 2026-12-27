import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import load_workbook

from apps.audit.models import AuditEvent
from apps.documents.services import create_document
from apps.processing.models import JobStatus
from apps.processing.services import extract_invoice_fields
from apps.reports.models import Report
from apps.reports.services import generate_report

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_STORAGE_ROOT = tmp_path / "private"


def completed_invoice(user, number="INV-1"):
    raw = f"invoice_number,customer_name,invoice_date,total_amount\n{number},Acme Traders,2026-01-05,1200.5\n".encode()
    document = create_document(user, SimpleUploadedFile(f"{number}.csv", raw))
    assert extract_invoice_fields(document.jobs.first(), actor=user).status == JobStatus.COMPLETED
    return document


# --- pages and access control -------------------------------------------------

def test_anonymous_users_are_redirected_to_login(client, uploader):
    report = generate_report(uploader)
    for name, args, method in [("report_list", [], "get"), ("report_create", [], "post"), ("report_download", [report.pk], "get")]:
        response = getattr(client, method)(reverse(name, args=args))
        assert response.status_code == 302 and "/accounts/login/" in response["Location"]
    assert client.get(f"/api/reports/{report.pk}/download/").status_code in (401, 403)
    assert client.get("/api/reports/").status_code in (401, 403)


def test_page_flow_generates_lists_and_downloads(client, uploader, login):
    completed_invoice(uploader)
    login(uploader)
    response = client.post(reverse("report_create"), follow=True)
    assert b"generated with 1 completed invoice" in response.content
    report = Report.objects.get()
    assert report.original_name.encode() in response.content
    download = client.get(reverse("report_download", args=[report.pk]))
    assert download.status_code == 200
    assert "attachment" in download["Content-Disposition"]
    assert load_workbook(io.BytesIO(b"".join(download.streaming_content)))["Invoices"]["C2"].value == "INV-1"
    assert AuditEvent.objects.filter(action="download", entity_type="Report").exists()


def test_report_pages_do_not_accept_get_for_generation(client, uploader, login):
    login(uploader)
    assert client.get(reverse("report_create")).status_code == 405


def test_other_users_cannot_see_or_download_a_report(client, uploader, other_uploader, reviewer, login):
    report = generate_report(uploader)
    login(other_uploader)
    assert report.original_name.encode() not in client.get(reverse("report_list")).content
    assert client.get(reverse("report_download", args=[report.pk])).status_code == 404
    assert client.get(f"/api/reports/{report.pk}/download/").status_code == 404
    client.logout()
    login(reviewer)
    assert client.get(reverse("report_download", args=[report.pk])).status_code == 404


def test_admin_can_download_any_report(client, uploader, admin_user, login):
    report = generate_report(uploader)
    login(admin_user)
    assert client.get(reverse("report_download", args=[report.pk])).status_code == 200


# --- API ----------------------------------------------------------------------

def test_api_create_list_and_download(client, uploader, login):
    completed_invoice(uploader)
    login(uploader)
    created = client.post("/api/reports/", {})
    assert created.status_code == 201
    body = created.json()
    assert body["format"] == "xlsx" and body["record_count"] == 1 and body["owner"] == uploader.username
    listing = client.get("/api/reports/").json()
    items = listing["results"] if isinstance(listing, dict) else listing
    assert [item["id"] for item in items] == [body["id"]]
    assert client.get(f"/api/reports/{body['id']}/download/").status_code == 200


def test_api_rejects_unknown_format(client, uploader, login):
    login(uploader)
    response = client.post("/api/reports/", {"format": "docx"})
    assert response.status_code == 400 and response.json()["code"] == "unsupported_format"
