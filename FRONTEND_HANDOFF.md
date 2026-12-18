# Burnsley Technologies — Frontend API Handoff

## Base URLs & Tooling

**API Base (Local)**
```text
http://localhost:8000
```

**Media Origin (Local)**
```text
http://localhost:8081
```

**API Base (Production / Live VPS)**
```text
https://104.237.5.144:8443
```

**Media Origin (Production / Live VPS)**
```text
https://104.237.5.144:8444
```
*(No `/v1` prefix. Temporary IP + port endpoints until domain DNS is attached.)*

**Swagger UI & OpenAPI Schema**
```text
https://104.237.5.144:8443/docs/
https://104.237.5.144:8443/schema/
```

**Health Check**
```text
GET https://104.237.5.144:8443/healthz   →   200 { "status": "ok" }
```

**Frontend Environment Variables**
```env
# CMS (Vite)
VITE_API_URL=https://104.237.5.144:8443

# Public Website (Next.js server-side)
BURNSLEY_API_URL=https://104.237.5.144:8443
BURNSLEY_ENQUIRY_WEBHOOK_URL=https://104.237.5.144:8443/public/enquiries
BURNSLEY_ENQUIRY_WEBHOOK_TOKEN=<website-secret>
```

---

## API Data Conventions

- JSON uses `camelCase`.
- IDs are UUIDs.
- Timestamps are UTC ISO-8601 strings with milliseconds (e.g. `2026-12-18T08:00:00.000Z`).
- List endpoints support `?page=1&pageSize=20` (default `20`, max `100`), `sort`, and `order=asc|desc`, and return:

```json
{
  "items": [],
  "total": 0,
  "page": 1,
  "pageSize": 20
}
```

- **Image references (`ImageRef`)** are stored internally as `{ "mediaId": "<uuid>" }` and expanded on reads to:

```json
{
  "id": "ecceb7d5-c487-4cf6-b8c4-2b702a63b447",
  "url": "https://media.burnsleytechnologies.com/ecceb7d5-c487-4cf6-b8c4-2b702a63b447.webp",
  "alt": "Speckeye Technology logo",
  "logoShape": "wide",
  "width": 1200,
  "height": 400
}
```
On writes, send `{ "id": "<uuid>" }` (or a full `ImageRef`; the backend ignores caller-controlled `url`, `alt`, `logoShape`, `width`, and `height`).

---

## Authentication (CMS)

Authentication uses **Django server-side sessions** (`burnsley_dev_session` locally; `__Host-burnsley_session` in production with `Secure`, `HttpOnly`, `SameSite=None`).
- Do **not** use JWT or bearer tokens for CMS sessions.
- Do **not** store passwords or session tokens in `localStorage` or `sessionStorage`.
- Always pass `credentials: "include"` on authenticated requests.
- On all `POST`, `PATCH`, and `DELETE` requests from the CMS, send:
  - `X-Requested-With: burnsley-cms`
  - `Origin` matching an allowed `CMS_ORIGINS` entry (`http://localhost:5173`, `http://localhost:3000`, `https://104.237.5.144:8445`, `https://*.burnsleytechnologies.com`, `https://*.burnsley.com`, `https://*.burnsley.co.uk`)
- All accounts are **administrators** (`role: "admin"`). There is **no** OTP challenge, public signup, role selector, or email-based invitation/password-reset flow.

### Auth Endpoints

```text
POST /auth/sign-in
GET  /auth/session
POST /auth/sign-out
POST /auth/password/change
```

### 1. Sign-In Flow

```text
POST /auth/sign-in
```

Body:
```json
{
  "email": "owner@burnsleytechnologies.com",
  "password": "your-cms-password"
}
```

**Success (`200 OK`) — returns `AuthSession` directly (no challenge or `{ session }` wrapper):**
```json
{
  "user": {
    "id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
    "name": "Owner",
    "email": "owner@burnsleytechnologies.com",
    "role": "admin"
  },
  "expiresAt": "2026-12-18T20:00:00.000Z",
  "idleTimeoutSeconds": 1800,
  "mustChangePassword": false
}
```

**Temporary Password (`mustChangePassword: true`):**
- If `mustChangePassword` is `true` (on sign-in or `GET /auth/session`) or any endpoint returns `403` with `code: "password_change_required"`, force the password-change screen before any management calls.
- `POST /auth/password/change` accepts `{ "currentPassword": "...", "newPassword": "..." }` and returns `204 No Content`. Confirm-password validation is frontend-only. Reload `GET /auth/session` afterwards.

