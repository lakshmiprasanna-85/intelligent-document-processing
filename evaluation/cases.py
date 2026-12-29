"""A small evaluation set with expected values.

Each case describes a document that is built at run time (no binary fixtures in
git) together with the values a correct extraction must produce. The set covers
every supported input type - CSV, Excel, digital PDF, scanned PDF and image -
plus the defects the pipeline has to catch instead of inventing data.

Expected values are compared against `ExtractedField.normalized_value`, so the
set also pins the normalization rules (ISO dates, two-decimal amounts). An empty
string means the field must not produce a usable value.
"""
import csv
import io
from dataclasses import dataclass
from datetime import date

import pymupdf
from openpyxl import Workbook

XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

INVOICE_TEXT = (
    "Invoice No: {number}\n"
    "Customer: {customer}\n"
    "Invoice Date: {invoice_date}\n"
    "Grand Total: {total}"
)


@dataclass(frozen=True)
class Case:
    name: str
    kind: str  # csv | xlsx | pdf | scan_pdf | png
    expected: dict
    expected_status: str
    rows: tuple = ()  # spreadsheet content
    lines: str = ""  # text content for pdf / scan_pdf / png
    requires_ocr: bool = False


CASES = (
    # --- Clean documents, one per readable format -------------------------
    Case(
        name="csv-clean",
        kind="csv",
        rows=(
            ("invoice_number", "customer_name", "invoice_date", "total_amount"),
            ("INV-EVAL-1", "Acme Traders", "2026-01-05", "1200.50"),
        ),
        expected={
            "invoice_number": "INV-EVAL-1",
            "customer_name": "Acme Traders",
            "invoice_date": "2026-01-05",
            "total_amount": "1200.50",
        },
        expected_status="completed",
    ),
    Case(
        name="xlsx-typed-cells",
        kind="xlsx",
        rows=(
            ("Invoice No", "Client", "Date", "Total"),
            ("INV-EVAL-2", "Blue Orchard Ltd", date(2026, 1, 9), 845.0),
        ),
        expected={
            "invoice_number": "INV-EVAL-2",
            "customer_name": "Blue Orchard Ltd",
            "invoice_date": "2026-01-09",
            "total_amount": "845.00",
        },
        expected_status="completed",
    ),
    Case(
        name="pdf-text-layer",
        kind="pdf",
        lines=INVOICE_TEXT.format(
            number="INV-EVAL-3", customer="Sunrise Stores", invoice_date="14/01/2026", total="2,310.75"
        ),
        expected={
            "invoice_number": "INV-EVAL-3",
            "customer_name": "Sunrise Stores",
            "invoice_date": "2026-01-14",
            "total_amount": "2310.75",
        },
        expected_status="needs_review",  # a text layer is only trusted at 0.72
    ),
    Case(
        name="scanned-pdf",
        kind="scan_pdf",
        lines=INVOICE_TEXT.format(
            number="INV-EVAL-4", customer="Harbour Supplies", invoice_date="20/02/2026", total="540.00"
        ),
        expected={
            "invoice_number": "INV-EVAL-4",
            "customer_name": "Harbour Supplies",
            "invoice_date": "2026-02-20",
            "total_amount": "540.00",
        },
        expected_status="needs_review",
        requires_ocr=True,
    ),
    Case(
        name="png-scan",
        kind="png",
        lines=INVOICE_TEXT.format(
            number="INV-EVAL-5", customer="Riverside Cafe", invoice_date="03/03/2026", total="99.50"
        ),
        expected={
            "invoice_number": "INV-EVAL-5",
            "customer_name": "Riverside Cafe",
            "invoice_date": "2026-03-03",
            "total_amount": "99.50",
        },
        expected_status="needs_review",
        requires_ocr=True,
    ),
    # --- Normalization the pipeline must get right ------------------------
    Case(
        name="csv-date-dmy",
        kind="csv",
        rows=(
            ("invoice_number", "customer_name", "invoice_date", "total_amount"),
            ("INV-EVAL-7", "Delta Foods", "31/12/2025", "450.00"),
        ),
        expected={
            "invoice_number": "INV-EVAL-7",
            "customer_name": "Delta Foods",
            "invoice_date": "2025-12-31",  # day-first date becomes ISO
            "total_amount": "450.00",
        },
        expected_status="completed",
    ),
    Case(
        name="csv-currency-total",
        kind="csv",
        rows=(
            ("invoice_number", "customer_name", "invoice_date", "total_amount"),
            ("INV-EVAL-8", "Echo Ltd", "2026-02-10", "₹1,250.75"),
        ),
        expected={
            "invoice_number": "INV-EVAL-8",
            "customer_name": "Echo Ltd",
            "invoice_date": "2026-02-10",
            "total_amount": "1250.75",  # currency symbol and thousands separator removed
        },
        expected_status="completed",
    ),
    Case(
        name="csv-zero-total",
        kind="csv",
        rows=(
            ("invoice_number", "customer_name", "invoice_date", "total_amount"),
            ("INV-EVAL-11", "Hotel Co", "2026-02-12", "0"),
        ),
        expected={
            "invoice_number": "INV-EVAL-11",
            "customer_name": "Hotel Co",
            "invoice_date": "2026-02-12",
            "total_amount": "0.00",  # zero is a valid amount
        },
        expected_status="completed",
    ),
    Case(
        name="csv-unicode-name",
        kind="csv",
        rows=(
            ("invoice_number", "customer_name", "invoice_date", "total_amount"),
            ("INV-EVAL-12", "Café Ünïcode", "2026-02-13", "75.25"),
        ),
        expected={
            "invoice_number": "INV-EVAL-12",
            "customer_name": "Café Ünïcode",
            "invoice_date": "2026-02-13",
            "total_amount": "75.25",
        },
        expected_status="completed",
    ),
    Case(
        name="pdf-currency-total",
        kind="pdf",
        lines=INVOICE_TEXT.format(
            number="INV-EVAL-14", customer="Juliet Imports", invoice_date="15/02/2026", total="₹2,310.75"
        ),
        expected={
            "invoice_number": "INV-EVAL-14",
            "customer_name": "Juliet Imports",
            "invoice_date": "2026-02-15",
            "total_amount": "2310.75",
        },
        expected_status="needs_review",
    ),
    Case(
        name="pdf-quantity-before-total",
        kind="pdf",
        lines=(
            "Invoice No: INV-EVAL-16\n"
            "Customer: Kilo Traders\n"
            "Invoice Date: 20/02/2026\n"
            "Total items: 3\n"
            "Total weight 4 kg\n"
            "Grand Total: 900.00"
        ),
        expected={
            "invoice_number": "INV-EVAL-16",
            "customer_name": "Kilo Traders",
            "invoice_date": "2026-02-20",
            "total_amount": "900.00",
        },
        expected_status="needs_review",
    ),
    # --- Defects that must be flagged, never invented ---------------------
    Case(
        name="csv-defects",
        kind="csv",
        rows=(
            ("invoice_number", "customer_name", "invoice_date", "total_amount"),
            ("INV-EVAL-6", "A", "not-a-date", "ten"),
        ),
        expected={
            "invoice_number": "INV-EVAL-6",
            "customer_name": "",  # too short to be a name
            "invoice_date": "",  # unparseable
            "total_amount": "",  # not a number
        },
        expected_status="needs_review",
    ),
    Case(
        name="csv-negative-total",
        kind="csv",
        rows=(
            ("invoice_number", "customer_name", "invoice_date", "total_amount"),
            ("INV-EVAL-9", "Foxtrot Ltd", "2026-02-11", "-50.00"),
        ),
        expected={
            "invoice_number": "INV-EVAL-9",
            "customer_name": "Foxtrot Ltd",
            "invoice_date": "2026-02-11",
            "total_amount": "",  # negative amounts are rejected
        },
        expected_status="needs_review",
    ),
    Case(
        name="csv-future-date",
        kind="csv",
        rows=(
            ("invoice_number", "customer_name", "invoice_date", "total_amount"),
            ("INV-EVAL-10", "Golf Ltd", "2099-01-01", "10.00"),
        ),
        expected={
            "invoice_number": "INV-EVAL-10",
            "customer_name": "Golf Ltd",
            "invoice_date": "",  # a future invoice date is rejected
            "total_amount": "10.00",
        },
        expected_status="needs_review",
    ),
    Case(
        name="csv-missing-total",
        kind="csv",
        rows=(
            ("invoice_number", "customer_name", "invoice_date", "total_amount"),
            ("INV-EVAL-15", "Kilo Ltd", "2026-02-15", ""),
        ),
        expected={
            "invoice_number": "INV-EVAL-15",
            "customer_name": "Kilo Ltd",
            "invoice_date": "2026-02-15",
            "total_amount": "",  # optional field, but its absence still needs review
        },
        expected_status="needs_review",
    ),
    Case(
        name="xlsx-formula-cells",
        kind="xlsx",
        rows=(
            ("invoice_number", "customer_name", "invoice_date", "total_amount"),
            ("INV-EVAL-13", "Mike Ltd", "2026-02-14", "=1+1"),
        ),
        expected={
            "invoice_number": "INV-EVAL-13",
            "customer_name": "Mike Ltd",
            "invoice_date": "2026-02-14",
            "total_amount": "",  # a formula is never evaluated
        },
        expected_status="needs_review",
    ),
)


