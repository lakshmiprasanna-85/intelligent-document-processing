"""Job lifecycle rules. All status changes go through `transition`."""
import csv
import io
import logging
import re
import zipfile
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree

import pymupdf

from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.audit.services import record_event

from .models import ExtractedField, ExtractionState, JobLog, JobStatus, ProcessingJob

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3


class InvalidTransition(Exception):
    pass


class ExtractionError(Exception):
    """The stored file could not be read. The job has already been marked failed."""


# Shown to people, so it must not leak paths or stack traces.
EXTRACTION_FAILED_MESSAGE = (
    "Extraction failed: the document could not be read. "
    "It may be corrupt, password protected or unsupported."
)


def add_log(job, message, level=JobLog.Level.INFO):
    return JobLog.objects.create(job=job, level=level, message=message[:500])


def create_job(document, actor=None):
    job = ProcessingJob.objects.create(document=document)
    add_log(job, "Job created and queued.")
    record_event(actor, AuditEvent.Action.CREATE, "ProcessingJob", job.pk, {"document": str(document.pk)})
    return job


@transaction.atomic
def transition(job, new_status, actor=None, error=""):
    job = ProcessingJob.objects.select_for_update().get(pk=job.pk)
    old = job.status
    if not job.can_transition_to(new_status):
        raise InvalidTransition(f"Cannot move a job from '{old}' to '{new_status}'.")
    if old == JobStatus.FAILED and new_status == JobStatus.QUEUED and job.attempts >= MAX_ATTEMPTS:
        raise InvalidTransition(f"Retry limit of {MAX_ATTEMPTS} attempts reached.")

    now = timezone.now()
    if new_status == JobStatus.PROCESSING:
        job.attempts += 1
        job.started_at = now
        job.finished_at = None
        job.error_message = ""
    if new_status == JobStatus.QUEUED:
        job.error_message = ""
    if new_status in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED):
        job.finished_at = now
    if new_status == JobStatus.FAILED:
        job.error_message = error[:2000]
    job.status = new_status
    job.save()

    level = JobLog.Level.ERROR if new_status == JobStatus.FAILED else JobLog.Level.INFO
    add_log(job, f"Status changed: {old} -> {new_status}." + (f" {error}" if error else ""), level)
    record_event(actor, AuditEvent.Action.STATUS_CHANGE, "ProcessingJob", job.pk, {"from": old, "to": new_status})
    logger.info("job %s: %s -> %s", job.pk, old, new_status)
    return job


FIELD_NAMES = [field.value for field in ExtractedField.Name]
HEADER_ALIASES = {
    "invoice_number": {"invoice_number", "invoice no", "invoice_no", "invoice number", "invoice #"},
    "customer_name": {"customer_name", "customer", "customer name", "client", "bill to"},
    "invoice_date": {"invoice_date", "invoice date", "date"},
    "total_amount": {"total_amount", "total", "total amount", "amount", "invoice total"},
}


