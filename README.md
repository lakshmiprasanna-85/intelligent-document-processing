# Intelligent Document Processing & Workflow Automation

A Django + Django REST Framework platform that accepts PDF, CSV, Excel and image uploads, validates them securely, extracts invoice fields (including OCR for scans), lets a reviewer correct the results, and keeps a full processing history.

## Project status

| Week | Focus | Status |
|---|---|---|
| 1 | Requirements, secure uploads, processing-job foundation | Done |
| 2 | Text extraction, OCR, validation, review screen, evaluation set | Done |
| 3 | Excel/PDF reports, background and scheduled jobs | Done |
| 4 | Accuracy evaluation, security review, release | Done - release 1.0.0 |

## Setup (Windows)

```
python -m venv venv
venv\Scripts\activate
python -m pip install -r requirements.txt
copy .env.example .env
```

Edit `.env` and set `SECRET_KEY` to a long random value (generate one with `python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"`). Never commit `.env`.

The database defaults to SQLite, so no extra setup is needed. To use PostgreSQL instead, create a database named `idp_db`, set `DB_ENGINE=postgres` and the `DB_*` values in `.env`.

```
python manage.py migrate
python scripts/seed_demo_data.py
python manage.py runserver
```

Open http://127.0.0.1:8000 and sign in as `demo_uploader`, `demo_reviewer` or `demo_admin` (password = `SEED_PASSWORD` in `.env`). Try the files in `samples/`.

## Tests and evaluation

```
python -m pytest
python scripts/run_evaluation.py
python scripts/run_evaluation.py --json evaluation-report.json --min-accuracy 0.95
```

`evaluation/cases.py` holds 15 documents (CSV, Excel, digital PDF, scanned PDF and PNG), including a deliberately broken invoice. They cover clean files, currency symbols, day-first dates, zero and negative amounts, future dates, Unicode names, missing optional fields and formula cells. Cases are built at run time, so no binary fixtures are committed. Each case is scored on four fields and the resulting job status; the script reports accuracy per case, per field and per reader, and exits non-zero when a case mismatches or overall check accuracy is below the **95% release threshold**. The same set runs under pytest as `tests/test_evaluation.py`.

With Tesseract installed the two OCR cases run (75 checks); without it they are skipped, not failed (65 checks). See `docs/evaluation.md` for the case list and metrics.

## How it works

### Week 1: uploads and jobs

- Roles: Admin, Reviewer and Uploader. Uploaders see only their own documents; Reviewers and Admins see all. Other users get a 404, not a 403.
- Uploads are validated on the server: allowed extensions, size limit, file content (magic bytes), no Excel macros, filename sanitizing, and SHA-256 duplicate detection per user.
- Files are stored in private storage outside any web-served folder and are only returned through a permission-checked download.
- Each upload creates a processing job with a status (`queued`, `processing`, `needs_review`, `completed`, `failed`, `cancelled`), a log, and a retry limit of 3.
- Logins, uploads, downloads and status changes are written to an audit log.

### Week 2: extraction, OCR and review

Extraction runs from the **Extract invoice fields** button on the document page or `POST /api/documents/<id>/extract/`.

| Input | Reader | Confidence |
|---|---|---|
| CSV | `csv` module, first data row | 0.98 |
| Excel (.xlsx) | openpyxl, `data_only=True` (formulas are never executed) | 0.98 |
| PDF with a text layer | PyMuPDF text and label patterns | 0.72 |
| Scanned PDF or image (.png/.jpg) | Tesseract OCR | 0.55 |

Each field (invoice number, customer name, invoice date, total amount) records its source, confidence, normalized value and a state: `ok`, `low_confidence`, `missing`, `malformed` or `duplicate`. Anything below 0.8 confidence goes to `needs_review`, so PDF and OCR results are always checked by a person.

A file that cannot be read (corrupt, password protected) ends as a `failed` job with an "Extraction failed" message and a **Retry extraction** button, never a server error.

**Review and corrections.** Jobs in `needs_review` show a **Review and correct fields** link (`/documents/<id>/jobs/<job>/review/`). Corrections are re-validated with the same rules as extraction, stored at confidence 1.000 with source `Manual review`, and the job only becomes `completed` once invoice number, customer name and invoice date are valid and not duplicated. Each save is logged on the job and in the audit log.

### Week 3: reports

The **Reports** page generates a formatted Excel workbook (`.xlsx`, built with openpyxl) or a PDF summary (`.pdf`, built with ReportLab) from the documents you can see. Both formats are built from the same data, so the numbers always match. The PDF has a title block, a count of documents per job status, a table of completed invoices and "Page X of Y" numbering; text from documents is escaped, so it prints literally.

- **Summary** sheet: generation time, who generated it, number of documents, number of completed invoices, total amount, and a count of documents per job status.
- **Invoices** sheet: one row per *completed* (validated) job with document, owner, invoice number, customer, invoice date, total amount, lowest field confidence and reader. Dates and amounts are real Excel date and number cells, taken from the normalized (and reviewer-corrected) values.
- Jobs that are still queued, in review or failed are counted in the summary but never listed as invoices.
- Text from documents is always stored as text, so a value such as `=HYPERLINK(...)` can never run as a formula.
- Reports are stored in private storage with a checksum and size. Uploaders, Reviewers and Admins can generate one; you can only download your own, and Admins can download any. Generating and downloading are written to the audit log.

### Installing Tesseract (optional)

Tesseract is optional at runtime: without it, extraction still works and scanned files go to review. To read scans:

