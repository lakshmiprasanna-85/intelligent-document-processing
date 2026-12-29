# Changelog

All notable changes to the Intelligent Document Processing platform are
recorded here. The project follows a four-week delivery plan; each week is a
release milestone.

## [Unreleased]

- Added `docs/architecture.md` and `docs/kpis.md`, and the `kpi_report` management command that computes the operational KPIs from live data.

## [1.0.0] - 2026-12-29

First release. Weeks 1 to 4 are complete.

### Week 4 - accuracy, security and release

- Expanded the accuracy evaluation set from 6 to 15 cases across CSV, Excel,
  digital PDF, scanned PDF and PNG, covering currency symbols, day-first
  dates, zero and negative amounts, future dates, Unicode names, missing
  optional fields and formula cells.
- Added per-field and per-reader accuracy reporting, plus a 95% release gate
  enforced by `scripts/run_evaluation.py` and `tests/test_evaluation.py`.
- Added `--json` and `--min-accuracy` options to the evaluation script.
- Currency symbols are now stripped from amounts, and the PDF total pattern
  tolerates a currency code and up to three symbol characters between the label
  and the number (but no letters, so `Total items: 3` is not read as an amount).
- Hardened production settings: `HttpOnly` and `SameSite=Lax` session cookies,
  `Cross-Origin-Opener-Policy`, `CSRF_TRUSTED_ORIGINS`, and an opt-in
  `SECURE_PROXY_SSL_HEADER` for reverse proxies.
- Added `tests/test_security.py` (deploy check, security headers, CSRF, cookie
  flags, XSS escaping, private storage, path traversal, open redirect) and
  `docs/security_review.md`.
- Added `docs/deployment.md`, `CHANGELOG.md`, a CI workflow and the `1.0.0`
  version number.
- CI now fails on a deploy-check warning (`--fail-level WARNING`), on a missing
  migration, on a failing test and on a below-threshold evaluation run. A second
  job installs `requirements-worker.txt` so the Celery background path is tested
  too instead of being skipped.
- Declared `Pillow` (used by OCR) and raised the `PyMuPDF` floor to 1.24.4 for
  the `pymupdf` import name.
- The test settings and the evaluation script can run against PostgreSQL
  (`TEST_DB_ENGINE=postgres`); a third CI job does exactly that. The evaluation
  now uses a throwaway test database, so it never migrates the configured one.
- Added the MIT licence.

### Week 3 - reports, background and scheduled jobs

- Excel and PDF reports with a shared data model and permission-checked
  downloads.
- Background processing with optional Celery and Redis, inline fallback.
- Scheduled tasks, run history, automatic retries with back-off, an Automation
  page and an error report with CSV download.

### Week 2 - extraction, OCR and review

- CSV, Excel, PDF text-layer and Tesseract OCR extraction.
- Per-field confidence, states and normalization.
- Review screen with corrections, re-validation and duplicate detection.
- Evaluation set and pytest coverage for extraction failures.

### Week 1 - foundation

- Django project with Admin, Reviewer and Uploader roles.
- Secure upload validation, private storage, duplicate detection and audit log.
- Processing-job lifecycle with retries and status history.
