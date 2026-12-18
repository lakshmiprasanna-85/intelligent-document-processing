"""Run the evaluation set through the real upload and extraction pipeline."""
from dataclasses import dataclass, field

from django.core.files.uploadedfile import SimpleUploadedFile

from apps.documents.services import create_document
from apps.processing.ocr import ocr_available
from apps.processing.services import extract_invoice_fields

from .cases import CASES, build


@dataclass
class CaseResult:
    name: str
    status: str = ""
    mismatches: list = field(default_factory=list)  # (field, expected, actual)
    checked: int = 0
    skipped: str = ""

    @property
    def matched(self):
        return self.checked - len(self.mismatches)

    @property
    def passed(self):
        return not self.skipped and not self.mismatches


def run_case(case, user):
    if case.requires_ocr and not ocr_available():
        return CaseResult(case.name, skipped="Tesseract is not installed")

    filename, raw, content_type = build(case)
    document = create_document(user, SimpleUploadedFile(filename, raw, content_type=content_type))
    job = extract_invoice_fields(document.jobs.first(), actor=user)
    fields = {extracted.name: extracted for extracted in job.extracted_fields.all()}

    mismatches = []
    for name, expected in case.expected.items():
        actual = fields[name].normalized_value if name in fields else ""
        if actual != expected:
            mismatches.append((name, expected, actual))
    if job.status != case.expected_status:
        mismatches.append(("status", case.expected_status, job.status))
    return CaseResult(case.name, job.status, mismatches, checked=len(case.expected) + 1)


def run_cases(user, cases=CASES):
    return [run_case(case, user) for case in cases]


def report(results):
    """A readable table, one line per case plus one line per mismatch."""
    lines = [f"{'case':20} {'status':14} {'score':>7}  result"]
    for result in results:
        if result.skipped:
            lines.append(f"{result.name:20} {'-':14} {'-':>7}  skipped ({result.skipped})")
            continue
        verdict = "ok" if result.passed else "MISMATCH"
        score = f"{result.matched}/{result.checked}"
        lines.append(f"{result.name:20} {result.status:14} {score:>7}  {verdict}")
        for name, expected, actual in result.mismatches:
            lines.append(f"{'':20} {'':14} {'':>7}  {name}: expected {expected!r}, got {actual!r}")
    return "\n".join(lines)


def summary(results):
    """Field-level accuracy over the cases that actually ran."""
    checked = sum(result.checked for result in results if not result.skipped)
    matched = sum(result.matched for result in results if not result.skipped)
    return matched, checked
