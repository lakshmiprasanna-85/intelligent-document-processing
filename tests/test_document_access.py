import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.audit.models import AuditEvent
from apps.documents.services import create_document

pytestmark = pytest.mark.django_db
PDF = b"%PDF-1.4\n%%EOF\n"


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_STORAGE_ROOT = tmp_path / "private"


@pytest.fixture
def doc(uploader):
    return create_document(uploader, SimpleUploadedFile("mine.pdf", PDF))


def test_anonymous_redirected_from_pages(client, doc):
    for name, args in [("document_list", []), ("document_upload", []), ("document_detail", [doc.pk]), ("document_download", [doc.pk])]:
        r = client.get(reverse(name, args=args))
        assert r.status_code == 302 and "/accounts/login/" in r["Location"]


def test_anonymous_api_denied(client, doc):
    assert client.get("/api/documents/").status_code in (401, 403)
    assert client.get(f"/api/documents/{doc.pk}/download/").status_code in (401, 403)


def test_owner_sees_and_downloads(client, uploader, doc, login):
    login(uploader)
    assert b"mine.pdf" in client.get(reverse("document_list")).content
    r = client.get(reverse("document_download", args=[doc.pk]))
    assert r.status_code == 200 and b"".join(r.streaming_content) == PDF
    assert "attachment" in r["Content-Disposition"]
    assert AuditEvent.objects.filter(action="download", entity_id=str(doc.pk)).exists()


def test_other_uploader_gets_404_everywhere(client, other_uploader, doc, login):
    login(other_uploader)
    assert b"mine.pdf" not in client.get(reverse("document_list")).content
    assert client.get(reverse("document_detail", args=[doc.pk])).status_code == 404
    assert client.get(reverse("document_download", args=[doc.pk])).status_code == 404
    assert client.get(f"/api/documents/{doc.pk}/").status_code == 404
    assert client.get(f"/api/documents/{doc.pk}/download/").status_code == 404


@pytest.mark.parametrize("who", ["reviewer", "admin_user"])
def test_reviewer_and_admin_can_see_all(client, request, doc, login, who):
    login(request.getfixturevalue(who))
    assert client.get(reverse("document_detail", args=[doc.pk])).status_code == 200
    assert client.get(reverse("document_download", args=[doc.pk])).status_code == 200


def test_upload_page_flow(client, uploader, login):
    login(uploader)
    r = client.post(reverse("document_upload"), {"file": SimpleUploadedFile("x.pdf", PDF)})
    assert r.status_code == 302
    r = client.post(reverse("document_upload"), {"file": SimpleUploadedFile("y.pdf", PDF)}, follow=True)
    assert b"already uploaded" in r.content
    r = client.post(reverse("document_upload"), {"file": SimpleUploadedFile("z.exe", b"MZ")})
    assert b"Unsupported file type" in r.content


def test_api_upload_codes(client, uploader, login):
    login(uploader)
    r = client.post("/api/documents/", {"file": SimpleUploadedFile("a.pdf", PDF)})
    assert r.status_code == 201 and r.json()["status"] == "queued"
    assert client.post("/api/documents/", {"file": SimpleUploadedFile("b.pdf", PDF)}).status_code == 409
    assert client.post("/api/documents/", {"file": SimpleUploadedFile("c.exe", b"MZ")}).status_code == 400
    assert client.post("/api/documents/", {}).status_code == 400
