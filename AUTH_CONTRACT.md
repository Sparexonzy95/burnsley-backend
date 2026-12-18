# Burnsley CMS — authentication contract amendment (proposed implementation)

Overrides authentication and user-management portions of API.md (2026-12-15). All content scope remains unchanged. Only administrator accounts; keep `/users` paths to minimize CMS integration changes. No OTP, email invitations, email-based recovery, public signup, or corporate mailbox password. Email addresses are identifiers, not mailbox credentials.

## Endpoints (no /v1 prefix)

| Method | Path | Request | Response |
|---|---|---|---|
| POST | /auth/sign-in | email, password | 200 AuthSession |
| GET | /auth/session | — | 200 AuthSession |
| POST | /auth/sign-out | — | 204 |
| POST | /auth/password/change | currentPassword, newPassword | 204 |
| GET | /users | page, pageSize, search | 200 paginated administrators |
| POST | /users | name, email, role (optional, admin only) | 201 {user, temporaryPassword} |
| POST | /users/:id/password-reset | — | 200 {temporaryPassword} |
| DELETE | /users/:id | — | 204 |
| GET | /healthz | — | 200 {status: "ok"} |

AuthSession: `{user: {id, name, email, role: "admin"}, expiresAt, idleTimeoutSeconds: 1800, mustChangePassword}`. No challengeId or otpVerified. expiresAt is absolute (12 hours). A temporary password must be changed before management endpoints can be used; session and sign-out remain available. CMS must route to password-change screen if mustChangePassword is true or API returns 403 password_change_required. Confirm password field is client-side. Creation/reset responses show generated password once; never cache, log or persist it in browser storage. Share securely out of band. Account response fields: id, name, email, role, status (active), lastSignInAt, createdAt. Administrators cannot delete themselves or the last administrator.

Send credentials: include and X-Requested-With: burnsley-cms; write requests must come from configured CMS origin. Cookie is Secure, HttpOnly, SameSite=Strict and __Host- prefixed in production. Local HTTP uses a separate development cookie. Errors use message, requestId, optional code and fieldErrors. No bearer token needed. Remove OTP and invitation screens and rename User Management to Administrator Management; these changes require CMS source. Keep email notifications for website enquiries optional and separate from authentication; no mailbox credentials required.