**Rate Limiting (`429 Too Many Requests` + `Retry-After` header):**
- 10 sign-in attempts per 5 minutes per IP, and 5 failed attempts per 15 minutes per email.

### 2. Session Expiry & Idle Guard

- **Idle timeout:** 30 minutes (`1800` seconds)
- **Absolute lifetime:** 12 hours (`43200` seconds)
- Expired sessions return **`401 Unauthorized`**:
```json
{
  "message": "Session expired.",
  "requestId": "...",
  "code": "session_expired"
}
```

### 3. Sign-Out

```text
POST /auth/sign-out
```
Idempotent; returns `204 No Content` with `Clear-Site-Data: "cache", "cookies"`. Clear any cached private CMS state on sign-out.

---

## Public Website Endpoints (No User Auth Required)

All public `GET` endpoints return published-only content with `Cache-Control: public, max-age=60, stale-while-revalidate=600`.

### Contact & Enquiries (Server-to-Server Webhook)

```text
POST /public/enquiries
```
- **Server-to-server only** (browser `Origin` headers are rejected with `403`).
- Requires `Authorization: Bearer <BURNSLEY_ENQUIRY_WEBHOOK_TOKEN>`.
- Rate-limited to **5 requests per 10 minutes per IP** and **200 per day globally** (`429`).

Body (`application/json`):
```json
{
  "kind": "contact",
  "fullName": "Jane Doe",
  "email": "jane@example.com",
  "company": "Aberdeen Energy Ltd",
  "phone": "+441224000000",
  "subject": "Fleet telematics enquiry",
  "message": "Interested in discussing vehicle telematics deployment.",
  "service": "Vehicle Telematics",
  "projectTitle": "",
  "timeline": "Q1 2027",
  "contactMethod": "Email",
  "privacy": true,
  "website": ""
}
```
- `kind` is `"contact"` or `"proposal"`.
- For `"proposal"`, `service` must be one of `"Vehicle Telematics"`, `"Technology Procurement"`, or `"Technology Consulting"`, `projectTitle` is required (3–160 chars), and `message` is 40–5000 chars.
- `website` is a honeypot (any non-empty value fails with `422`).
- **Success (`202 Accepted`):** `{ "id": "<uuid>" }`.
- Note: `burnsley-main` (`lib/enquiry-delivery.ts`) does not currently forward visitor IP; coordinate proxy/header rules before enabling `TRUST_WEBSITE_IP`.

### News & Insights (`/insights`, `/insights/[slug]`)

```text
GET /public/insights?page=1&pageSize=20&category=&featured=true|false&search=&sort=publishedAt&order=desc
GET /public/insights/{slug}
```
- Supports `featured` boolean, `heroFallback` (`{ label, description? }`) when `featuredImage` is null, `relatedContent`, and `sources`.

### Case Studies (`/case-studies`, `/case-studies/[slug]`)

```text
GET /public/case-studies?page=1&pageSize=20&kind=&industry=&search=&sort=publishedAt&order=desc
GET /public/case-studies/{slug}
```
- Supports both flattened `sections` (`{ id, heading, paragraphs, items? }`) and the full frontend `CaseStudy` fields (`overviewTitle`, `contentType`, `supportingHeadline`, `quotes`, `consultation`, `relatedContent`, `relatedService`, `relatedSolution`, `context`, `challenge`, `response`, `architecture`, `technology`, `intendedValue`, `verifiedOutcomes`).

### Site Settings (Contact & Socials)

```text
GET /public/settings
```
Returns `{ "contact": { ... }, "socials": [ { "label": "...", "href": "https://...", "icon": "icon-[...]" } ] }`.

---

## CMS Endpoints (Authenticated Admin)

All CMS routes require an active session (`credentials: "include"`) and `X-Requested-With: burnsley-cms` on mutations.

### Insights
```text
GET    /insights
POST   /insights
GET    /insights/{id}
PATCH  /insights/{id}
DELETE /insights/{id}
POST   /insights/{id}/publish
POST   /insights/{id}/unpublish
```
- Publishing requires either `featuredImage` or `heroFallback` (`{ label, description? }`).

### Case Studies
```text
GET    /case-studies
POST   /case-studies
GET    /case-studies/{id}
PATCH  /case-studies/{id}
DELETE /case-studies/{id}
POST   /case-studies/{id}/publish
POST   /case-studies/{id}/unpublish
```

