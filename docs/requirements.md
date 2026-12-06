# Requirements and extraction-field specification (Week 1)

## Supported uploads
| Type | Extensions | Checks |
|---|---|---|
| PDF | .pdf | `%PDF-` signature |
| CSV | .csv | no NUL bytes, UTF-8 |
| Excel | .xlsx | valid zip with workbook, no macros, size/entry limits |
| Image | .png, .jpg, .jpeg | PNG / JPEG signature |

Limit: `MAX_UPLOAD_SIZE_MB` (default 10 MB). Empty files, renamed files and duplicates (same SHA-256 for the same user) are rejected.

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

## Roles
See `role_permission_matrix.md`.

## Non-functional
Secrets in environment variables, private storage outside web root, audit log of logins/uploads/downloads/status changes, structured rotating logs.
