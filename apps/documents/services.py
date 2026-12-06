"""Business rules for uploading documents. Views and the API call these; they hold no rules themselves."""
import logging
import uuid

from django.db import IntegrityError, transaction

from apps.audit.models import AuditEvent
from apps.audit.services import record_event

from apps.processing.services import create_job

from .models import Document
from .validators import UploadValidationError, validate_upload

logger = logging.getLogger(__name__)


class DuplicateDocumentError(UploadValidationError):
    """The same file (same checksum) was already uploaded by this user."""

    def __init__(self, existing):
        super().__init__(
            "duplicate_file",
            f"This file was already uploaded as '{existing.original_name}' on {existing.uploaded_at:%d %b %Y}.",
            status_code=409,
        )
        self.existing = existing


def create_document(owner, uploaded_file):
    """
    Validate and store an uploaded file for `owner`.

    Raises UploadValidationError (bad type, empty, too large, wrong content) or
    DuplicateDocumentError (same checksum already uploaded by this owner).
    """
    info = validate_upload(uploaded_file)

    existing = Document.objects.filter(owner=owner, sha256=info.sha256).first()
    if existing:
        logger.warning("duplicate upload rejected for %s (%s)", owner, info.sha256[:12])
        raise DuplicateDocumentError(existing)

    document = Document(
        id=uuid.uuid4(),
        owner=owner,
        original_name=info.original_name,
        file_type=info.file_type,
        content_type=info.content_type,
        size_bytes=info.size_bytes,
        sha256=info.sha256,
    )
    document.file.save(info.original_name, uploaded_file, save=False)
    try:
        with transaction.atomic():
            document.save()
            create_job(document, actor=owner)
            record_event(
                owner,
                AuditEvent.Action.CREATE,
                "Document",
                document.pk,
                {"name": info.original_name, "type": info.file_type, "size_bytes": info.size_bytes, "sha256": info.sha256},
            )
    except IntegrityError:
        # Lost a race with an identical upload: do not leave an orphan file behind.
        document.file.delete(save=False)
        existing = Document.objects.filter(owner=owner, sha256=info.sha256).first()
        if existing:
            raise DuplicateDocumentError(existing) from None
        raise
    except Exception:
        document.file.delete(save=False)
        raise

    logger.info("document %s uploaded by %s (%s, %s bytes)", document.pk, owner, info.file_type, info.size_bytes)
    return document