### Media Library
```text
GET    /media?page=1&pageSize=20&kind=image|logo|document&search=
POST   /media                     (multipart/form-data: file, alt, kind, logoShape?)
GET    /media/{id}
PATCH  /media/{id}
DELETE /media/{id}
GET    /media/{id}/usage
```
- Max upload size: **10 MB**. Raster images (JPEG/PNG/WebP/AVIF) are EXIF-stripped and re-encoded to **WebP**; safe SVGs are rasterized to PNG; PDFs are validated as `kind: "document"`.
- Deleting media still referenced by any draft or published entry returns **`409 Conflict`** with `code: "media_in_use"` and a `usages` array.

### Enquiries Review
```text
GET    /enquiries?status=new|handled&kind=contact|proposal&search=
GET    /enquiries/{id}
PATCH  /enquiries/{id}            ({ "status": "new" | "handled" })
DELETE /enquiries/{id}
```
- `emailDelivered: false` means email notifications are disabled, pending retry, or failed; describe this in the UI as “not sent/confirmed” rather than a definitive failure.

### Site Settings
```text
GET    /settings
PATCH  /settings
```
- `socials[].href` must be HTTPS; optional `socials[].icon` is preserved.

### Administrators (Compatibility `/users` Path)
```text
GET    /users?page=1&pageSize=20&search=
POST   /users                     ({ "name", "email" }) → 201 { "user", "temporaryPassword" }
POST   /users/{id}/password-reset → 200 { "temporaryPassword" }
DELETE /users/{id}                → 204
```
- Rename "Users" to **Administrators** in the CMS UI and remove role selectors.
- Display `temporaryPassword` **once** with a clear note that it is a separate CMS password; never log or persist it in browser storage or query caches.
- Administrators cannot delete themselves or the last active administrator (`409`).

### Dashboard Stats
```text
GET /stats
```
Returns:
```json
{
  "insights": { "total": 10, "draft": 10, "published": 0 },
  "case-studies": { "total": 3, "draft": 3, "published": 0 },
  "media": 17,
  "enquiries": { "total": 0, "new": 0 },
  "publishingByMonth": [{ "month": "2026-12", "count": 0 }]
}
```

---

## Optimistic Concurrency (`409 Conflict`)

When `PATCH`ing `/settings`, `/insights/{id}`, or `/case-studies/{id}`, send:
```http
If-Match: "<updatedAt>"
```
If another administrator saved changes first, the backend returns **`409 Conflict`** (`code: "stale_settings"` or `"stale_content"`). Reload the record and prompt the user before retrying.

---

## HTTP Status Codes & Error Envelope

```text
200 = Success
201 = Created
202 = Accepted (enquiry webhook)
204 = No Content (delete / sign-out / password change)
400 = Malformed JSON or invalid query/pagination
401 = Unauthenticated / invalid credentials / session_expired
403 = Origin/CSRF failure (csrf_failed) or password_change_required
404 = Not found
409 = Conflict (stale_settings, stale_content, media_in_use, self_reset, last_admin)
413 = Payload or uploaded file too large
415 = Unsupported Content-Type
422 = Validation error (fieldErrors)
429 = Rate limited (Retry-After header)
503 = Password breach check temporarily unavailable
```

Structured error format:
```json
{
  "message": "Check the highlighted fields.",
  "requestId": "6f9b2c1a-...",
  "code": "validation_error",
  "fieldErrors": {
    "slug": ["This slug is already in use."]
  }
}
```

---

## Website Migration & Acceptance Checklist

1. **Public website (`burnsley-main`):**
   - `lib/content.ts` contains 10 published insights and 3 case studies; `import_website_content` imports them as **drafts** (with 17 prepared `.webp` images).
   - `call-bob-nigeria-vehicle-telematics` uses `heroFallback` (`{ label: "Call Bob Nigeria" }`) and `speckeye-technology-visits-burnsley-port-harcourt` is marked `featured: true`.
   - Before switching `burnsley-main` to `/public/*` endpoints, add `images.remotePatterns` in `next.config.ts` for `MEDIA_ORIGIN`, keep fixed pages static, and verify all 10 insights and 3 case studies are reviewed and published.
2. **CMS hosting:** Serve with a strict CSP, `noindex`, `no-store` for `index.html`, and same-site origin as the API.
3. **Acceptance checks:** Run `python manage.py test`, then verify CMS sign-in, forced password change, admin create/reset/delete, draft/edit/publish/unpublish, media upload/usage/delete, settings edit with `If-Match`, public endpoints, enquiry webhook intake/handling, session expiry, and [DEPLOYMENT.md](file:///c:/Users/cashkink/Downloads/burnsley-backend/burnsley-backend/DEPLOYMENT.md) production items.
