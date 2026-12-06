import os
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .storage import get_private_storage


class FileType(models.TextChoices):
    PDF = "pdf", "PDF"
    CSV = "csv", "CSV"
    XLSX = "xlsx", "Excel (.xlsx)"
    IMAGE = "image", "Image"


def document_upload_path(instance, filename):
    """Stored name is a random UUID, never the user's filename (no path tricks, no collisions)."""
    extension = os.path.splitext(filename)[1].lower()
    return f"documents/{timezone.now():%Y/%m}/{instance.id}{extension}"


class Document(models.Model):
    """One uploaded source file plus the metadata needed to audit and de-duplicate it."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="documents")
    original_name = models.CharField(max_length=255)
    file = models.FileField(storage=get_private_storage, upload_to=document_upload_path, max_length=255)
    file_type = models.CharField(max_length=10, choices=FileType.choices)
    content_type = models.CharField(max_length=100)
    size_bytes = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64, db_index=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "sha256"], name="uniq_document_owner_checksum"),
            models.CheckConstraint(condition=Q(size_bytes__gt=0), name="document_size_positive"),
        ]

    def __str__(self):
        return f"{self.original_name} ({self.file_type})"