- Windows: install from the [UB Mannheim installer](https://github.com/UB-Mannheim/tesseract/wiki), add the install folder (for example `C:\Program Files\Tesseract-OCR`) to your PATH, and open a new terminal.
- Debian/Ubuntu: `sudo apt-get install tesseract-ocr`

Tests that need an optional extra are skipped, not failed: three OCR tests need Tesseract and
five background tests need Celery. Without either, 161 pass and 8 skip; with Celery, 166 pass and
3 skip. CI runs the suite three times: with the base requirements, with
`requirements-worker.txt` so the Celery background path is covered, and against a
PostgreSQL service so the production database is covered (`TEST_DB_ENGINE=postgres`).

### Week 3: background and scheduled jobs

The **Automation** page shows scheduled tasks and the run history; the **Error report** (linked from it) lists failed documents and failed task runs, with a CSV download.

- **Scheduled tasks** run every 15 minutes, hourly or daily, with their owner's permissions (an Uploader's task only sees that Uploader's documents). Two kinds: *process queued documents (and retry failed ones)* and *generate a report* (Excel or PDF). Each run is saved with its trigger, status, counts and a plain-language result; unexpected errors are logged in full but only a generic message is shown. Deleting a task keeps its history.
- **Automatic retries:** a failed document is retried by the "process queued documents" task after a back-off of 5 minutes x the attempt number (`RETRY_BACKOFF_MINUTES`), up to 3 attempts in total. After that it stays failed and appears in the error report.
- **Running the scheduler (no Redis needed):** `python manage.py run_scheduled_tasks --loop` checks every minute. Without `--loop` it checks once, so it also works from Windows Task Scheduler or cron.
- **Celery + Redis (optional):** leave `CELERY_BROKER_URL` empty and everything runs inline in the request, as in Week 2. Set it (for example `redis://localhost:6379/0`) after `python -m pip install -r requirements-worker.txt`, and the Extract and Retry buttons queue the document for a worker instead. Start the worker with `celery -A config worker -l info` (add `--pool=solo` on Windows) and the scheduler with `celery -A config beat -l info`. Redis does not run natively on Windows; use Docker or WSL. If the broker cannot be reached, the app falls back to inline processing instead of leaving documents queued.

### Week 4: accuracy, security and release

- **Accuracy evaluation.** The set now has 15 cases and scores every field plus the job status. The runner reports accuracy per case, per field and per reader, and a build only ships when every case matches and overall check accuracy is at least 95%. Currency symbols are normalized, and the PDF total pattern tolerates a short separator (such as a currency symbol or its glyph) between the label and the number. See `docs/evaluation.md`.
- **Security review.** `docs/security_review.md` records 20 controls with the test that proves each one. Production settings now add `HttpOnly` and `SameSite=Lax` session cookies, `Cross-Origin-Opener-Policy`, `CSRF_TRUSTED_ORIGINS` and an opt-in `SECURE_PROXY_SSL_HEADER` for reverse proxies. `python manage.py check --deploy` is clean when `HTTPS=True`. `tests/test_security.py` covers the deploy check, security headers, CSRF, cookie flags, XSS escaping, private storage, path traversal and open redirects.
- **Release.** Version `1.0.0`, `CHANGELOG.md`, `docs/deployment.md` and a GitHub Actions workflow that runs the deploy check, the full test suite and the accuracy gate. The README keeps a text-only status update; UI screenshots are intentionally not committed yet.

## API

- `GET/POST /api/documents/` (multipart field `file`)
- `GET /api/documents/<id>/` and `/download/`
- `POST /api/documents/<id>/extract/` (returns 202 and the job id when background processing is on)
- `GET/POST /api/reports/` (POST creates a report; send `format` as `xlsx` (default) or `pdf`), `GET /api/reports/<id>/download/`
- `GET /api/accounts/me/`

## Documentation

`docs/requirements.md` (supported formats and extraction fields), `docs/architecture.md` (components, document life cycle, trade-offs), `docs/kpis.md` (accuracy and operational KPIs; `python manage.py kpi_report`), `docs/role_permission_matrix.md`, `docs/schema.md` (data model), `docs/evaluation.md` (accuracy set, metrics and release gate), `docs/security_review.md` (controls, evidence and residual risks), `docs/deployment.md` (production checklist), `CHANGELOG.md` (release history), `samples/` (synthetic sample files).

## Security

Private storage outside the web root, magic-byte validation, SHA-256 duplicate detection, per-owner access (404 for others), audit log, secure-by-default settings (DEBUG off unless set), secrets only in `.env`, and synthetic demo data only. Week 4 adds `HttpOnly`/`SameSite` session cookies, `Cross-Origin-Opener-Policy`, `CSRF_TRUSTED_ORIGINS`, opt-in proxy TLS handling, a clean `check --deploy` when `HTTPS=True`, and `tests/test_security.py`. See `docs/security_review.md` for the full review.

## Known limitations

- The 100% accuracy score is on a small synthetic evaluation set with clean scans (see `docs/evaluation.md`), so it is not an accuracy estimate for real, messy invoices.
- CSV and Excel extraction reads only the first data row.
- Extraction rules (header aliases and PDF label patterns) are defined in code, not yet configurable.
- Scheduled tasks are checked once a minute at best, and the Redis/Celery path needs Docker or WSL on Windows (the inline mode and `run_scheduled_tasks` do not).
- In background mode the document page does not refresh by itself; reload it to see the new status.
- The PDF report uses the built-in PDF fonts, so characters outside Western European alphabets print as `?`.

## Contributors

- Lakshmi Prasanna Kolli ([@lakshmiprasanna-85](https://github.com/lakshmiprasanna-85))
- Abhinav Shukla ([@abhinavshukla152005-beep](https://github.com/abhinavshukla152005-beep))

## Licence

MIT, see [LICENSE](LICENSE).
