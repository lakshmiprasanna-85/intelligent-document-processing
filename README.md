# Intelligent Document Processing & Workflow Automation

Django + DRF platform that accepts PDF, CSV, Excel and image uploads, validates them securely, and tracks processing jobs. Week 1 delivers the secure upload and job foundation; extraction, OCR, reports and scheduling follow in Weeks 2-4.

## Setup
```
python -m venv venv
venv\Scripts\activate          # Windows
pip install -r requirements.txt
copy .env.example .env         # then edit values (never commit .env)
```
Create a PostgreSQL database named `idp_db`, put its credentials in `.env`, then:
```
python manage.py migrate
python scripts/seed_demo_data.py
python manage.py runserver
```
Open http://127.0.0.1:8000 and sign in with `demo_uploader`, `demo_reviewer` or `demo_admin` (password = `SEED_PASSWORD`).

## Tests
```
python -m pytest
```

## Week 2: invoice extraction

Queued documents can be processed through the detail-page **Extract invoice fields** action or `POST /api/documents/<id>/extract/`. CSV and `.xlsx` files use their first data row; text-based PDFs use conservative labels. Images and scanned PDFs are flagged for review rather than returning invented data. Each field records its source, confidence, normalized value and state (`ok`, `low_confidence`, `missing`, `malformed`, `duplicate`).

## Review and corrections

Jobs in `needs_review` show a **Review and correct fields** link on the detail page (`/documents/<id>/jobs/<job>/review/`). Corrections are re-validated with the same rules as extraction, stored at confidence `1.000` with source `Manual review`, and the job only moves to `completed` once invoice number, customer name and invoice date are no longer missing, malformed or duplicated. Corrections can be saved without completing, and each save is logged on the job and written to the audit log.

## API
- `GET/POST /api/documents/` (multipart field `file`)
- `GET /api/documents/<id>/` and `/download/`
- `POST /api/documents/<id>/extract/`
- `GET /api/accounts/me/`

## Docs
`docs/requirements.md`, `docs/role_permission_matrix.md`, `docs/schema.md`, `samples/`.

## Security
Private storage outside web root, magic-byte validation, SHA-256 duplicate detection, per-owner access (404 for others), audit log, secrets only in `.env`.

## Week 2: scans, spreadsheets and evaluation

- `.xlsx` is read with **openpyxl** (`data_only=True`, so formulas are never executed and an uncached formula cell counts as missing). Typed cells are normalized: a real date becomes `YYYY-MM-DD`, a number becomes a two-decimal amount.
- A PDF with a text layer is read with PyMuPDF at 0.72 confidence.
- A scanned PDF (no text layer) or an uploaded `.png`/`.jpg` is read with **Tesseract OCR** at 0.55 confidence, below the 0.8 review threshold, so OCR output always goes to `needs_review`.
- Tesseract is optional at runtime: without the binary extraction still succeeds and the fields are left for a reviewer.

Install Tesseract with `sudo apt-get install tesseract-ocr` (Debian/Ubuntu) or the [Windows installer](https://github.com/UB-Mannheim/tesseract/wiki). On Windows, add the install folder (for example `C:\Program Files\Tesseract-OCR`) to your PATH and open a new terminal; without it, tests for scans are skipped and scanned files go to review.

`evaluation/cases.py` holds six documents - CSV, Excel, digital PDF, scanned PDF, PNG and one deliberately broken invoice - each with the values a correct extraction must produce. Cases are built at run time, so no binary fixtures are committed. Run them with:

```
python scripts/run_evaluation.py
```

It prints a score per case and exits non-zero on a mismatch; the same set runs under pytest as `tests/test_evaluation.py`.
