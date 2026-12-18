# Burnsley CMS API

The contract the Burnsley CMS (this repo) and the Burnsley website expect from the backend. Written for the backend developer. The CMS is built against it and runs today on a mock of it (`src/mocks/`); every path here is also in `src/lib/api/endpoints.ts` and every type in `src/lib/api/types.ts`.

Security requirements follow the OWASP Application Security Verification Standard (ASVS 4.0.3, level 2), the OWASP API Security Top 10 (2023) and the OWASP Cheat Sheets named in each section. **MUST** means the CMS or the business relies on it; **SHOULD** means strongly recommended.

Last updated 2026-12-15.

---

## Contents

1. [What the API is for](#1-what-the-api-is-for)
2. [Conventions](#2-conventions)
3. [Roles and authorization](#3-roles-and-authorization)
4. [Authentication](#4-authentication)
5. [Sessions](#5-sessions)
6. [Passwords](#6-passwords)
7. [Password recovery (admin-initiated)](#7-password-recovery-admin-initiated)
8. [Rate limiting](#8-rate-limiting)
9. [Endpoint reference](#9-endpoint-reference)
10. [Enquiries: website intake and email](#10-enquiries-website-intake-and-email)
11. [Media uploads](#11-media-uploads)
12. [Public read API for the website](#12-public-read-api-for-the-website)
13. [Transport, CORS, CSRF and headers](#13-transport-cors-csrf-and-headers)
14. [Input validation and output](#14-input-validation-and-output)
15. [Logging, audit and alerts](#15-logging-audit-and-alerts)
16. [Data retention and privacy](#16-data-retention-and-privacy)
17. [Operations: first admin, break-glass, secrets](#17-operations-first-admin-break-glass-secrets)
18. [Launch checklist](#18-launch-checklist)
19. [Open questions](#19-open-questions)

---

## 1. What the API is for

The website's services, sectors, team and company story are fixed pages changed by a developer. The CMS only edits what changes without one:

| Area            | Who uses it               | Endpoints                                               |
| --------------- | ------------------------- | ------------------------------------------------------- |
| News & Insights | Admins, editors           | `/insights`                                             |
| Case studies    | Admins, editors           | `/case-studies`                                         |
| Media library   | Admins, editors           | `/media`                                                |
| Enquiries       | Admins                    | `/enquiries`; website → `/public/enquiries`             |
| Site settings   | Admins                    | `/settings` (contact details, socials, enquiry inboxes) |
| Users           | Admins                    | `/users`                                                |
| Own account     | Everyone signed in        | `/auth/*`                                               |
| Public content  | The website (server side) | `/public/*`                                             |

Anything not listed is out of scope. Don't build endpoints for services, sectors, team or company pages.

## 2. Conventions

- **Base URL**: the CMS reads it from `VITE_API_URL` (e.g. `https://api.burnsleytechnologies.com`). Paths below are relative to it.
- **Format**: JSON in and out (`Content-Type: application/json; charset=utf-8`), except media upload (`multipart/form-data`). Reject other request content types with `415`.
- **Times**: ISO 8601 UTC strings (`2026-12-15T09:30:00.000Z`).
- **IDs**: opaque strings, unguessable (UUIDv4 or ULID). Never sequential integers (OWASP API1: enumeration).
- **Lists** return `{ "items": [], "total": 0, "page": 1, "pageSize": 20 }`. Query: `page` (≥1), `pageSize` (1–100, default 20; clamp, don't error), `search`, `sort`, `order` (`asc`|`desc`), plus per-resource filters. `sort` MUST be checked against an allowlist per resource, never passed into a query.
- **Writes** return the full saved object. `DELETE` returns `204`.
- **Partial updates** are `PATCH` with only the fields being changed.

### Error envelope

Every non-2xx response:

```json
{
  "message": "Human-readable summary, safe to show",
  "code": "optional_machine_code",
  "fieldErrors": { "title": ["Enter a headline."] },
  "requestId": "01J…"
}
```

| Status | When                                                                                                            | CMS behaviour                                  |
| ------ | --------------------------------------------------------------------------------------------------------------- | ---------------------------------------------- |
| 400    | Malformed JSON or query                                                                                         | Generic error                                  |
| 401    | No session, expired session                                                                                     | Sends the user to sign-in, keeping their place |
| 403    | Signed in but the role doesn't allow it                                                                         | "You don't have permission to do that."        |
| 404    | Not found **or** not visible to this user                                                                       | "That item no longer exists."                  |
| 409    | Conflict (last admin, self-removal, media still in use, stale `If-Match`)                                       | Shows `message`                                |
| 410    | Invite/reset token invalid, used or expired (always the same body)                                              | "This link can't be used"                      |
| 413    | Body or file too large                                                                                          | Shows `message`                                |
| 415    | Wrong content type                                                                                              | Generic error                                  |
| 422    | Validation. `fieldErrors` keys are dotted paths (`cta.href`, `sections.0.heading`, `contact.offices.1.address`) | Highlights and focuses each field              |
| 429    | Rate limited. MUST send `Retry-After` (seconds)                                                                 | "Try again in N seconds"                       |
| 5xx    | Server error. Never include stack traces, SQL or internal hostnames                                             | "Something went wrong on our side"             |

`requestId` (also sent as the `X-Request-Id` header) lets support match a user's report to the logs.

## 3. Roles and authorization

Two roles. Every user has exactly one.

| Capability                                                  | Editor | Admin |
| ----------------------------------------------------------- | :----: | :---: |
| Sign in, change own password                                |   ✓    |   ✓   |
| Insights, case studies: list, create, edit, publish, delete |   ✓    |   ✓   |
| Media: list, upload, edit alt text, delete                  |   ✓    |   ✓   |
| Enquiries: read, mark handled, delete                       |        |   ✓   |
| Site settings: read and change (incl. enquiry inboxes)      |        |   ✓   |
| Users: list, invite, send reset link, remove                |        |   ✓   |

Why settings are admin-only: whoever controls `enquiries.recipients` controls where every lead goes, and whoever controls the public email/phone can redirect customers. A compromised editor account must not be able to do either.

**Rules (ASVS V4, OWASP API1/API3/API5):**

- **MUST** enforce on the server, on every request. The CMS hides what a role can't use, but that is convenience, not security.
- **MUST** deny by default: a route with no explicit role rule returns `403`.
- **MUST** derive the user and role from the session only, never from the request body, query or a header the client controls.
- **MUST** allowlist writable fields per endpoint (mass assignment, OWASP API3). Examples: a content `PATCH` can't set `id`, `createdAt`, `updatedAt`, `publishedAt` or `status` (status changes only via `/publish` and `/unpublish`); no endpoint lets a user set their own `role`; `/enquiries/:id` accepts only `status`.
- **MUST NOT** return fields the role can't see. `GET /settings` is admin-only as a whole; `/public/settings` never includes `enquiries`.
- Content is shared by the team; there is no per-author ownership. If that changes, add object-level checks (OWASP API1).

## 4. Authentication

Sign-in is password plus a one-time code sent to the user's email (ASVS V2). Screens: `/sign-in` → `/verify-otp`.

### `POST /auth/sign-in`

Request `{ "email": "…", "password": "…" }` → `200`:

```json
{ "challengeId": "…", "email": "george@…", "expiresAt": "…", "resendAt": "…" }
```

- Also creates a **pending** session (cookie, see §5) with `otpVerified: false`, so a reload of `/verify-otp` can resume. A pending session can call only `/auth/otp/*`, `/auth/session` and `/auth/sign-out`; everything else returns `401`.
- **MUST NOT** reveal whether the email exists (ASVS 2.2.1 / Authentication Cheat Sheet). Wrong email and wrong password both return `401 { "message": "Email or password is incorrect." }`, in the same time: verify against a dummy hash when the user doesn't exist.
- Removed and invited (not yet active) users get the same `401`.
- Normalise email: trim, lowercase.

### `POST /auth/otp/request`

Request `{ "challengeId": "…" }` → `200` new `OtpChallenge`. Resends the code. Respect `resendAt` (30 s), else `429`. Invalidates the previous code.

### `POST /auth/otp/verify`

Request `{ "challengeId": "…", "code": "123456" }` → `200 { "session": AuthSession }`. Optionally also `token` (see §5).

One-time code rules:

- 6 digits from a CSPRNG. Store only a hash. Compare in constant time.
- Valid 10 minutes. Single use.
- **Max 5 wrong attempts per challenge**, then the challenge is dead and the user must sign in again (`422 { fieldErrors: { code: [...] } }` until then).
- On success: **rotate the session ID** (new cookie), mark `otpVerified: true`, update `lastSignInAt`.
- Email the code as plain text: "Your Burnsley CMS code is 123456. It expires in 10 minutes. If you didn't try to sign in, change your password and tell your administrator." Don't put the code in the subject line (it shows on lock screens).

> **Known weakness, accepted for launch:** the code goes to the same mailbox as the account. Someone with both the password and the mailbox gets in. The SHOULD-later upgrade is an authenticator app (TOTP, RFC 6238) as the second factor; the challenge/verify endpoints don't change shape.

### `GET /auth/session`

`200 AuthSession` or `401`. The CMS calls this on every load.

```json
{
  "user": { "id": "…", "name": "George Okoroma", "email": "…", "role": "admin" },
  "otpVerified": true,
  "expiresAt": "…",
  "idleTimeoutSeconds": 1800,
  "challengeId": null
}
```

`challengeId` is set only while `otpVerified` is false. `expiresAt` is the **absolute** expiry (sign-in + 12 h), not the idle deadline. `idleTimeoutSeconds` is the idle limit; the CMS uses it to warn before it signs out. This call counts as activity and slides the idle timer (the CMS calls it every 5 minutes while someone is working).

### `POST /auth/sign-out`

`204`. Destroys the session server-side and expires the cookie (`Set-Cookie: __Host-burnsley_session=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Strict`). Also send `Clear-Site-Data: "cache", "cookies"` so the browser drops anything cached for the API origin. Works for pending sessions too, and returns `204` even if the session had already expired (the CMS calls it on idle sign-out without knowing).

## 5. Sessions

OWASP Session Management Cheat Sheet, ASVS V3.

- **MUST** keep the session in a server-side store, referenced by a cookie:
  `Set-Cookie: __Host-burnsley_session=<≥128-bit random>; Path=/; Secure; HttpOnly; SameSite=Strict`
  The `__Host-` prefix forbids `Domain` and requires `Secure` and `Path=/`.
- The CMS and API should share a registrable site (`cms.burnsleytechnologies.com` and `api.burnsleytechnologies.com`) so `SameSite=Strict` cookies are sent. If they can't, use `SameSite=None; Secure` and rely on §13's CSRF controls.
- The CMS sends `credentials: "include"`. It will also send `Authorization: Bearer <token>` if `/auth/otp/verify` returns a `token`; that token lives only in memory and is lost on reload, so the **cookie is the real credential**. Recommendation: don't return a token at all.
- **Idle timeout 30 minutes**, **absolute timeout 12 hours**, both enforced **on the server** (ASVS 3.3.1, 3.3.2). Store `createdAt` and `lastSeenAt` with the session; every authenticated request updates `lastSeenAt`. A request after either deadline gets `401 { "code": "session_expired" }`, the session is deleted from the store, and the response expires the cookie as in sign-out.
- Return `expiresAt` (absolute) and `idleTimeoutSeconds` in `AuthSession`. Don't extend `expiresAt` on activity.
- What the CMS does on its side (`src/components/dashboard/idle-guard.tsx`), for reference:
  - Counts only deliberate input (click, key, scroll, touch) as activity, and refreshes the server's timer every 5 minutes while that continues, so typing a long article without saving doesn't time out.
  - Two minutes before the idle deadline it shows "Are you still there?" with a countdown. Before the 12-hour limit it warns that the session is ending.
  - At the deadline it calls `POST /auth/sign-out`, clears every cached response from memory, signs out every other open tab (BroadcastChannel), and goes to sign-in with a notice. Unsaved edits are lost; the warning says so.
  - A `401` from any other request lands on sign-in the same way.
  - Pages restored with the Back button after sign-out are reloaded, so the guards run again.
- **MUST** serve the CMS `index.html` with `Cache-Control: no-store` too (§13), so a shared computer can't show a cached dashboard.
- **MUST** rotate the session ID at sign-in, after OTP verification and after a password change.
- **MUST** revoke sessions server-side on: sign-out (that session), password change (all others), password reset (all), user removal (all).
- Never put session IDs or tokens in URLs or logs.

## 6. Passwords

OWASP Password Storage and Authentication Cheat Sheets; ASVS 2.1, 2.4; NIST SP 800-63B.

- **Length 12–128 characters.** Any Unicode, spaces allowed, no truncation. **No** composition rules (no "one capital, one symbol"), **no** forced periodic changes.
- **MUST** reject passwords found in breach corpora: check the Have I Been Pwned range API (k-anonymity: send the first 5 hex chars of the SHA-1 only) or a local copy. `422 { "fieldErrors": { "newPassword": ["This password has appeared in a data breach. Choose another."] } }`.
- **MUST** reject passwords equal to, or built from, the user's email (the CMS checks this too: `src/lib/auth/password.ts`).
- **MUST** hash with **Argon2id** (m = 19 MiB, t = 2, p = 1 minimum) with a per-user salt. bcrypt is not acceptable here because it truncates at 72 bytes.
- Paste and password managers must work; the CMS uses `autocomplete="current-password"` / `"new-password"`.

### `POST /auth/password/change` (signed in, any role)

Settings → Security. Request `{ "currentPassword": "…", "newPassword": "…" }` → `204`.

- **MUST** verify `currentPassword` (re-authentication, ASVS 2.5.x / 3.7.1). Wrong → `422 { fieldErrors: { currentPassword: ["That password is incorrect."] } }`. Counts toward the sign-in rate limit for the account.
- New password must pass every rule above and differ from the current one.
- On success: rotate this session's ID, **revoke every other session**, and email the user: "Your Burnsley CMS password was changed at 14:05 UTC. If this wasn't you, contact your administrator." (no link in that email).

## 7. Password recovery (admin-initiated)

**There is no public "forgot password" endpoint, on purpose.** The sign-in code is emailed, so a self-service reset would let anyone who gets into a user's mailbox reset the password and receive the code: one factor instead of two. With a team this small, an admin can always help, so recovery starts with an admin (decision 2026-12-15). The sign-in screen says "Forgot your password? Ask your administrator to send you a reset link."

Flow:

1. Admin opens Settings → Users and clicks **Send reset link** (or **Resend invite** for someone who hasn't accepted yet).
2. API emails the user a link: `https://<CMS_ORIGIN>/set-password#token=<token>`.
3. The CMS reads the token from the URL **fragment** (never sent to any server, never in `Referer` or access logs), clears it from the address bar, then checks it and shows the form.
4. User sets a password, then signs in normally (password + one-time code). **A reset never signs anyone in by itself.**

Token rules (OWASP Forgot Password Cheat Sheet):

- 32 bytes from a CSPRNG, base64url (43 chars; the CMS accepts 16–256 chars of `[A-Za-z0-9_-]`).
- Store only `SHA-256(token)`, with user, purpose (`reset`|`invite`), expiry, used flag.
- Reset tokens expire in **30 minutes**; invite tokens in **72 hours**. Single use.
- Issuing a new token **invalidates older ones** for that user.
- The link **MUST** be built from a configured `CMS_ORIGIN`, **never** from the request's `Host` / `X-Forwarded-Host` (host-header poisoning sends tokens to an attacker's domain).
- Requesting a reset doesn't change or lock the current password; it keeps working until the new one is set.
- After a successful reset: revoke all the user's sessions, mark an invited user `active`, email them "Your password was set."

### `POST /users/:id/password-reset` (admin)

`202`, no body. Sends a reset link to an active user, or a fresh invite to an invited user. `404` for unknown ids.

### `POST /auth/password/token` (public)

Request `{ "token": "…" }` → `200 { "purpose": "reset" | "invite", "email": "…", "expiresAt": "…" }`.
Any invalid, expired or used token → `410 { "message": "This link is invalid or has expired.", "code": "invalid_token" }`, identical in every case. The token is in the body (`POST`), never the URL, so it stays out of logs.

### `POST /auth/password/set` (public)

Request `{ "token": "…", "newPassword": "…" }` → `204`. Same `410` rules; `422` on `newPassword` for password rules. Marks the token used atomically (two parallel requests must not both succeed).

### Break-glass

If the only admin is locked out, the backend developer runs a server command that **issues a reset link** to that admin's address (never sets a password directly), logged to the audit log. See §17.

## 8. Rate limiting

OWASP API4 (resource consumption), ASVS 2.2.1, 11.1.4. Prefer throttling to hard lockout, so an attacker can't lock the owner out on purpose.

| Endpoint                            | Key                                                | Limit                                                                       |
| ----------------------------------- | -------------------------------------------------- | --------------------------------------------------------------------------- |
| `POST /auth/sign-in`                | IP                                                 | 10 / 5 min                                                                  |
| `POST /auth/sign-in`                | normalised email                                   | 5 failures / 15 min → 15 min cool-off; email the user on the first cool-off |
| `POST /auth/otp/verify`             | challenge                                          | 5 attempts total (then dead)                                                |
| `POST /auth/otp/verify`             | IP                                                 | 20 / 15 min                                                                 |
| `POST /auth/otp/request`            | challenge / account                                | 1 / 30 s; 5 / hour                                                          |
| `POST /auth/password/change`        | user                                               | 5 / 15 min                                                                  |
| `POST /auth/password/token`, `/set` | IP                                                 | 10 / 15 min                                                                 |
| `POST /users/:id/password-reset`    | target user                                        | 3 / hour                                                                    |
| `POST /users` (invite)              | admin                                              | 20 / day                                                                    |
| `POST /public/enquiries`            | website key + client IP (forwarded by the website) | 5 / 10 min per IP; 200 / day total                                          |
| Media upload                        | user                                               | 60 / hour                                                                   |
| Everything else (authenticated)     | user                                               | 300 / min                                                                   |

- Respond `429` with `Retry-After` and the standard envelope. The CMS shows the wait.
- Count failures, not successes, for the per-email sign-in rule, and don't reveal (by message or timing) whether the email was real.
- Use a shared store (Redis or the database) so limits hold across instances and restarts.
- Behind a proxy, trust `X-Forwarded-For` **only** from the known proxy, or the limits can be bypassed by spoofing the header.

## 9. Endpoint reference

Auth endpoints are in §4–§7. "Role" = minimum role; `—` = public.

### News & Insights: `/insights` (editor)

| Method | Path                      | Notes                                                                                                                                 |
| ------ | ------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| GET    | `/insights`               | Filters: `status` (`draft`\|`published`), `category`, `search`. Sort: `publishedAt` (default, desc), `title`, `category`, `updatedAt` |
| POST   | `/insights`               | Create. Always starts as `draft` regardless of input                                                                                  |
| GET    | `/insights/:id`           |                                                                                                                                       |
| PATCH  | `/insights/:id`           | Content fields only                                                                                                                   |
| DELETE | `/insights/:id`           | `204`                                                                                                                                 |
| POST   | `/insights/:id/publish`   | Sets `status: "published"`, sets `publishedAt` the first time only                                                                    |
| POST   | `/insights/:id/unpublish` | Back to draft; keeps `publishedAt`                                                                                                    |

`Insight` (see `types.ts`): `slug`, `title`, `category` (one of `INSIGHT_CATEGORIES`), `summary`, `introduction`, `featuredImage: ImageRef|null`, `imageMode: "photo"|"logo"`, `author`, `body: InsightBlock[]`, `relatedArticles: slug[]`, `seo {title, description, ogImage}`, `cta {label, href}|null`, plus `id, status, createdAt, updatedAt, publishedAt`.

`InsightBlock` is `paragraph {text}`, `heading {id, text}`, `list {items[]}` or `quote {text, attribution?}`. **Plain text only; never accept or store HTML.**

Validation (`422` keys must match):

| Always                                                                                                       | Also to publish, or to save a published article |
| ------------------------------------------------------------------------------------------------------------ | ----------------------------------------------- |
| `title` required, ≤ 160                                                                                      | `introduction` required                         |
| `slug` matches `^[a-z0-9]+(?:-[a-z0-9]+)*$`, ≤ 100, unique (`422` on `slug`: "This slug is already in use.") | `featuredImage` required                        |
| `category` in the list                                                                                       | `body` has ≥ 1 block                            |
| `summary` required, ≤ 300                                                                                    |                                                 |
| `body.N.text` required for quotes; each text ≤ 10,000                                                        |                                                 |
| `cta`: both `label` and `href` or neither; `href` per §14                                                    |                                                 |
| `seo.title` ≤ 60, `seo.description` ≤ 160 (CMS warns; API may enforce)                                       |                                                 |

### Case studies: `/case-studies` (editor)

Same seven routes as Insights. Filters: `status`, `kind` (`project-story`\|`documentary-profile`), `industry`, `search`. Sort: `title`, `clientName`, `updatedAt`.

`CaseStudy`: `slug`, `title`, `clientName`, `clientLogo`, `kind`, `summary`, `industry`, `technologyCategory`, `images {hero, feature, response?}`, `details [{label, value}]`, `sections [{id, heading, paragraphs[]}]`, `relatedServices: slug[]`, `relatedSectors: slug[]`, `seo`.

`relatedServices` must be among `vehicle-telematics`, `technology-procurement`, `technology-consulting`; `relatedSectors` among `energy-oil-gas`, `engineering-construction`, `infrastructure`, `enterprise-operations` (the website's fixed pages; `src/lib/site-catalog.ts`). Reject anything else with `422`.

Validation: `title`, `slug` (as above), `clientName`, `summary`, `industry` required; every `details.N.label/value` and `sections.N.heading` filled, `sections.N.body` non-empty. To publish (or save while published): `images.hero`; `images.response` for `project-story`; ≥ 1 section.

### Media: `/media` (editor)

| Method | Path         | Notes                                                                         |
| ------ | ------------ | ----------------------------------------------------------------------------- |
| GET    | `/media`     | Filters: `kind` (`image`\|`logo`\|`document`), `search` (filename, alt)       |
| POST   | `/media`     | `multipart/form-data`: `file`, `alt` (required), `kind`, `logoShape`. See §11 |
| GET    | `/media/:id` |                                                                               |
| PATCH  | `/media/:id` | `{ alt, kind?, logoShape? }` only                                             |
| DELETE | `/media/:id` | SHOULD return `409` with the list of usages if the file is still referenced   |

`MediaAsset`: `id, url, filename, mimeType, size, width, height, alt, kind, logoShape, createdAt, updatedAt`.

### Enquiries: `/enquiries` (admin)

| Method | Path             | Notes                                                                                                                                                             |
| ------ | ---------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| GET    | `/enquiries`     | Filters: `status` (`new`\|`handled`), `kind` (`contact`\|`proposal`), `search` (name, email, company, subject, project title). Sort: `submittedAt` desc (default) |
| GET    | `/enquiries/:id` |                                                                                                                                                                   |
| PATCH  | `/enquiries/:id` | `{ "status": "new" \| "handled" }` only. Sets/clears `handledAt` and `handledBy` (the session user's name)                                                        |
| DELETE | `/enquiries/:id` | Permanent (erasure requests). Audit-logged                                                                                                                        |

There is no `POST /enquiries`: enquiries are created only by the website (§10). `Enquiry`: `id, kind, status, fullName, email, company, phone, subject, message, service, projectTitle, timeline, contactMethod, submittedAt, emailDelivered, handledAt, handledBy`. Blank optional fields are `""`.

### Site settings: `/settings` (admin)

`GET /settings` → `SiteSettings`; `PATCH /settings` with the whole `SiteSettingsInput` → saved document.

```json
{
  "id": "settings",
  "contact": {
    "primaryEmail": "business@burnsleytechnologies.com",
    "additionalEmails": ["…"],
    "phones": ["+441224 964879"],
    "offices": [
      {
        "id": "office-aberdeen",
        "label": "Aberdeen, Scotland",
        "company": "Burnsley Technologies Limited",
        "addressLines": ["Westhill Business Park", "Aberdeen, Scotland"],
        "mapAddress": "…"
      }
    ]
  },
  "socials": [
    { "label": "Burnsley Technologies on LinkedIn", "href": "https://www.linkedin.com/company/…" }
  ],
  "enquiries": { "recipients": ["george@burnsleytechnologies.com"] },
  "updatedAt": "…"
}
```

Validation keys: `contact.primaryEmail` (valid email), `contact.additionalEmails.N`, `contact.phones.N` (`^\+?[0-9][0-9 ()-]{5,}$`), `contact.offices.N.label|company|address`, `socials.N.label`, `socials.N.href` (`https://` only), `enquiries.recipients` (≥ 1), `enquiries.recipients.N` (valid email, ≤ 5 recipients).

**When `enquiries.recipients` changes, MUST email every admin** ("Website enquiries now go to: …, changed by George at 14:05 UTC") and send the notice to the **old** recipients too. This is the main defence if an admin account is hijacked to divert leads.

Concurrency: SHOULD support `If-Match: "<updatedAt>"` and return `409` when stale (two admins saving at once). Not yet sent by the CMS; see §19.

### Users: `/users` (admin)

| Method | Path                        | Notes                                                                                                                                           |
| ------ | --------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| GET    | `/users`                    | `ListResponse<CmsUser>`: `id, name, email, role, status ("active"\|"invited"), lastSignInAt, createdAt`. No password data, ever                 |
| POST   | `/users`                    | Invite `{ name, email, role }` → `201 CmsUser` (status `invited`) and emails an invite link (§7). `422 email` if the address already has access |
| POST   | `/users/:id/password-reset` | §7                                                                                                                                              |
| DELETE | `/users/:id`                | Removes access and revokes all sessions immediately. `409 self_removal` for yourself; `409 last_admin` if it would leave no active admin        |

There is no role-change endpoint; to change a role, remove and re-invite. Keep it that way unless there's a clear need.

## 10. Enquiries: website intake and email

The website already validates enquiries and rate-limits them (`WEBSITE_PATH/app/api/enquiries/route.ts`), then calls a webhook (`lib/enquiry-delivery.ts`) with a bearer token. That webhook becomes this endpoint:

```
POST /public/enquiries
Authorization: Bearer <BURNSLEY_ENQUIRY_WEBHOOK_TOKEN>
Content-Type: application/json
X-Forwarded-For: <visitor IP, set by the website server>

{ "submittedAt": "…", "kind": "contact", "fullName": "…", "email": "…", "company": "…",
  "phone": "…", "subject": "…", "message": "…", "service": "…", "projectTitle": "…",
  "timeline": "…", "contactMethod": "…", "privacy": true }
```

→ `202 { "id": "…" }`. Website settings: `BURNSLEY_ENQUIRY_WEBHOOK_URL=https://api…/public/enquiries`, `BURNSLEY_ENQUIRY_WEBHOOK_TOKEN=<secret>`.

- **Server to server only.** Not callable from browsers: no CORS headers on this route. The token is a ≥ 32-byte random secret, compared in constant time, stored hashed, rotatable without downtime (accept two during rotation).
- **MUST re-validate everything** with the same rules as the website (`lib/enquiries.ts`): lengths (`fullName` 2–100, `email` ≤ 254, `company` ≤ 120, `phone` ≤ 40, `subject` 2–120, `message` 20–5,000 for contact and 40–5,000 for proposal, `service` one of the three services, `projectTitle` 3–160), `privacy === true`. Never trust the caller, even a trusted one. Body limit 16 KB.
- Ignore `submittedAt` from the caller; use server time.
- Store it with `status: "new"`, then **send the email from a queue**, not inline. If sending fails after retries (exponential backoff, ~24 h), set `emailDelivered: false`. The CMS flags those enquiries ("the CMS is the only copy").

Notification email (OWASP Injection Prevention):

- Send **plain text** (or HTML with every field escaped). The message is untrusted input from the internet.
- **Strip CR and LF** from every value used in a header (subject, `Reply-To`, names), so a visitor can't inject headers or extra recipients.
- `From`: a fixed address on your domain (with SPF, DKIM and DMARC set up). `Reply-To`: the visitor's validated email. `To`: `settings.enquiries.recipients`.
- Subject: `New website enquiry: <title, truncated to 80 chars>`. Body: the fields, then a link to the CMS (`<CMS_ORIGIN>/dashboard/enquiries?open=<id>`), never a link that acts without signing in.

## 11. Media uploads

OWASP File Upload Cheat Sheet, ASVS V12.

- Max **10 MB** (`413`). Allowed: JPEG, PNG, WebP, AVIF, SVG, PDF (the CMS checks the same list).
- **MUST** check the file's real type from its magic bytes, not the extension or the browser's `Content-Type`.
- **MUST** generate the storage name (random id + safe extension). Keep the original filename only as display text, sanitised (no path separators, control characters or leading dots).
- **Raster images**: re-encode server-side (e.g. with `sharp`). This strips EXIF, including GPS location from phone photos, and neutralises polyglot files. Record `width` and `height`.
- **SVG** can contain JavaScript. **MUST** either sanitise it server-side (an SVG sanitiser that removes scripts, event handlers, `foreignObject` and external references) or rasterise it. **MUST** also serve it per the next rule.
- **MUST** serve uploads from a separate, cookieless origin (e.g. `media.burnsleytechnologies.com` or object storage/CDN), never from the API or CMS origin, with `X-Content-Type-Options: nosniff`, an exact `Content-Type`, and for SVG `Content-Security-Policy: sandbox; default-src 'none'; style-src 'unsafe-inline'`. PDFs: `Content-Disposition: inline; filename="<safe>"`.
- Store outside any web root that executes code. SHOULD scan with an antivirus engine (ClamAV) before the file becomes available.
- `alt` is required (accessibility) and ≤ 300 characters.

## 12. Public read API for the website

The website needs read-only, published-only data. It should call these from its server (Next.js), with caching, not from the browser.

| Method | Path                         | Returns                                                |
| ------ | ---------------------------- | ------------------------------------------------------ |
| GET    | `/public/insights`           | Published only, newest first, paginated                |
| GET    | `/public/insights/:slug`     | One published article, or `404` (drafts are `404` too) |
| GET    | `/public/case-studies`       | Published only                                         |
| GET    | `/public/case-studies/:slug` | One published case study, or `404`                     |
| GET    | `/public/settings`           | `contact` and `socials` only. **Never `enquiries`**    |

- Responses contain only public fields: no `createdAt`/`updatedAt` of drafts, no user names beyond the article `author`.
- `Cache-Control: public, max-age=60, stale-while-revalidate=600`. The website SHOULD revalidate on publish (a webhook from the API to the website's revalidation route, signed with a shared secret).
- Rate-limit by IP (e.g. 120/min) to absorb scraping; no CORS needed if only the website server calls it.

## 13. Transport, CORS, CSRF and headers

ASVS V9, V13, V14; OWASP CSRF Prevention and HTTP Headers Cheat Sheets.

**TLS**: HTTPS only, TLS 1.2+, HSTS `Strict-Transport-Security: max-age=63072000; includeSubDomains`. Redirect HTTP to HTTPS (or refuse it for the API).

**CORS** on the API:

- `Access-Control-Allow-Origin`: the exact CMS origin from config. Never `*`, never echo the request's `Origin`.
- `Access-Control-Allow-Credentials: true`, `Access-Control-Allow-Methods: GET, POST, PATCH, DELETE`, `Access-Control-Allow-Headers: Content-Type, Accept, X-Requested-With, If-Match, Authorization`, `Access-Control-Max-Age: 600`.

**CSRF** (the session is a cookie, so this matters):

1. `SameSite=Strict` session cookie (§5).
2. Every CMS request carries `X-Requested-With: burnsley-cms` (`src/lib/api/client.ts`). A custom header makes the browser send a CORS preflight cross-site, which fails for other origins. **MUST** reject `POST`/`PATCH`/`DELETE` without it (`403`). This covers `multipart/form-data` uploads, which would otherwise skip the preflight.
3. **MUST** check `Origin` (or `Referer` if absent) on state-changing requests against the CMS origin.
4. Never change state on `GET`.

**API response headers**: `Content-Type: application/json; charset=utf-8`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store` on every authenticated response, `Referrer-Policy: no-referrer`. Don't send `Server`/`X-Powered-By` version banners.

**CMS hosting headers** (whoever hosts the built CMS, e.g. Vercel `vercel.json`):

```
Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline';
  img-src 'self' data: https://media.burnsleytechnologies.com; font-src 'self';
  connect-src 'self' https://api.burnsleytechnologies.com; frame-ancestors 'none';
  base-uri 'none'; form-action 'self'; object-src 'none'
Strict-Transport-Security: max-age=63072000; includeSubDomains
X-Content-Type-Options: nosniff
Referrer-Policy: no-referrer
Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()
Cross-Origin-Opener-Policy: same-origin
```

The CMS must not be indexed: `X-Robots-Tag: noindex, nofollow`. Serve `index.html` with `Cache-Control: no-store` (hashed `/assets/*` files can be cached long-term).

## 14. Input validation and output

ASVS V5; OWASP Input Validation Cheat Sheet; OWASP API8 (misconfiguration).

- Validate type, length and format for **every** field on the server, with an allowlist approach. The CMS validates too, but a request can come from anywhere.
- JSON body limit **1 MB** (`413`), except uploads (§11) and public enquiries (16 KB).
- Reject unknown fields, or ignore them, but never write them (mass assignment, §3).
- **Links (`cta.href`, `socials.N.href`)**: accept only `https://` URLs or site-relative paths starting with a single `/`. Reject `javascript:`, `data:`, `vbscript:`, `//host` and anything with control characters. The website renders these as `href`s.
- **Text**: store as plain text. Normalise to Unicode NFC, strip NUL and other control characters except `\n` and `\t`. The website and CMS render as text (React escapes); no field is HTML.
- **Database**: parameterised queries / an ORM only. `search` is a literal: escape `%` and `_` for `LIKE`.
- Emails: trim, lowercase, ≤ 254 chars, one `@`, no whitespace.
- Return the same dotted `fieldErrors` keys as listed in §9 so the CMS can highlight the field.

## 15. Logging, audit and alerts

OWASP Logging Cheat Sheet, ASVS V7, OWASP Top 10 A09.

Write an **append-only audit log** (who, what, when, from where: user id, action, target id, IP, user agent, request id, outcome) for:

- sign-in success and failure, OTP failure, challenge exhausted, cool-off triggered
- password change, reset link sent, password set from a token, invite sent/accepted
- user removed; sessions revoked
- settings changed (record **which** fields, and old → new `enquiries.recipients`)
- enquiry viewed, marked handled, deleted
- content published, unpublished, deleted; media deleted

**Never log** passwords, OTP codes, reset/invite tokens, session ids, `Authorization` headers or full enquiry messages. Mask emails in non-audit logs (`g***@burnsleytechnologies.com`).

Keep audit logs 12 months, out of reach of the app's normal database user (append-only table or external log service).

**Alert** (email to admins, plus the developer):

- `enquiries.recipients` changed (§9)
- a new admin was invited, or an admin was removed
- more than 20 failed sign-ins across all accounts in 10 minutes
- any sign-in cool-off (email the affected user too)
- enquiry emails failing (any `emailDelivered: false`)

## 16. Data retention and privacy

Enquiries are personal data (names, emails, phones) under UK GDPR and Nigeria's NDPA 2023.

- **Delete enquiries automatically 24 months after `submittedAt`** (scheduled job; change the period only with the owner's agreement). Handled ones may go sooner.
- Admins can delete any enquiry at once (erasure requests). Deletion is permanent; backups roll off within 35 days.
- Only admins can read enquiries (§3). The data is encrypted at rest (database/disk) and in backups.
- Removed users: delete the account record's credentials immediately; keep their name on content and audit entries.
- The website's privacy notice should say enquiries are kept for up to 24 months and emailed to Burnsley staff.

## 17. Operations: first admin, break-glass, secrets

- **First admin**: a CLI command creates the owner as an `invited` admin and prints nothing secret; it sends the invite email (§7). No default accounts or passwords, ever.
- **Break-glass** (only admin locked out): `cli users:send-reset --email <owner>`. Issues a normal reset link (§7) to the account's own email. Requires shell access to production, is audit-logged and emails all admins.
- **Secrets** (`DATABASE_URL`, session secret if any, `BURNSLEY_ENQUIRY_WEBHOOK_TOKEN`, mail provider key, `CMS_ORIGIN`): environment variables from the host's secret store, never in the repo or client bundle. The CMS bundle contains no secrets; `VITE_*` variables are public by design.
- **Dependencies**: lockfile committed, automated vulnerability alerts on, patch critical CVEs within 7 days (OWASP A06).
- **Backups**: daily, encrypted, restore tested before launch.

## 18. Launch checklist

- [ ] Every endpoint in §9 enforces the role in §3 (test each as editor, admin and signed out)
- [ ] No public forgot-password route exists; `/auth/password/token` and `/set` return identical `410`s
- [ ] Session cookie is `__Host-`, `Secure`, `HttpOnly`, `SameSite=Strict`; IDs rotate at sign-in, OTP and password change
- [ ] Idle 30 min / absolute 12 h timeouts enforced on the server; `expiresAt` is absolute; `idleTimeoutSeconds` returned
- [ ] Expired sessions return `401 session_expired` and expire the cookie; sign-out sends `Clear-Site-Data: "cache", "cookies"`
- [ ] Password change revokes other sessions
- [ ] Argon2id hashes; breach check; 12–128 length; no composition rules
- [ ] Sign-in gives the same error and timing for unknown email and wrong password
- [ ] Rate limits in §8 active, with `Retry-After`, in a shared store
- [ ] CORS allows only the CMS origin; state-changing requests need `X-Requested-With` and a matching `Origin`
- [ ] Reset/invite links built from `CMS_ORIGIN`, not `Host`
- [ ] Uploads: magic-byte check, re-encoded rasters, sanitised SVG, served from a separate cookieless origin with `nosniff`
- [ ] Enquiry emails plain text, CR/LF stripped from headers, SPF/DKIM/DMARC pass
- [ ] Changing `enquiries.recipients` emails all admins and the old recipients
- [ ] `/public/settings` has no `enquiries` field; `/public/*` returns published items only
- [ ] Audit log in place; no secrets, tokens or codes in any log
- [ ] Enquiry auto-deletion job scheduled (24 months)
- [ ] CMS hosted with the headers in §13 and `noindex`
- [ ] Mock layer removed from the CMS (`MOCKS_REMOVAL.md`)

## 19. Open questions

To settle with the backend developer:

1. **Images are copied, not referenced.** Content stores `ImageRef {id, url, alt}`; changing alt text in Media doesn't reach pages already using the file. Better: store the media id and expand it on read.
2. **No media usage endpoint.** The Media details dialog works out usage by loading the article and case-study lists (2 requests). `GET /media/:id/usage` plus `409` on deleting an in-use file would be cheaper and authoritative.
3. **Concurrent settings edits.** One `PATCH` replaces the document; two admins saving at once overwrite each other. Agree on `If-Match` (§9) and the CMS will send it.
4. **Overview counts** use list `total`s; the publishing chart counts only the newest 100 articles. A small `/stats` endpoint would make both exact.
5. **Second factor.** Email codes are accepted for launch (§4). Decide when to add an authenticator app.
