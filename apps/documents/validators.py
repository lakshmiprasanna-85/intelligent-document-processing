"""
Upload validation. Every rule here is enforced on the server; nothing relies on the browser.

A file is accepted only if ALL of these hold:
  * the extension is on the allow-list,
  * the file is not empty and not larger than settings.MAX_UPLOAD_SIZE_BYTES,
  * the first bytes match the extension (a renamed file is rejected),
  * spreadsheets contain no macros and are not zip bombs.
"""
import codecs
import hashlib
import re
import zipfile
from dataclasses import dataclass

from django.conf import settings

from .models import FileType

ALLOWED_EXTENSIONS = {
    ".pdf": FileType.PDF,
    ".csv": FileType.CSV,
    ".xlsx": FileType.XLSX,
    ".png": FileType.IMAGE,
    ".jpg": FileType.IMAGE,
    ".jpeg": FileType.IMAGE,
}
CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".csv": "text/csv",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURE = b"\xff\xd8\xff"
HEAD_BYTES = 64 * 1024
MAX_XLSX_UNCOMPRESSED_BYTES = 200 * 1024 * 1024
MAX_XLSX_ENTRIES = 2000
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


class UploadValidationError(Exception):
    """A rejected upload. `code` is stable for API clients; `status_code` is the HTTP status."""

    def __init__(self, code, message, status_code=400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class ValidatedUpload:
    original_name: str
    extension: str
    file_type: str
    content_type: str
    size_bytes: int
    sha256: str


def sanitize_filename(name):
    """Keep only the final path component, drop control characters and limit the length."""
    name = (name or "").replace("\\", "/").split("/")[-1]
    name = _CONTROL_CHARS.sub("", name).strip().lstrip(".")
    name = re.sub(r"\s+", " ", name)
    if len(name) > 255:
        stem, dot, extension = name.rpartition(".")
        name = (stem[: 255 - len(extension) - 1] + dot + extension) if dot else name[:255]
    return name or "unnamed"


def _extension(name):
    dot = name.rfind(".")
    return name[dot:].lower() if dot > 0 else ""


def _read_head(uploaded_file, count=HEAD_BYTES):
    uploaded_file.seek(0)
    head = uploaded_file.read(count)
    uploaded_file.seek(0)
    return head


def _sha256(uploaded_file):
    digest = hashlib.sha256()
    uploaded_file.seek(0)
    for chunk in uploaded_file.chunks():
        digest.update(chunk)
    uploaded_file.seek(0)
    return digest.hexdigest()


def _mismatch(extension):
    return UploadValidationError(
        "content_mismatch", f"The file content does not look like a valid {extension.lstrip('.').upper()} file."
    )


def _check_content(uploaded_file, extension):
    head = _read_head(uploaded_file)
    if extension == ".pdf":
        if b"%PDF-" not in head[:1024]:
            raise _mismatch(extension)
    elif extension == ".png":
        if not head.startswith(PNG_SIGNATURE):
            raise _mismatch(extension)
    elif extension in (".jpg", ".jpeg"):
        if not head.startswith(JPEG_SIGNATURE):
            raise _mismatch(extension)
    elif extension == ".csv":
        if b"\x00" in head:
            raise _mismatch(extension)
        try:
            codecs.getincrementaldecoder("utf-8-sig")().decode(head, final=False)
        except UnicodeDecodeError:
            raise UploadValidationError("invalid_encoding", "CSV files must be encoded as UTF-8.") from None
    elif extension == ".xlsx":
        _check_xlsx(uploaded_file)


def _check_xlsx(uploaded_file):
    uploaded_file.seek(0)
    try:
        with zipfile.ZipFile(uploaded_file) as archive:
            entries = archive.infolist()
            names = {entry.filename for entry in entries}
            if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
                raise _mismatch(".xlsx")
            if any(name.lower().startswith("xl/vbaproject") for name in names):
                raise UploadValidationError("macros_not_allowed", "Spreadsheets with macros are not accepted.")
            if len(entries) > MAX_XLSX_ENTRIES or sum(e.file_size for e in entries) > MAX_XLSX_UNCOMPRESSED_BYTES:
                raise UploadValidationError("suspicious_archive", "This spreadsheet is unusually large when unpacked.")
    except zipfile.BadZipFile:
        raise _mismatch(".xlsx") from None
    finally:
        uploaded_file.seek(0)


def validate_upload(uploaded_file):
    """Validate one uploaded file and return its metadata, or raise UploadValidationError."""
    original_name = sanitize_filename(getattr(uploaded_file, "name", ""))
    extension = _extension(original_name)
    if extension not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise UploadValidationError("unsupported_type", f"Unsupported file type. Allowed types: {allowed}.")

    size = uploaded_file.size or 0
    if size == 0:
        raise UploadValidationError("empty_file", "The file is empty.")
    if size > settings.MAX_UPLOAD_SIZE_BYTES:
        limit_mb = settings.MAX_UPLOAD_SIZE_BYTES / (1024 * 1024)
        raise UploadValidationError(
            "file_too_large", f"The file is larger than the {limit_mb:g} MB limit.", status_code=413
        )

    _check_content(uploaded_file, extension)
    return ValidatedUpload(
        original_name=original_name,
        extension=extension,
        file_type=ALLOWED_EXTENSIONS[extension],
        content_type=CONTENT_TYPES[extension],
        size_bytes=size,
        sha256=_sha256(uploaded_file),
    )
