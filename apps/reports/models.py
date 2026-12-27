import os
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.documents.storage import get_private_storage


class ReportFormat(models.TextChoices):
    XLSX = "xlsx", "Excel (.xlsx)"
    PDF = "pdf", "PDF summary"


def report_upload_path(instance, filename):
    """Stored name is a random UUID, never the display name."""
    extension = os.path.splitext(filename)[1].lower()
    return f"reports/{timezone.now():%Y/%m}/{instance.id}{extension}"


class Report(models.Model):
    """Metadata and storage reference for one generated report file."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reports")
    format = models.CharField(max_length=10, choices=ReportFormat.choices)
    file = models.FileField(storage=get_private_storage, upload_to=report_upload_path, max_length=255)
    original_name = models.CharField(max_length=255)
    size_bytes = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    record_count = models.PositiveIntegerField(default=0)
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-generated_at"]

    def __str__(self):
        return self.original_name
