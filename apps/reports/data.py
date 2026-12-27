"""Collect the validated records a report is built from. Format writers never query the database."""
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from apps.documents.selectors import documents_visible_to
from apps.processing.models import ExtractedField, JobStatus, ProcessingJob

MAX_REPORT_ROWS = 5000


@dataclass(frozen=True)
class InvoiceRow:
    document_name: str
    owner: str
    invoice_number: str
    customer_name: str
    invoice_date: "date | None"
    total_amount: "Decimal | None"
    lowest_confidence: Decimal
    source: str


@dataclass
class ReportData:
    generated_by: str
    generated_at: datetime
    status_counts: dict = field(default_factory=dict)
    rows: list = field(default_factory=list)
    truncated: bool = False

    @property
    def document_count(self):
        return sum(self.status_counts.values())

    @property
    def total_amount(self):
        return sum((row.total_amount for row in self.rows if row.total_amount is not None), Decimal("0"))


def _short_source(source):
    """`CSV column 'date'` -> `CSV`; `PyMuPDF text` and `Manual review` are already short."""
    return source.split(" column ")[0]


def _parse_date(value):
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _parse_amount(value):
    try:
        return Decimal(value) if value else None
    except InvalidOperation:
        return None


def collect_report_data(user, now):
    """
    Build the report content for `user`.

    Only completed (validated) jobs become invoice rows, using the normalized values.
    The summary counts every visible document's latest job, whatever its status.
    """
    documents = documents_visible_to(user)
    jobs = ProcessingJob.objects.filter(document__in=documents).select_related("document__owner").order_by("-created_at", "-id")

    latest_by_document = {}
    for job in jobs:
        latest_by_document.setdefault(job.document_id, job)

    data = ReportData(
        generated_by=user.get_username(),
        generated_at=now,
        status_counts=dict(Counter(job.status for job in latest_by_document.values())),
    )

    completed = sorted(
        (job for job in latest_by_document.values() if job.status == JobStatus.COMPLETED),
        key=lambda job: (job.finished_at or job.created_at),
        reverse=True,
    )
    if len(completed) > MAX_REPORT_ROWS:
        data.truncated = True
        completed = completed[:MAX_REPORT_ROWS]

    fields_by_job = {}
    for item in ExtractedField.objects.filter(job__in=completed):
        fields_by_job.setdefault(item.job_id, {})[item.name] = item

    for job in completed:
        fields = fields_by_job.get(job.pk, {})

        def normalized(name):
            return fields[name].normalized_value if name in fields else ""

        confidences = [item.confidence for item in fields.values()]
        sources = sorted({_short_source(item.source) for item in fields.values() if item.source})
        data.rows.append(
            InvoiceRow(
                document_name=job.document.original_name,
                owner=job.document.owner.get_username(),
                invoice_number=normalized("invoice_number"),
                customer_name=normalized("customer_name"),
                invoice_date=_parse_date(normalized("invoice_date")),
                total_amount=_parse_amount(normalized("total_amount")),
                lowest_confidence=min(confidences) if confidences else Decimal("0"),
                source=", ".join(sources),
            )
        )
    return data
