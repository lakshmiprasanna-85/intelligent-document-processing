# Deployment guide (release 1.0.0)

This guide takes the project from a fresh checkout to a running, hardened
installation. It assumes a Linux server and a reverse proxy that terminates
TLS; the same steps work on Windows with the paths adjusted.

## 1. Prerequisites

- Python 3.12 or newer.
- Tesseract OCR (optional but recommended for scanned files).
- PostgreSQL for anything beyond a demo (SQLite is fine locally).
- A reverse proxy such as nginx for TLS, static files and rate limiting.

```
sudo apt-get install python3-venv tesseract-ocr
python3 -m venv venv
. venv/bin/activate
pip install -r requirements.txt
# Only when Celery/Redis is used:
pip install -r requirements-worker.txt
```

## 2. Configuration

Copy `.env.example` to `.env` and set at least:

| Setting | Production value |
|---|---|
| `DEBUG` | `False` |
| `SECRET_KEY` | a long random value, never committed |
| `ALLOWED_HOSTS` | your public host name(s) |
| `DB_ENGINE` | `postgres` (and the `DB_*` values) |
| `PRIVATE_STORAGE_ROOT` | a path outside the web root, on durable storage |
| `HTTPS` | `True` when served over TLS |
| `TRUST_PROXY_HEADERS` | `True` behind a TLS-terminating proxy |
| `CSRF_TRUSTED_ORIGINS` | your public origin, for example `https://idp.example.com` |

Generate the key with:

```
python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"
```

Keep `.env` readable only by the service account (`chmod 600 .env`).

## 3. Database and static files

```
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py createsuperuser
```

`collectstatic` fills `STATIC_ROOT`. Django does not serve static files when
`DEBUG=False`; point the reverse proxy at that folder, for example:

```
location /static/ {
    alias /srv/idp/staticfiles/;
    expires 7d;
}
```

Never expose `PRIVATE_STORAGE_ROOT` through the proxy. Uploaded files are only
returned by the permission-checked download views.

## 4. Application server

```
pip install gunicorn
gunicorn config.wsgi:application \
    --bind 127.0.0.1:8000 \
    --workers 3 \
    --access-logfile - \
    --error-logfile -
```

Run it under systemd (or your process manager of choice) so it restarts on
failure. The proxy should forward `X-Forwarded-Proto` and set a request-body
limit no larger than `MAX_UPLOAD_SIZE_MB`.

## 5. Scheduled tasks

Without Redis, run the scheduler as a second service:

```
python manage.py run_scheduled_tasks --loop
```

or once a minute from cron:

```
* * * * * cd /srv/idp && venv/bin/python manage.py run_scheduled_tasks
```

With Celery enabled (`CELERY_BROKER_URL` set), start a worker and beat instead:

```
celery -A config worker -l info
celery -A config beat -l info
```

Bind Redis to a private network and set a password.

## 6. Verify the release

```
python manage.py check --deploy
python -m pytest
python scripts/run_evaluation.py
```

`check --deploy` must print no warnings (use `--fail-level WARNING` so a warning
exits non-zero), the test suite must pass, and the evaluation script must report
at least 95% check accuracy. On a server without Tesseract the two OCR cases are
skipped, not failed.

## 7. Backups and monitoring

- Back up the database and `PRIVATE_STORAGE_ROOT` together; a report or
  document row is useless without its stored file.
- `logs/app.log` rotates at 1 MB with three backups. Ship it to your log
  collector if you have one.
- Watch the **Automation** page and the **Error report** for failed documents
  and failed task runs.
- The audit log records logins, uploads, downloads, status changes and report
  actions.

## 8. Security checklist

- `DEBUG=False`, `HTTPS=True`, a strong `SECRET_KEY`.
- `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` list only real hosts.
- `.env` is not in version control and is readable only by the service.
- The private storage folder is outside the web root and not proxied.
- Login is rate-limited at the proxy (Django has no built-in limiter).
- Uploads are scanned for malware if users are untrusted.
- `pip-audit -r requirements.txt` reports no known vulnerabilities.

See `docs/security_review.md` for the full findings and residual risks.
