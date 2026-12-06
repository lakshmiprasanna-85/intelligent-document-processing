import io
import zipfile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.audit.models import AuditEvent
from apps.documents.models import Document
from apps.documents.services import DuplicateDocumentError, create_document
from apps.documents.validators import UploadValidationError, sanitize_filename, validate_upload

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


def make_xlsx(extra=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", "<workbook/>")
        for name in extra or []:
            z.writestr(name, "x")
    return buf.getvalue()


def upload(name, data):
    return SimpleUploadedFile(name, data)


@pytest.fixture(autouse=True)
def private_root(settings, tmp_path):
    settings.PRIVATE_STORAGE_ROOT = tmp_path / "private"


@pytest.mark.parametrize(
    "name,data,file_type",
    [
        ("invoice.pdf", PDF, "pdf"),
        ("data.csv", b"a,b\n1,2\n", "csv"),
        ("sheet.xlsx", make_xlsx(), "xlsx"),
        ("scan.png", PNG, "image"),
        ("scan.JPG", JPG, "image"),
    ],
)
def test_valid_files_are_accepted(name, data, file_type):
    info = validate_upload(upload(name, data))
    assert info.file_type == file_type
    assert len(info.sha256) == 64


@pytest.mark.parametrize(
    "name,data,code",
    [
        ("virus.exe", b"MZ", "unsupported_type"),
        ("noext", PDF, "unsupported_type"),
        ("empty.pdf", b"", "empty_file"),
        ("fake.pdf", b"hello world", "content_mismatch"),
        ("fake.png", PDF, "content_mismatch"),
        ("fake.jpg", PNG, "content_mismatch"),
        ("bin.csv", b"a,b\x00\x01", "content_mismatch"),
        ("latin.csv", b"caf\xe9,1\n", "invalid_encoding"),
        ("fake.xlsx", b"not a zip", "content_mismatch"),
        ("macro.xlsx", make_xlsx(["xl/vbaProject.bin"]), "macros_not_allowed"),
    ],
)
def test_bad_files_are_rejected(name, data, code):
    with pytest.raises(UploadValidationError) as exc:
        validate_upload(upload(name, data))
    assert exc.value.code == code


def test_oversized_file_rejected(settings):
    settings.MAX_UPLOAD_SIZE_BYTES = 100
    with pytest.raises(UploadValidationError) as exc:
        validate_upload(upload("big.pdf", PDF + b"0" * 200))
    assert exc.value.code == "file_too_large"
    assert exc.value.status_code == 413


@pytest.mark.parametrize(
    "raw,clean",
    [
        ("../../etc/passwd", "passwd"),
        ("C:\\temp\\a.pdf", "a.pdf"),
        ("a\x00b.pdf", "ab.pdf"),
        (".hidden.pdf", "hidden.pdf"),
        ("", "unnamed"),
    ],
)
def test_sanitize_filename(raw, clean):
    assert sanitize_filename(raw) == clean


def test_create_document_stores_metadata_checksum_and_audit(uploader):
    doc = create_document(uploader, upload("Invoice 1.pdf", PDF))
    assert doc.owner == uploader
    assert doc.original_name == "Invoice 1.pdf"
    assert doc.size_bytes == len(PDF)
    assert doc.file.name.endswith(f"{doc.id}.pdf")
    assert "Invoice" not in doc.file.name
    assert doc.file.storage.exists(doc.file.name)
    assert AuditEvent.objects.filter(entity_type="Document", entity_id=str(doc.pk)).exists()


def test_file_has_no_public_url(uploader):
    doc = create_document(uploader, upload("a.pdf", PDF))
    with pytest.raises(ValueError):
        doc.file.url


def test_duplicate_rejected_per_owner_but_allowed_for_others(uploader, other_uploader):
    create_document(uploader, upload("a.pdf", PDF))
    with pytest.raises(DuplicateDocumentError) as exc:
        create_document(uploader, upload("renamed.pdf", PDF))
    assert exc.value.status_code == 409
    create_document(other_uploader, upload("a.pdf", PDF))
    assert Document.objects.count() == 2