def _csv_bytes(rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    for row in rows:
        writer.writerow(row)
    return "invoice.csv", buffer.getvalue().encode(), "text/csv"


def _xlsx_bytes(rows):
    workbook = Workbook()
    sheet = workbook.active
    for row in rows:
        sheet.append(list(row))
    buffer = io.BytesIO()
    workbook.save(buffer)
    return "invoice.xlsx", buffer.getvalue(), XLSX_CONTENT_TYPE


def _render_png(lines, dpi=200):
    """Rasterise the text, which is what a scanner would give us."""
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), lines, fontsize=13)
    png = page.get_pixmap(dpi=dpi).tobytes("png")
    document.close()
    return png


def _pdf_bytes(lines):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), lines, fontsize=13)
    raw = document.tobytes()
    document.close()
    return "invoice.pdf", raw, "application/pdf"


def _scan_pdf_bytes(lines):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_image(page.rect, stream=_render_png(lines))
    # deflate keeps the embedded image inside the upload size limit
    raw = document.tobytes(garbage=4, deflate=True)
    document.close()
    return "scan.pdf", raw, "application/pdf"


def _png_bytes(lines):
    return "scan.png", _render_png(lines), "image/png"


BUILDERS = {"csv": _csv_bytes, "xlsx": _xlsx_bytes, "pdf": _pdf_bytes, "scan_pdf": _scan_pdf_bytes, "png": _png_bytes}


def build(case):
    """Return (filename, bytes, content_type) for one case."""
    payload = case.rows if case.kind in {"csv", "xlsx"} else case.lines
    return BUILDERS[case.kind](payload)
