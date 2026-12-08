# Deploying

Any host that runs a Python web process with PostgreSQL, a persistent disk and scheduled jobs works (Render,
Railway, Fly and so on).

## Service

| Setting | Value |
|---|---|
| Build | `pip install -r requirements-live.txt` |
| Start | `gunicorn leadbase.wsgi` (from `Procfile`) |
| Release | `python manage.py migrate --noinput && python manage.py collectstatic --noinput` |
| Database | PostgreSQL, via `DATABASE_URL` |
| Disk | Persistent volume for uploads, e.g. `/data/media` |
| Health check | `GET /health/` returns `{"ok": true}` when the app and database respond |

## Environment variables

Setting `DJANGO_SECRET_KEY` switches off debug and makes cookies HTTPS-only. `DJANGO_DEBUG=1` turns debug back
on; don't leave it set.

| Variable | Purpose |
|---|---|
| `DJANGO_SECRET_KEY` | `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated domains |
| `SITE_URL` | Full site address, used in email links |
| `DATABASE_URL` | PostgreSQL connection string |
| `DJANGO_MEDIA_ROOT` | Path on the persistent disk |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | SMTP |
| `ANTHROPIC_API_KEY` | Real AI answers; without it, AI features use built-in rules |
| `CARTO_API_KEY` | Map tiles on the default map |
| `GOOGLE_MAPS_API_KEY`, `GOOGLE_MAPS_MAP_ID` | Optional Google map for Build a List |
| `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY` | Cloudflare Turnstile bot check on sign-up |
| `SENTRY_DSN` | Error reporting |
| `DJANGO_HSTS_SECONDS`, `DJANGO_HSTS_SUBDOMAINS`, `DJANGO_HSTS_PRELOAD` | HSTS, once the domain is final |

`python manage.py check --deploy` also flags any unfilled `[BRACKET]` placeholders left in the legal pages
(`leadbase.W001`).

## Scheduled jobs

| Command | Schedule |
|---|---|
| `python manage.py daily_cleanup` | Daily |

## First deploy

1. `python manage.py createsuperuser`, then log in and set up two-step login (required for staff).
2. Run `python manage.py check --deploy` and fix what it lists.
3. Fill in Site settings in the admin (business details, support email, social links).
4. Point an uptime monitor at `/health/`.
