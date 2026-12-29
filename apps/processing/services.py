"""Job lifecycle rules. All status changes go through `transition`."""
import csv
import io
import logging
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import pymupdf
from openpyxl import load_workbook

from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.audit.services import record_event

from .models import ExtractedField, ExtractionState, JobLog, JobStatus, ProcessingJob
from .ocr import OcrUnavailable, ocr_image, ocr_pdf

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3

# Confidence per source: a spreadsheet cell is authoritative, a PDF text layer is
# reliable, and OCR always needs a human look, so it stays below the review threshold.
SPREADSHEET_CONFIDENCE = Decimal("0.98")
PDF_TEXT_CONFIDENCE = Decimal("0.72")
OCR_CONFIDENCE = Decimal("0.55")
OCR_MIN_TEXT_CHARS = 20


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
_CURRENCY_SYMBOLS = re.compile(r"[₹$€£]")
HEADER_ALIASES = {
    "invoice_number": {"invoice_number", "invoice no", "invoice_no", "invoice number", "invoice #"},
    "customer_name": {"customer_name", "customer", "customer name", "client", "bill to"},
    "invoice_date": {"invoice_date", "invoice date", "date"},
    "total_amount": {"total_amount", "total", "total amount", "amount", "invoice total"},
}


def _clean(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _field(value="", confidence=0, state=ExtractionState.MISSING, source=""):
    # `normalized_value` is always present: `_save_extraction` reads it for every
    # field, including ones that were not found at all.
    return {
        "value": _clean(value),
        "normalized_value": "",
        "confidence": Decimal(str(confidence)),
        "state": state,
        "source": source,
    }


def _cell_text(value):
    """Turn a spreadsheet cell (number, date, None) into the text the validators expect."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _from_rows(headers, values, label):
    """Map the first data row onto invoice fields using the header aliases."""
    row = {_clean(header): _cell_text(value) for header, value in zip(headers, values) if header is not None}
    result = {}
    for name, aliases in HEADER_ALIASES.items():
        key = next((key for key in row if key.lower() in aliases), None)
        if key and row[key]:
            result[name] = _field(row[key], SPREADSHEET_CONFIDENCE, ExtractionState.OK, source=f"{label} column '{key}'")
    return result


def _from_csv(raw):
    text = raw.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    headers, values = next(reader, None), next(reader, None)
    if not headers or not values:
        return {}
    return _from_rows(headers, values, "CSV")


def _from_xlsx(raw):
    """Read the first worksheet with openpyxl; formulas are never evaluated (data_only=True)."""
    workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    try:
        sheet = workbook.worksheets[0] if workbook.worksheets else None
        if sheet is None:
            return {}
        rows = sheet.iter_rows(values_only=True, max_row=2)
        headers, values = next(rows, None), next(rows, None)
    finally:
        workbook.close()
    if not headers or not values:
        return {}
    return _from_rows(headers, values, "Excel")


INVOICE_PATTERNS = {
    # Requiring an explicit number/no/# label prevents `Invoice Date` from
    # being mistaken for an invoice number.
    "invoice_number": r"(?:invoice\s*(?:number|no\.?|#))[\s:#-]*([A-Z0-9][A-Z0-9/_-]{1,99})",
    "customer_name": r"(?:bill\s*to|customer|client)[\s:]+([^\r\n]{2,80})",
    "invoice_date": r"(?:invoice\s*date|date)[\s:]+(\d{1,4}[/-]\d{1,2}[/-]\d{1,4})",
    # After the label we allow a short "(incl. GST)" note, a currency code, and up to three
    # symbol characters (a PDF font without the rupee glyph can turn it into a dot or "?").
    # Letters are not allowed, so "Total items: 3" or "Total weight 4 kg" are never read as the amount.
    "total_amount": (
        r"(?:grand\s*total|total\s*(?:amount|due)?)"
        r"(?:\s*\([^)\n]{1,20}\))?[\s:]*(?:INR|USD|EUR|GBP|Rs\.?)?[\s:]*[^\w\s]{0,3}\s*"
        r"([0-9][0-9,]*(?:\.\d{1,2})?)"
    ),
}


def _parse_invoice_text(text, source, confidence):
    result = {}
    for name, pattern in INVOICE_PATTERNS.items():
        match = re.search(pattern, text, flags=re.I)
        if match:
            result[name] = _field(match.group(1), confidence, ExtractionState.OK, source=source)
    return result


def _from_pdf(raw):
    """Use the PDF text layer, and OCR the page only when the file is a scan."""
    with pymupdf.open(stream=raw, filetype="pdf") as pdf:
        text = "\n".join(page.get_text("text") for page in pdf)
    if len(text.strip()) >= OCR_MIN_TEXT_CHARS:
        return _parse_invoice_text(text, "PyMuPDF text", PDF_TEXT_CONFIDENCE)
    try:
        ocr_text = ocr_pdf(raw)
    except OcrUnavailable:
        logger.warning("PDF has no text layer and OCR is unavailable; leaving fields for review.")
        return {}
    return _parse_invoice_text(ocr_text, "Tesseract OCR", OCR_CONFIDENCE)


def _from_image(raw):
    try:
        text = ocr_image(raw)
    except OcrUnavailable:
        logger.warning("OCR is unavailable; leaving image fields for review.")
        return {}
    return _parse_invoice_text(text, "Tesseract OCR", OCR_CONFIDENCE)


def _extract_fields(document, raw):
    if document.file_type == "csv":
        return _from_csv(raw)
    if document.file_type == "xlsx":
        return _from_xlsx(raw)
    if document.file_type == "pdf":
        return _from_pdf(raw)
    if document.file_type == "image":
        return _from_image(raw)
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
            # Spreadsheet cells often keep a currency symbol; drop it and the
            # thousands separators before parsing. Anything else stays malformed.
            cleaned = _CURRENCY_SYMBOLS.sub("", value).replace(",", "").strip()
            amount = Decimal(cleaned)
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
