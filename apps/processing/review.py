"""Reviewer corrections for jobs that need review.

The extraction rules and the job lifecycle stay in `services`; this module only
adds the human step: re-validate what the reviewer typed, save it, and complete
the job when nothing required is left unresolved.
"""
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction

from apps.audit.models import AuditEvent
from apps.audit.services import record_event

from .models import ExtractedField, ExtractionState, JobLog, JobStatus, ProcessingJob
from .services import FIELD_NAMES, InvalidTransition, _field, _validate, add_log, transition

# Fields the requirements call mandatory, and the states that block completion.
REQUIRED_FIELDS = (
    ExtractedField.Name.INVOICE_NUMBER,
    ExtractedField.Name.CUSTOMER_NAME,
    ExtractedField.Name.INVOICE_DATE,
)
BLOCKING_STATES = {ExtractionState.MISSING, ExtractionState.MALFORMED, ExtractionState.DUPLICATE}
MANUAL_CONFIDENCE = Decimal("1.000")


@dataclass
class ReviewResult:
    job: ProcessingJob
    # Required fields that still block completion after the corrections were saved.
    blocking: list
    changed: list


def flag_duplicate_invoice_number(job, fields):
    """The extraction rule applies to manual input too: a number another job of this owner uses is a duplicate."""
    invoice = fields["invoice_number"]
    if invoice["normalized_value"] and ExtractedField.objects.filter(
        job__document__owner=job.document.owner,
        name=ExtractedField.Name.INVOICE_NUMBER,
        normalized_value=invoice["normalized_value"],
    ).exclude(job=job).exists():
        invoice["state"] = ExtractionState.DUPLICATE


def review_extraction(job, values, actor=None, complete=True):
    """Apply reviewer corrections to a job awaiting review.

    Corrections are validated with the extraction rules, so a manual value is
    normalized and flagged exactly like an extracted one. Corrections are always
    saved; the job only moves to completed when `complete` is set and no required
    field is still missing, malformed or duplicated.
    """
    with transaction.atomic():
        job = ProcessingJob.objects.select_for_update().select_related("document").get(pk=job.pk)
        if job.status != JobStatus.NEEDS_REVIEW:
            raise InvalidTransition("Only jobs awaiting review can be corrected.")

        previous = {field.name: field.value for field in job.extracted_fields.all()}
        fields = {
            name: _validate(name, _field(values.get(name, ""), MANUAL_CONFIDENCE, ExtractionState.OK, "Manual review"))
            for name in FIELD_NAMES
        }
        flag_duplicate_invoice_number(job, fields)
        blocking = [name for name in REQUIRED_FIELDS if fields[name]["state"] in BLOCKING_STATES]
        changed = [name for name, item in fields.items() if previous.get(name, "") != item["value"]]

        ExtractedField.objects.filter(job=job).delete()
        ExtractedField.objects.bulk_create([ExtractedField(job=job, name=name, **item) for name, item in fields.items()])
        add_log(job, f"Reviewer saved corrections to {len(changed)} of {len(fields)} fields.")
        record_event(actor, AuditEvent.Action.UPDATE, "ProcessingJob", job.pk, {"changed_fields": changed})

        if complete and not blocking:
            return ReviewResult(transition(job, JobStatus.COMPLETED, actor=actor), blocking, changed)
        if complete:
            labels = ", ".join(ExtractedField.Name(name).label for name in blocking)
            add_log(job, f"Completion blocked; still needs attention: {labels}.", JobLog.Level.WARNING)
        return ReviewResult(job, blocking, changed)
