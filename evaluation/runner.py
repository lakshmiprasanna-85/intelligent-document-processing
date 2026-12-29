"""Run the evaluation set through the real upload and extraction pipeline."""
from dataclasses import dataclass, field

from django.core.files.uploadedfile import SimpleUploadedFile

from apps.documents.services import create_document
from apps.processing.ocr import ocr_available
from apps.processing.services import extract_invoice_fields

from .cases import CASES, build

# The release gate: at least this share of checks (fields plus job status) must be right.
MIN_CHECK_ACCURACY = 0.95


@dataclass
class FieldResult:
    """One expected value and what the pipeline actually produced."""

    name: str
    expected: str
    actual: str

    @property
    def ok(self):
        return self.expected == self.actual


@dataclass
class CaseResult:
    name: str
    kind: str = ""
    status: str = ""
    mismatches: list = field(default_factory=list)  # (field, expected, actual), including "status"
    fields: list = field(default_factory=list)  # FieldResult, one per expected field
    skipped: str = ""

    @property
    def checked(self):
        return len(self.fields) + 1  # every expected field plus the job status

    @property
    def status_matches(self):
        return not any(name == "status" for name, _, _ in self.mismatches)

    @property
    def matched(self):
        return sum(1 for item in self.fields if item.ok) + (1 if self.status_matches else 0)

    @property
    def passed(self):
        return not self.skipped and not self.mismatches


def run_case(case, user):
    if case.requires_ocr and not ocr_available():
        return CaseResult(case.name, kind=case.kind, skipped="Tesseract is not installed")

    filename, raw, content_type = build(case)
    document = create_document(user, SimpleUploadedFile(filename, raw, content_type=content_type))
    job = extract_invoice_fields(document.jobs.first(), actor=user)
    extracted = {item.name: item for item in job.extracted_fields.all()}

    mismatches = []
    fields = []
    for name, expected in case.expected.items():
        actual = extracted[name].normalized_value if name in extracted else ""
        fields.append(FieldResult(name, expected, actual))
        if actual != expected:
            mismatches.append((name, expected, actual))
    if job.status != case.expected_status:
        mismatches.append(("status", case.expected_status, job.status))
    return CaseResult(case.name, kind=case.kind, status=job.status, mismatches=mismatches, fields=fields)


def run_cases(user, cases=CASES):
    return [run_case(case, user) for case in cases]


def _grouped(results, key):
    """{group: (matched, checked)} over the cases that actually ran."""
    groups = {}
    for result in results:
        if result.skipped:
            continue
        group = key(result)
        matched, checked = groups.get(group, (0, 0))
        groups[group] = (matched + result.matched, checked + result.checked)
    return groups


def accuracy_by_field(results):
    """{field name: (matched, checked)} - where the pipeline loses points."""
    groups = {}
    for result in results:
        if result.skipped:
            continue
        for item in result.fields:
            matched, checked = groups.get(item.name, (0, 0))
            groups[item.name] = (matched + (1 if item.ok else 0), checked + 1)
    return groups


def accuracy_by_reader(results):
    """{input kind: (matched, checked)} - which readers are weakest."""
    return _grouped(results, lambda result: result.kind)


def summary(results):
    """Check-level accuracy over the cases that actually ran.

    One check is one expected field value or the job status, so a case that
    matches completely contributes 5 of 5.
    """
    checked = sum(result.checked for result in results if not result.skipped)
    matched = sum(result.matched for result in results if not result.skipped)
    return matched, checked


def case_totals(results):
    """(passed, total) cases - a case passes only when nothing mismatched."""
    ran = [result for result in results if not result.skipped]
    return sum(1 for result in ran if result.passed), len(ran)


def overall_accuracy(results):
    matched, checked = summary(results)
    return matched / checked if checked else 0.0


def meets_threshold(results, threshold=MIN_CHECK_ACCURACY):
    return overall_accuracy(results) >= threshold and all(
        result.passed for result in results if not result.skipped
    )


def _accuracy_line(label, matched, checked):
    share = matched / checked if checked else 0.0
    return f"  {label:20} {matched:>3}/{checked:<3} {share:>6.0%}"


def report(results):
    """A readable table: one line per case, then per-field and per-reader accuracy."""
    lines = [f"{'case':20} {'kind':10} {'status':14} {'score':>7}  result"]
    for result in results:
        if result.skipped:
            lines.append(f"{result.name:20} {result.kind:10} {'-':14} {'-':>7}  skipped ({result.skipped})")
            continue
        verdict = "ok" if result.passed else "MISMATCH"
        score = f"{result.matched}/{result.checked}"
        lines.append(f"{result.name:20} {result.kind:10} {result.status:14} {score:>7}  {verdict}")
        for name, expected, actual in result.mismatches:
            lines.append(f"{'':20} {'':10} {'':14} {'':>7}  {name}: expected {expected!r}, got {actual!r}")

    lines.append("")
    lines.append("accuracy by field")
    for name, (matched, checked) in sorted(accuracy_by_field(results).items()):
        lines.append(_accuracy_line(name, matched, checked))

    lines.append("")
    lines.append("accuracy by reader")
    for kind, (matched, checked) in sorted(accuracy_by_reader(results).items()):
        lines.append(_accuracy_line(kind, matched, checked))
    return "\n".join(lines)
