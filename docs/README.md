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

### Live Service Endpoints

| Service | URL Pattern |
|---|---|
| API Base | `https://api.burnsleytechnologies.com` |
| Swagger UI | `https://api.burnsleytechnologies.com/docs/` |
| OpenAPI Schema | `https://api.burnsleytechnologies.com/schema/` |
| Health Check | `https://api.burnsleytechnologies.com/healthz` |
| Isolated Media | `https://media.burnsleytechnologies.com` |

### Server Architecture

- **Application stack:** Docker Compose (`api`, `db`, `media`, optional `worker`)
- **Application server:** Gunicorn (internal container port `8000`, never exposed directly)
- **Database:** PostgreSQL (database-backed sessions, rate counters, audit log, and mail queue—no Redis/Celery required)
- **Reverse proxy:** Host Nginx (`deploy/host.nginx.example.conf`) terminating TLS
- **Media service:** Isolated Nginx container (`deploy/media.nginx.conf`) serving `uploads/` cookielessly on a separate HTTPS origin
- **Environment file:** `.env` (never committed; `DJANGO_DEBUG=0`, 50+ char `DJANGO_SECRET_KEY`)

### SSL / HTTPS & Origins

- Public HTTP traffic must redirect to HTTPS (`SECURE_SSL_REDIRECT=1`, HSTS enabled).
- Configure three distinct HTTPS origins:
  - `API_ORIGIN` (e.g. `https://api.burnsleytechnologies.com`)
  - `CMS_ORIGIN` (e.g. `https://cms.burnsleytechnologies.com` — must be **same-site** with `API_ORIGIN` for `SameSite=Strict` cookies)
  - `MEDIA_ORIGIN` (e.g. `https://media.burnsleytechnologies.com` — cookieless static origin)
- Use Let's Encrypt / Certbot with automatic renewal (`certbot renew --dry-run`) and keep ports `80` and `443` open on the host firewall while keeping PostgreSQL, Gunicorn, and media container ports bound to `127.0.0.1` only.

### Production Security

- `SESSION_COOKIE_SECURE=True`, `SESSION_COOKIE_HTTPONLY=True`, `SESSION_COOKIE_SAMESITE=Strict`, `__Host-burnsley_session`
- Argon2 password hashing + `CHECK_BREACHED_PASSWORDS=1` (k-anonymous HIBP prefix lookup)
- Origin + `X-Requested-With: burnsley-cms` enforcement on all CMS write requests
- EXIF-stripping + WebP re-encoding for raster uploads, strict XML sanitization + PNG rasterization for SVGs, and `409 media_in_use` delete protection
- Server-to-server Bearer token (`ENQUIRY_TOKEN_HASHES` SHA-256 digests) for `POST /public/enquiries`

### Operations & Scheduled Maintenance

- **Bootstrap / Reset Admin:**
  ```bash
  docker compose exec api python manage.py create_admin --email <email> --name "<name>"
  docker compose exec api python manage.py reset_admin --email <email>
  ```
- **Daily Retention Cleanup (cron):**
  ```bash
  docker compose exec -T api python manage.py purge_expired
  ```
  *(Purges enquiries after 24 months, audit events after 12 months, expired sessions, and stale rate counters.)*
- **Pre-launch Checks:**
  ```bash
  docker compose run --rm api python manage.py check --deploy
  docker compose run --rm api python manage.py makemigrations --check --dry-run
  ```
