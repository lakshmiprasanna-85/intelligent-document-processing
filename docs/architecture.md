# Architecture

A Django 5.2 monolith with a REST API (Django REST Framework). One codebase serves
the web pages and the API, runs extraction either inline or in a Celery worker, and
keeps every uploaded and generated file in private storage.

## The big picture

```mermaid
flowchart LR
    user([Uploader / Reviewer / Admin]) -->|pages and /api| web[Django app]
    web --> db[(Database<br/>SQLite or PostgreSQL)]
    web --> store[(Private file storage<br/>outside the web root)]
    web -. "CELERY_BROKER_URL set" .-> redis[(Redis)]
    redis --> worker[Celery worker]
    worker --> db
    worker --> store
    sched["run_scheduled_tasks<br/>or Celery beat"] --> web
    ocr[Tesseract OCR<br/>optional] --- web
```

Redis, the worker and Tesseract are optional. Without a broker everything runs
inline in the request, and without Tesseract the OCR paths are skipped.

## Apps

| App | Responsibility | Key modules |
|---|---|---|
| `accounts` | Custom user with Admin, Reviewer and Uploader roles; login | `models.py`, `permissions.py` |
| `documents` | Upload validation, private storage, duplicate detection, downloads, review pages, API | `validators.py`, `storage.py`, `services.py`, `selectors.py` |
| `processing` | Job lifecycle, readers (CSV, Excel, PDF text, OCR), validation and normalization, reviewer corrections, KPIs | `services.py`, `ocr.py`, `review.py`, `kpis.py` |
| `reports` | Excel and PDF reports built from one shared data set | `data.py`, `writers.py`, `pdf_writer.py`, `services.py` |
| `automation` | Scheduled tasks, run history, retries, error report, Celery hand-off | `services.py`, `queue.py`, `tasks.py` |
| `audit` | Append-only record of sensitive actions | `services.py` |

Each app keeps rules in `services.py` and read queries in `selectors.py`, so views
stay thin and the same rules serve the pages, the API and background tasks.

## Life of a document

```mermaid
stateDiagram-v2
    [*] --> queued: upload accepted
    queued --> processing: extraction starts
    processing --> completed: every field validated
    processing --> needs_review: a field is low confidence, missing, malformed or duplicate
    processing --> failed: file cannot be read
    needs_review --> completed: reviewer corrections validated
    failed --> queued: retry (up to 3 attempts)
    queued --> cancelled
    needs_review --> cancelled
```

1. **Upload.** The file is checked by extension, magic bytes, size and (for
   workbooks) macros and zip-bomb limits. It is stored under a UUID name in private
   storage with a SHA-256 checksum; a repeat upload by the same owner is rejected.
   A `queued` job is created and the event is audited.
2. **Extraction.** `extract_or_retry` moves the job to `processing` and picks a
   reader by file type: CSV and Excel read the first data row (confidence 0.98), a PDF
   with a text layer is parsed with label patterns (0.72), and a scan or image goes
   through Tesseract (0.55). Each field is validated and normalized (ISO date,
   two-decimal amount, duplicate invoice numbers flagged).
3. **Decision.** Anything below 0.80 confidence, or not `ok`, sends the job to
   `needs_review`. A failure is recorded with a generic message; the detail goes to the
   log.
4. **Review.** A reviewer edits the four fields. Corrections are validated with the
   same rules, stored at confidence 1.000 with source "Manual review", and the job
   completes once no required field is missing, malformed or duplicated.
5. **Reports.** Only `completed` jobs become invoice rows. The Excel and PDF writers
   receive the same `ReportData` object and never query the database.

## Background and scheduled work

- **Inline (default).** The Extract button runs the extraction during the request.
- **Celery.** With `CELERY_BROKER_URL` set, the same button queues `process_job` for
  a worker, which retries with a growing delay up to 3 attempts. If the broker cannot
  be reached the app falls back to inline processing instead of leaving the job queued.
- **Scheduled tasks.** A `ScheduledTask` (every 15 minutes, hourly or daily) runs as its
  owner, so it only sees that owner's documents. `run_scheduled_tasks` (or Celery beat)
  claims each due task with a single conditional update, so two schedulers never run the
  same task twice. Every run is stored as a `TaskRun`.

## Security boundaries

- Authorisation is enforced in querysets: documents, reports, tasks and run history
  are filtered by owner (Admins and, for documents, Reviewers see more). Another user's
  object is a 404, never a 403, so existence is not revealed.
- Uploaded and generated files are never served by the web server. Every download goes
  through a permission-checked view and is audited.
- Text from documents is untrusted: templates autoescape it, PDF text is escaped for
  ReportLab, and spreadsheet cells and CSV exports defuse formulas.
- Secrets live only in `.env`; the app refuses to start without a `SECRET_KEY` when
  `DEBUG` is off. See `security_review.md` for the 20 controls and their tests.

## Decisions and trade-offs

| Decision | Why | Cost |
|---|---|---|
| One Django monolith | Simple to run and review for a four-week project | Scaling means scaling the whole app |
| Celery and Redis optional | Redis does not run natively on Windows, and a reviewer should be able to run the project with `pip install` alone | Two code paths to test; CI runs the suite both ways |
| Fixed confidence per reader | Easy to explain and test | A clean PDF always goes to review (0.72 < 0.80) |
| Label patterns in code | No configuration surface to secure or misconfigure | New invoice layouts need a code change |
| Only the first row of a CSV or Excel file | Matches the one-invoice-per-file brief | Multi-row files lose data (known limitation) |
| SQLite by default, PostgreSQL in CI and production | Zero setup locally, realistic in CI | Some behaviour differences are only caught in the PostgreSQL job |
