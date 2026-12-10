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

## API
- `GET/POST /api/documents/` (multipart field `file`)
- `GET /api/documents/<id>/` and `/download/`
- `POST /api/documents/<id>/extract/`
- `GET /api/accounts/me/`

## Docs
`docs/requirements.md`, `docs/role_permission_matrix.md`, `docs/schema.md`, `samples/`.

## Security
Private storage outside web root, magic-byte validation, SHA-256 duplicate detection, per-owner access (404 for others), audit log, secrets only in `.env`.
