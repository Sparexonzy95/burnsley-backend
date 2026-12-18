# Burnsley Technologies — independent backend

Release candidate for the existing public Next.js website and separately built CMS. Follows the supplied `API_ORIGINAL.md` with the agreed administrator-only amendments in `AUTH_CONTRACT.md` and `API_AMENDMENTS.md`. No OTP, public registration, editor accounts, mailbox access or corporate email passwords. Account email addresses identify administrators; CMS passwords are independent and hashed. Optional transactional email is not involved in authentication.

## Contents
- Django 5.2 JSON API, UUID records, PostgreSQL production / SQLite local development, database sessions and rate counters.
- Administrator creation/removal, sign-in/out, password change and emergency reset.
- News & Insights, Case Studies, media library with reference expansion and usage protection, enquiry intake/handling, public and private settings, dashboard statistics.
- Public published-only content reads; original public website fixed pages remain developer-managed.
- Optional database-backed transactional email queue with retries, audit records, cleanup commands, deployment templates, and draft import of original website content.

## Quick start with Docker (recommended)

Install Docker and Compose. From this repository:

1. Copy `.env.example` to `.env` and generate unique secrets (`python -c "import secrets; print(secrets.token_urlsafe(64))"`). Fill in `DJANGO_SECRET_KEY` and `POSTGRES_PASSWORD`; never use the example values outside a disposable local environment. Keep the secrets stable.
2. Use the default local origins initially. Start the database and apply migrations:

```sh
docker compose up -d db
docker compose build
docker compose run --rm api python manage.py migrate
docker compose run --rm api python manage.py create_admin --email owner@example.com --name 'Owner'
docker compose run --rm api python manage.py import_website_content
docker compose run --rm api python manage.py test
docker compose up -d api media worker
```

Use the real administrator's email identifier, and choose a **new CMS password**, not their mailbox password. `create_admin` prompts interactively; no password in the command line. `import_website_content` is optional and idempotent for existing slugs. It creates drafts only. Use `docker compose logs api` to investigate failures. Verify `http://localhost:8000/healthz` and the CMS origin at `http://localhost:5173`. Media at `http://localhost:8081` is separate. Use the same `localhost` hostname for local browser testing; don't mix `localhost` with `127.0.0.1`.

## Local Python development (Windows PowerShell)

Install Python 3.13 and Cairo runtime (CairoSVG requires native Cairo; Docker avoids this platform setup). Do not set POSTGRES_HOST if using SQLite. The example `.env` is loaded by Compose, not by direct Python execution.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:DJANGO_DEBUG = '1'
$env:DJANGO_SECRET_KEY = (.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(64))")
$env:CMS_ORIGIN = 'http://localhost:5173'
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py create_admin --email owner@example.com --name 'Owner'
.\.venv\Scripts\python.exe manage.py import_website_content
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe manage.py runserver 8000
```

For local media preview, use the isolated Docker media service or a separate static server serving only `uploads/` on port 8081, never the project root. Production requires HTTPS and a separate media origin.

## Integration

See `FRONTEND_HANDOFF.md`. CMS: `VITE_API_URL=http://localhost:8000`; credentialed requests with `X-Requested-With: burnsley-cms`, configured Origin. No bearer token for CMS sessions. Use AuthSession directly on sign-in. On a temporary password, route to the password-change screen before any management calls. Never persist temporary passwords in browser storage.

Public website: configure `BURNSLEY_ENQUIRY_WEBHOOK_URL` and `BURNSLEY_ENQUIRY_WEBHOOK_TOKEN` server-side. Generate a token and its SHA-256 digest on a trusted machine:

```sh
python -c "import secrets,hashlib; t=secrets.token_urlsafe(32); print('Website secret:',t); print('Backend digest:',hashlib.sha256(t.encode()).hexdigest())"
```

Put the secret only in the website's server environment, and the digest in backend `ENQUIRY_TOKEN_HASHES`. Two comma-separated digests are supported for rotation. Never commit either environment file. The website already sends an Authorization bearer token to its webhook. Production source-IP forwarding requires proxy coordination; see amendments. No public-browser write endpoint.

## Operations
- `python manage.py reset_admin --email owner@example.com` is emergency CLI recovery. Prompts for a temporary independent CMS password; prior password-based sessions are invalidated on their next request.
- `python manage.py process_mail` sends optional queued notifications using a dedicated transactional Resend API key (not mailbox credentials). `MAIL_ENABLED=0` by default; enquiries remain in CMS. `emailDelivered` reflects provider acceptance, not proof of inbox delivery.
- `python manage.py purge_expired` removes enquiries after 24 calendar months, audit events after 12 months, expired session rows and old rate counters. Schedule daily with cron on the VPS. Do not run multiple cleanup jobs concurrently.
- Daily encrypted database and media backups, with restore testing and 35-day maximum backup retention for deleted enquiry data, are operator tasks. Do not store production secrets in source control.

## Production deployment

Read `DEPLOYMENT.md` and `API_AMENDMENTS.md`. Compose is a starting deployment configuration, not a verified production environment. Configure real domains, DNS, HTTPS, a trusted reverse proxy, secrets and appropriate DB access controls. Production enables breached-password checks using k-anonymous hash-prefix lookup; if the service is unavailable, password changes fail safely rather than bypass the check. The backend never sends a full password or mailbox credentials.

## Verification status

Python source syntax and seed asset integrity have been checked statically. Django and its dependencies could not be installed in the generation environment, so migrations, Django tests, Docker build, real PostgreSQL operation, email provider requests, and browser integration have not been executed. Run all checks before deployment. This is a source-code release candidate, not a security-certified or production-tested system. The original frontend and reference backend have not been modified. No actual CMS project was supplied, so the API integration requires frontend developer review and testing against its types and mocks.
