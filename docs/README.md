# Burnsley Technologies — Django Backend

Production-ready Django 5.2 JSON backend for **Burnsley Technologies Limited**, designed for VPS hosting (PostgreSQL + Docker Compose / Gunicorn + Nginx + isolated Media Origin).

## Documentation Bundle

- [BURNSLEY_FRONTEND_HANDOFF.md](./BURNSLEY_FRONTEND_HANDOFF.md) — Complete API contract, auth flow, public & CMS endpoints, optimistic concurrency, and Next.js migration checklist
- [burnsley-openapi.json](./burnsley-openapi.json) — OpenAPI 3.0.3 schema (also served live at `/schema/` and `/docs/`)

## Quick Start (Docker)

```bash
cp .env.example .env
docker compose up -d db
docker compose build
docker compose run --rm api python manage.py migrate
docker compose run --rm api python manage.py create_admin --email owner@burnsleytechnologies.com --name "Owner"
docker compose run --rm api python manage.py import_website_content
docker compose run --rm api python manage.py test
docker compose up -d api media worker
```

- **Health Check:** `http://localhost:8000/healthz`
- **OpenAPI Schema:** `http://localhost:8000/schema/`
- **Swagger UI:** `http://localhost:8000/docs/`
- **Isolated Media Origin:** `http://localhost:8081`

## Production VPS Deployment

Last updated: 18 December 2026.

### Live Service Endpoints

| Service | Live URL |
|---|---|
| API Base | `https://104.237.5.144:8443` |
| Swagger UI | `https://104.237.5.144:8443/docs/` |
| OpenAPI Schema | `https://104.237.5.144:8443/schema/` |
| Health Check | `https://104.237.5.144:8443/healthz` |
| Isolated Media | `https://104.237.5.144:8444` |

*(Temporary IP + port endpoints until DNS/domain names are attached; runs alongside Okoroma on the same VPS without port conflicts.)*

### Server Architecture

- **Application directory:** `/var/www/burnsley-backend`
- **Python environment:** `/var/www/burnsley-backend/.venv`
- **Application server:** Gunicorn (`burnsley-api.service`)
- **Gunicorn upstream:** `127.0.0.1:8002`
- **Database:** PostgreSQL (`burnsley` DB / `burnsley` user; database-backed sessions, rate counters, audit log, and mail queue)
- **Reverse proxy:** Host Nginx (`/etc/nginx/sites-available/burnsley-api`)
- **Media directory:** `/var/www/burnsley-backend/uploads` (served directly by Nginx on `8444`, cookieless)
- **Environment file:** `/var/www/burnsley-backend/.env` (`600` permissions, never committed)

### SSL / HTTPS & Origins

- Uses the VPS's trusted Let's Encrypt IP certificate (`/etc/letsencrypt/live/104.237.5.144/fullchain.pem` & `privkey.pem`).
- `CMS_ORIGINS` allows `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:3000`, `https://104.237.5.144:8445`, `burnsleytechnologies.com`, `burnsley.com`, and `burnsley.co.uk`.
- `SESSION_COOKIE_SECURE=True` and `SESSION_COOKIE_SAMESITE=None` so cross-origin CMS sessions work during development and across domains.

### Production Security

- `SESSION_COOKIE_SECURE=True`, `SESSION_COOKIE_HTTPONLY=True`, `SESSION_COOKIE_SAMESITE=None`, `__Host-burnsley_session`
- Argon2 password hashing + `CHECK_BREACHED_PASSWORDS=1` (k-anonymous HIBP prefix lookup)
- Origin allowlist + `X-Requested-With: burnsley-cms` enforcement on all CMS write requests
- EXIF-stripping + WebP re-encoding for raster uploads, strict XML sanitization + PNG rasterization for SVGs, and `409 media_in_use` delete protection
- Server-to-server Bearer token (`ENQUIRY_TOKEN_HASHES` SHA-256 digests) for `POST /public/enquiries`

### Operations & Scheduled Maintenance

- **Bootstrap / Reset Admin:**
  ```bash
  cd /var/www/burnsley-backend
  set -a && source .env && set +a
  export POSTGRES_HOST=127.0.0.1 MEDIA_ROOT=/var/www/burnsley-backend/uploads
  .venv/bin/python manage.py create_admin --email <email> --name "<name>"
  .venv/bin/python manage.py reset_admin --email <email>
  ```
- **Daily Retention Cleanup (cron):**
  ```bash
  cd /var/www/burnsley-backend && set -a && source .env && set +a && POSTGRES_HOST=127.0.0.1 .venv/bin/python manage.py purge_expired
  ```
  *(Purges enquiries after 24 months, audit events after 12 months, expired sessions, and stale rate counters.)*