def _clean(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _field(value="", confidence=0, state=ExtractionState.MISSING, source=""):
    return {"value": _clean(value), "confidence": Decimal(str(confidence)), "state": state, "source": source}


def _from_csv(raw):
    text = raw.decode("utf-8-sig", errors="replace")
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        return {}
    row = rows[0]
    result = {}
    for name, aliases in HEADER_ALIASES.items():
        key = next((key for key in row if _clean(key).lower() in aliases), None)
        if key and _clean(row.get(key)):
            result[name] = _field(row[key], .98, ExtractionState.OK, source=f"CSV column '{key}'")
    return result


def _from_xlsx(raw):
    """Read the first worksheet without executing formulas or accepting XML entities."""
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        names = set(archive.namelist())
        sheet = next((name for name in sorted(names) if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")), None)
        if not sheet:
            return {}
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = ["".join(node.itertext()) for node in root.findall("{*}si")]
        root = ElementTree.fromstring(archive.read(sheet))
        rows = []
        for row in root.findall(".//{*}row"):
            values = []
            for cell in row.findall("{*}c"):
                value = cell.findtext("{*}v", default="")
                if cell.get("t") == "s" and value.isdigit() and int(value) < len(shared):
                    value = shared[int(value)]
                values.append(value)
            rows.append(values)
    if len(rows) < 2:
        return {}
    headers, values = rows[0], rows[1]
    return _from_csv((",".join(headers) + "\n" + ",".join(values)).encode())


def _from_pdf(raw):
    """Extract text from a PDF without OCR; scanned files safely fall through to review."""
    with pymupdf.open(stream=raw, filetype="pdf") as pdf:
        text = "\n".join(page.get_text("text") for page in pdf)
    patterns = {
        # Requiring an explicit number/no/# label prevents `Invoice Date` from
        # being mistaken for an invoice number.
        "invoice_number": r"(?:invoice\s*(?:number|no\.?|#))[\s:#-]*([A-Z0-9][A-Z0-9/_-]{1,99})",
        "customer_name": r"(?:bill\s*to|customer|client)[\s:]+([^\r\n]{2,80})",
        "invoice_date": r"(?:invoice\s*date|date)[\s:]+(\d{1,4}[/-]\d{1,2}[/-]\d{1,4})",
        "total_amount": r"(?:grand\s*total|total\s*(?:amount|due)?)[\s:₹$]*([0-9][0-9,]*(?:\.\d{1,2})?)",
    }
    result = {}
    for name, pattern in patterns.items():
        match = re.search(pattern, text, flags=re.I)
        if match:
            result[name] = _field(match.group(1), .72, ExtractionState.OK, source="PyMuPDF text")
    return result


def _extract_fields(document, raw):
    if document.file_type == "csv":
        return _from_csv(raw)
    if document.file_type == "xlsx":
        return _from_xlsx(raw)
    if document.file_type == "pdf":
        return _from_pdf(raw)
    return {}


def _validate(name, item):
    value = item["value"]
    if not value:
        return _field(state=ExtractionState.MISSING, source=item.get("source", ""))
    normalized = value
    state = item["state"]
    if name == "invoice_number" and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9/_-]{1,99}", value):
        state = ExtractionState.MALFORMED
    elif name == "invoice_date":
        parsed = None
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                parsed = datetime.strptime(value, fmt).date()
                break
            except ValueError:
                pass
        if not parsed or parsed > date.today():
            state = ExtractionState.MALFORMED
        else:
            normalized = parsed.isoformat()
    elif name == "total_amount":
        try:
            amount = Decimal(value.replace(",", ""))
            if amount < 0:
                raise InvalidOperation
            normalized = f"{amount:.2f}"
        except (InvalidOperation, ValueError):
            state = ExtractionState.MALFORMED
    elif name == "customer_name" and len(value) < 2:
        state = ExtractionState.MALFORMED
    if state == ExtractionState.OK and item["confidence"] < Decimal("0.800"):
        state = ExtractionState.LOW_CONFIDENCE
    item["normalized_value"] = normalized if state not in {ExtractionState.MALFORMED, ExtractionState.MISSING} else ""
    item["state"] = state
    return item


def _start_extraction(job, actor):
    with transaction.atomic():
        job = ProcessingJob.objects.select_for_update().select_related("document").get(pk=job.pk)
        if job.status != JobStatus.QUEUED:
            raise InvalidTransition("Only queued jobs can be processed.")
        return transition(job, JobStatus.PROCESSING, actor=actor)


def _save_extraction(job, fields, actor):
    with transaction.atomic():
        job = ProcessingJob.objects.select_for_update().select_related("document").get(pk=job.pk)
        invoice = fields["invoice_number"]
        if invoice["normalized_value"]:
            duplicate = ExtractedField.objects.filter(
                job__document__owner=job.document.owner,
                name=ExtractedField.Name.INVOICE_NUMBER,
                normalized_value=invoice["normalized_value"],
            ).exclude(job=job).exists()
            if duplicate:
                invoice["state"] = ExtractionState.DUPLICATE
        ExtractedField.objects.filter(job=job).delete()
        ExtractedField.objects.bulk_create([ExtractedField(job=job, name=name, **item) for name, item in fields.items()])
        requires_review = any(item["state"] != ExtractionState.OK for item in fields.values())
        add_log(job, f"Extracted {len(fields)} invoice fields; {'review required' if requires_review else 'all fields validated'}.")
        return transition(job, JobStatus.NEEDS_REVIEW if requires_review else JobStatus.COMPLETED, actor=actor)


def _mark_extraction_failed(job, actor):
    """Persist failure in a separate transaction even if extraction work rolled back."""
    with transaction.atomic():
        fresh_job = ProcessingJob.objects.select_for_update().get(pk=job.pk)
        if fresh_job.status == JobStatus.PROCESSING:
            transition(fresh_job, JobStatus.FAILED, actor=actor, error=EXTRACTION_FAILED_MESSAGE)


def extract_invoice_fields(job, actor=None):
    """Extract one invoice record and leave ambiguous results in needs_review.

    Raises ExtractionError (after recording the failed status) when the file
    cannot be read, so callers never surface an unhandled 500.
    """
    job = _start_extraction(job, actor)
    try:
        with job.document.file.open("rb") as uploaded:
            raw = uploaded.read()
        extracted = _extract_fields(job.document, raw)
        fields = {name: _validate(name, extracted.get(name, _field())) for name in FIELD_NAMES}
        return _save_extraction(job, fields, actor)
    except Exception as exc:
        logger.exception("Extraction failed for job %s", job.pk)
        _mark_extraction_failed(job, actor)
        raise ExtractionError(EXTRACTION_FAILED_MESSAGE) from exc


def extract_or_retry(job, actor=None):
    """Extract, first re-queueing a failed job so a bad file can be retried."""
    if job.status == JobStatus.FAILED:
        job = transition(job, JobStatus.QUEUED, actor=actor)
    return extract_invoice_fields(job, actor=actor)
