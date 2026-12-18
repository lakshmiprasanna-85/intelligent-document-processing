# Requirements and extraction-field specification (Week 1)

## Supported uploads
| Type | Extensions | Checks |
|---|---|---|
| PDF | .pdf | `%PDF-` signature |
| CSV | .csv | no NUL bytes, UTF-8 |
| Excel | .xlsx | valid zip with workbook, no macros, size/entry limits |
| Image | .png, .jpg, .jpeg | PNG / JPEG signature |

Limit: `MAX_UPLOAD_SIZE_MB` (default 10 MB). Empty files, renamed files and duplicates (same SHA-256 for the same user) are rejected.

## Reading each type

| Type | Reader | Confidence |
|---|---|---|
| CSV | `csv` module, first data row | 0.98 |
| Excel | openpyxl (`data_only=True`, formulas never evaluated) | 0.98 |
| PDF with a text layer | PyMuPDF text, label patterns | 0.72 |
| Scanned PDF (no text layer) | Tesseract OCR on rendered pages | 0.55 |
| Image (`.png`, `.jpg`) | Tesseract OCR | 0.55 |

OCR sits below the 0.8 review threshold, so an OCR result is never auto-completed. Tesseract is optional at runtime: without the binary the fields stay missing and the job goes to review.

## Extraction fields (implemented in Week 2)
| Field | Type | Required | Validation |
|---|---|---|---|
| invoice_number | text | yes | non-empty, matches configured pattern, unique per document set |
| customer_name | text | yes | non-empty |
| invoice_date | date | yes | ISO or dd/mm/yyyy, not in the future |
| total_amount | decimal | no | numeric, >= 0 |

Each extracted value will carry a confidence (0-1) and a state: `ok`, `low_confidence`, `missing`, `malformed`, `duplicate`.

## Processing states
queued -> processing -> needs_review | completed | failed; failed -> queued (retry, max 3 attempts); queued/needs_review -> cancelled.

A file that cannot be read (corrupt, truncated, password protected) moves the job to `failed` with an `Extraction failed` message instead of raising a 500. The detail page shows the message and a **Retry extraction** button, and the API answers `422` with `{"code": "extraction_failed"}`.

## Roles
See `role_permission_matrix.md`.

## Non-functional
Secrets in environment variables, private storage outside web root, audit log of logins/uploads/downloads/status changes, structured rotating logs.
