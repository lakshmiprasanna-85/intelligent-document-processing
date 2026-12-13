from django.conf import settings
from django.db import models


class JobStatus(models.TextChoices):
    QUEUED = "queued", "Queued"
    PROCESSING = "processing", "Processing"
    NEEDS_REVIEW = "needs_review", "Needs review"
    COMPLETED = "completed", "Completed"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"


# Allowed state transitions. Anything not listed is rejected.
ALLOWED_TRANSITIONS = {
    JobStatus.QUEUED: {JobStatus.PROCESSING, JobStatus.CANCELLED},
    JobStatus.PROCESSING: {JobStatus.NEEDS_REVIEW, JobStatus.COMPLETED, JobStatus.FAILED},
    JobStatus.NEEDS_REVIEW: {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED},
    JobStatus.FAILED: {JobStatus.QUEUED},  # retry
    JobStatus.COMPLETED: set(),
    JobStatus.CANCELLED: set(),
}


class ProcessingJob(models.Model):
    """One processing run for one document, with its status, attempts and timestamps."""

    document = models.ForeignKey("documents.Document", on_delete=models.PROTECT, related_name="jobs")
    status = models.CharField(max_length=20, choices=JobStatus.choices, default=JobStatus.QUEUED, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Job {self.pk} for {self.document_id} [{self.status}]"

    def can_transition_to(self, new_status):
        return JobStatus(new_status) in ALLOWED_TRANSITIONS[JobStatus(self.status)]


class ExtractionState(models.TextChoices):
    OK = "ok", "OK"
    LOW_CONFIDENCE = "low_confidence", "Low confidence"
    MISSING = "missing", "Missing"
    MALFORMED = "malformed", "Malformed"
    DUPLICATE = "duplicate", "Duplicate"


class ExtractedField(models.Model):
    """A validated invoice value produced by a processing job.

    Values are deliberately kept as text so the reviewer can see exactly what was
    extracted.  ``normalized_value`` is the safe, canonical value for downstream
    exports (ISO date and two-decimal amount where applicable).
    """
    class Name(models.TextChoices):
        INVOICE_NUMBER = "invoice_number", "Invoice number"
        CUSTOMER_NAME = "customer_name", "Customer name"
        INVOICE_DATE = "invoice_date", "Invoice date"
        TOTAL_AMOUNT = "total_amount", "Total amount"

    job = models.ForeignKey(ProcessingJob, on_delete=models.CASCADE, related_name="extracted_fields")
    name = models.CharField(max_length=40, choices=Name.choices)
    value = models.TextField(blank=True)
    normalized_value = models.TextField(blank=True)
    confidence = models.DecimalField(max_digits=4, decimal_places=3, default=0)
    state = models.CharField(max_length=20, choices=ExtractionState.choices, default=ExtractionState.MISSING)
    source = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["job", "name"], name="uniq_extracted_field_per_job")]

    def __str__(self):
        return f"{self.name}: {self.value[:40]}"

    @property
    def confidence_percent(self):
        """Display confidence as a human-readable percentage in server-rendered views."""
        return self.confidence * 100


class JobLog(models.Model):
    """Append-only processing log lines for a job."""

    class Level(models.TextChoices):
        INFO = "info", "Info"
        WARNING = "warning", "Warning"
        ERROR = "error", "Error"

    job = models.ForeignKey(ProcessingJob, on_delete=models.CASCADE, related_name="logs")
    level = models.CharField(max_length=10, choices=Level.choices, default=Level.INFO)
    message = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
