# Security review (Week 4)

This review covers the whole application: accounts, uploads, extraction,
review, reports, automation and the API. Every item that can be tested is
covered by a test in `tests/`, so a regression fails the build rather than
relying on a checklist.

## How to reproduce

```
python manage.py check --deploy --fail-level WARNING   # DEBUG=False, HTTPS=True
python -m pytest
```

`tests/test_security.py::test_deploy_check_is_clean_with_production_https_settings`
runs `check --deploy` with HTTPS switched on and fails if Django reports any
warning. Without HTTPS the two transport warnings (`security.W004` and
`security.W008`) are expected and are explained under *Transport* below.

## Findings

| # | Area | Risk | Control | Evidence |
|---|---|---|---|---|
| 1 | Authentication | Anonymous access to documents or reports | Every page is `@login_required`; the API uses `IsAuthenticated` | `tests/test_document_access.py`, `tests/test_accounts.py` |
| 2 | Authorisation | One user reads another user's file (IDOR) | Querysets are scoped to the owner; others get 404, never 403 | `tests/test_document_access.py`, `tests/test_report_access.py` |
| 3 | Roles | Uploader performs reviewer/admin actions | Role checks and per-owner querysets | `tests/test_review.py`, `tests/test_automation.py` |
| 4 | CSRF | Cross-site form or API POST | `CsrfViewMiddleware` plus DRF `SessionAuthentication` | `tests/test_security.py` |
| 5 | XSS | Uploaded text runs as script | Django autoescaping everywhere; no `safe` on user data; PDF text escaped | `tests/test_security.py`, `tests/test_pdf_report.py` |
| 6 | SQL injection | Crafted value changes a query | ORM only, no raw SQL or string-built queries | code review |
| 7 | Upload type | Renamed executable or wrong format | Extension allow-list and magic-byte check | `tests/test_documents.py` |
| 8 | Upload content | Macro virus or zip bomb in a workbook | `vbaProject` rejected; entry and uncompressed-size limits | `tests/test_documents.py` |
| 9 | Upload size | Disk or memory exhaustion | `MAX_UPLOAD_SIZE_BYTES` enforced before reading the body | `tests/test_documents.py` |
| 10 | Path traversal | Filename escapes the storage folder | `sanitize_filename` keeps the final component and strips control characters | `tests/test_security.py`, `tests/test_documents.py` |
| 11 | Private files | Uploaded file served directly by the web server | Storage is outside the web root, `base_url` is `None`, no `MEDIA_URL`; downloads are permission-checked | `tests/test_security.py`, `tests/test_project_config.py` |
| 12 | Formula injection | A customer name becomes an Excel formula | Workbook cells are forced to string type; the error CSV prefixes `=`, `+`, `-`, `@` | `tests/test_reports.py`, `tests/test_automation.py` |
| 13 | Duplicate upload | Same file uploaded twice under one account | SHA-256 uniqueness per owner, 409 response | `tests/test_documents.py` |
| 14 | Extraction failure | A corrupt file returns a 500 or leaks a traceback | Job moves to `failed` with a generic message; details go to the log | `tests/test_extraction_failures.py` |
| 15 | Secrets | `SECRET_KEY` or credentials in git | Secrets only in `.env` (git-ignored); the app refuses to start without a key when `DEBUG=False` | `tests/test_project_config.py`, `tests/test_security.py` |
| 16 | Transport | Session stolen over plain HTTP | `Secure`, `HttpOnly` and `SameSite=Lax` cookies; `HTTPS=True` adds SSL redirect, HSTS and preload | `tests/test_security.py` |
| 17 | Headers | MIME sniffing, framing, referrer leaks | `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, `Cross-Origin-Opener-Policy: same-origin` | `tests/test_security.py` |
| 18 | Open redirect | `?next=` sends a user to another site | Django's `LoginView` validates the host before redirecting | `tests/test_security.py` |
| 19 | Audit | No trace of sensitive actions | Logins, uploads, downloads, status changes and report actions are recorded | `tests/test_audit.py` |
| 20 | Resource use | OCR or a report runs without bound | OCR reads at most 5 pages; reports cap the number of rows; uploads are size-limited | `tests/test_automation.py`, `tests/test_reports.py` |

## Transport settings

When the site is served over TLS, set `HTTPS=True`. That switches on
`SECURE_SSL_REDIRECT`, `SECURE_HSTS_SECONDS`, `SECURE_HSTS_INCLUDE_SUBDOMAINS`
and `SECURE_HSTS_PRELOAD`, and makes `manage.py check --deploy` clean.

Behind a reverse proxy, also set `TRUST_PROXY_HEADERS=True` so Django reads
`X-Forwarded-Proto`. Add the public host to `CSRF_TRUSTED_ORIGINS` and
`ALLOWED_HOSTS`.

## Dependency review

Run this before a release:

```
python -m pip install pip-audit
pip-audit -r requirements.txt
```

Update any package with a reported advisory and re-run the test suite. The
runtime pins are in `requirements.txt`; Celery and Redis are optional and live
in `requirements-worker.txt`.

## Residual risks

These are accepted for this release and should be handled by the deployment:

- **No login rate limiting.** Django has none built in. Put the app behind a
  reverse proxy that limits `/accounts/login/`, or add `django-axes`.
- **No antivirus scan.** Uploads are validated by type and content signature,
  not scanned for malware. Add ClamAV or a similar scanner for untrusted users.
- **OCR is not authoritative.** Scanned documents always go to review; that is
  the designed control, not a defect.
- **Redis is unauthenticated by default.** When Celery is enabled, bind Redis to
  a private network and set a password.
- **PDF report fonts.** The built-in PDF fonts cover Western European alphabets
  only; other characters print as `?`. Use a Unicode font if that matters.
