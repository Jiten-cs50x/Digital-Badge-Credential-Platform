# Frontend Developer Handover — Digital Credentials Platform

**Audience:** React + Vite frontend team  
**Backend:** Django REST Framework  
**API version:** v1  
**Status:** Backend implementation is available on `integration/capacity-waitlist-postgres`. Production deployment is not yet live.

> This document is the integration guide. The generated OpenAPI schema at [`backend/schema.yml`](../schema.yml) is the authoritative, machine-readable contract for exact request/response fields, required properties, enums, and status codes. Re-generate and validate it whenever backend API behaviour changes.

## 1. System architecture and environments

Planned architecture:

- **Frontend:** React + Vite, hosted on Vercel.
- **API:** Django REST Framework, hosted on Render.
- **Database:** Neon PostgreSQL.
- **File storage:** Cloudflare R2. Public assets and private payment receipts use separate storage buckets.
- **Authentication:** email/password or Google ID-token exchange; the API issues its own JWTs.

The production API origin is not assigned yet. Do not hard-code a guessed URL. Configure it through a Vite environment variable, for example:

```env
VITE_API_BASE_URL=https://<render-service-hostname>
```

The API prefix is:

```text
/api/v1/
```

Example after deployment: `{VITE_API_BASE_URL}/api/v1/events/`.

Never put database URLs, R2 keys, Django secret keys, Resend keys, or the outbound job token in Vite variables. Anything prefixed with `VITE_` is shipped to the browser and is public.

## 2. API documentation

Once deployed, these endpoints are available:

| Purpose | Path |
|---|---|
| OpenAPI JSON/YAML schema | `GET /api/v1/schema/` |
| Swagger UI | `GET /api/v1/docs/` |
| ReDoc | `GET /api/v1/redoc/` |
| Django admin | `/admin/` |

In local development, use the backend's local host and port. The committed schema is also available at `backend/schema.yml` in the repository.

**Use the schema rather than guessing fields.** In particular, use the schema for event creation, badge templates, certificate templates, team actions, payment configuration, and bulk operations.

## 3. Authentication

### 3.1 Password login

`POST /api/v1/auth/login/`

Request:

```json
{
  "email": "student@example.edu",
  "password": "your-password"
}
```

A successful login returns an access token and refresh token. The email/password login serializer requires both fields. Accounts that have not completed the required email verification cannot complete normal password login.

### 3.2 Google login

`POST /api/v1/auth/google/`

Request:

```json
{
  "credential": "<Google ID token>"
}
```

The frontend obtains the Google ID token using Google's browser sign-in integration and sends that token to this endpoint. Do not send a Google access token in place of the ID token. The backend verifies the credential and returns this platform's JWT pair and user information.

### 3.3 Authenticated requests

Send the access token in the HTTP header:

```http
Authorization: Bearer <access-token>
```

Do not put tokens in query strings or URLs. Keep tokens out of logs, analytics events, error reports, and browser console output.

### 3.4 Refresh and logout

- `POST /api/v1/auth/token/refresh/` — submit the refresh token; the backend uses rotating refresh tokens and blacklists the previous token after refresh. Persist the newly returned refresh token as well as the new access token.
- `POST /api/v1/auth/logout/` — submit the refresh token in the request body to blacklist it. Clear the local session after the API confirms logout.
- `GET /api/v1/auth/me/` — retrieve the currently authenticated user's profile and role.

Configured token lifetimes: access token 15 minutes; refresh token 7 days. Treat a 401 as an authentication/session event. Avoid infinite refresh loops: if refresh fails, clear the session and send the user to sign in.

### 3.5 Registration and verification

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/auth/register/` | Create a student account |
| POST | `/api/v1/auth/verify-email/` | Verify using the emailed token |
| POST | `/api/v1/auth/resend-verification/` | Request another verification email |
| POST | `/api/v1/auth/password-reset/` | Start password reset |
| POST | `/api/v1/auth/password-reset/confirm/` | Complete password reset |

Registration accepts `email`, `password`, `first_name`, and `last_name` (email is required; consult schema for other required/optional details). Verification and password-reset request/confirmation bodies are defined in the OpenAPI schema.

**Deployment limitation to communicate to testers:** production email delivery is intentionally disabled initially. The API still records notification requests, but the worker leaves them pending; it does not send verification or reset emails until a verified sender/provider is configured and delivery is enabled. Do not present email verification or password-reset email as operational in the initial deployment. Arrange verified test accounts for the first frontend integration/demo, and coordinate activation before testing email-dependent journeys.

## 4. Roles and access model

The backend user role values are:

- `STUDENT`
- `ADMIN`
- `SUPER_ADMIN`
- `ACCOUNTS`

Use `GET /api/v1/auth/me/` to obtain the authenticated user's role and render the appropriate navigation. Role-based UI is for usability only: the backend remains the authority and enforces permissions on every protected operation. A hidden button is not a security control.

High-level product responsibilities:

| Role | Typical frontend areas |
|---|---|
| Student | Browse published events, manage own registrations and teams, submit payment evidence, view own credentials |
| Admin | Manage events and event operations, review registrations/teams, mark attendance, manage badges/awards and credentials |
| Accounts | Review payment submissions and access receipt evidence |
| Super Admin | Platform-level administration and privileged role management |

Exact permissions are endpoint-specific. Do not assume every Admin action is available to Accounts, or that Admin and Super Admin are interchangeable. A 403 response must be handled as an authorization result, not retried.

Role administration endpoints:

- `GET /api/v1/auth/users/` — administrator-facing user search/list.
- `POST /api/v1/auth/users/{user_id}/role/` — assign a role where permitted.
- `GET /api/v1/auth/role-changes/` — role-change audit history.

## 5. Endpoint catalogue

All paths below are relative to the API origin. Unless explicitly described as public, assume a valid Bearer access token is required. The OpenAPI schema defines detailed request and response structures.

### Authentication and account management

- `POST /auth/register/`
- `POST /auth/verify-email/`
- `POST /auth/resend-verification/`
- `POST /auth/login/`
- `POST /auth/google/`
- `POST /auth/token/refresh/`
- `POST /auth/logout/`
- `GET /auth/me/`
- `POST /auth/password-reset/`
- `POST /auth/password-reset/confirm/`
- `GET /auth/users/`
- `POST /auth/users/{user_id}/role/`
- `GET /auth/role-changes/`

### Events

- `GET /events/` — list events.
- `POST /events/` — create an event (privileged).
- `GET /events/{slug}/` — event detail.
- `PATCH /events/{slug}/` — update an event (privileged).
- `POST /events/{slug}/register/` — register the authenticated student for an event.
- `POST /events/{slug}/waitlist/` — administrator-managed waitlist addition.

Event publication and registration windows affect whether registration is accepted. Capacity is enforced by the backend. Students cannot self-add themselves to the waitlist; the frontend must not expose the waitlist action as a student self-service feature.

### Individual registrations

- `GET /registrations/` — list registrations visible to the caller; admins can access administrative scope, students see their own records.
- `GET /registrations/{id}/` — retrieve a registration.
- `GET /registrations/me/` — current student's registrations.
- `POST /registrations/{id}/review/` — admin approval/rejection.
- `POST /registrations/{id}/admit/` — admin admission action for eligible waitlisted registrations.
- `POST /registrations/{id}/attendance/` — admin attendance marking.
- `POST /registrations/{id}/cancel/` — cancellation action subject to backend rules.
- `POST /registrations/{id}/substitute/` — admin participant substitution with a reason.

Registration review body uses `status` (`APPROVED` or `REJECTED`) and optional `review_notes`. Attendance body uses `status` and optional `notes`. Substitution uses `student_id` and a non-empty `reason`. The schema and validation errors remain authoritative.

### Team registration

- `GET /teams/`
- `POST /teams/` — create a team.
- `GET /teams/{id}/`
- `POST /teams/{id}/invite/` — invite a student by email.
- `POST /teams/{id}/respond/` — invited student accepts/declines.
- `POST /teams/{id}/submit/` — submit team for administrative review.
- `POST /teams/{id}/review/` — admin approves/rejects.
- `POST /teams/{id}/add_member/` — admin-managed addition of a participant.
- `POST /teams/{id}/substitute_member/` — admin-managed team member substitution.

Team creation uses `event` (event UUID) and `name`. Invitation uses `email`. The team response includes membership state and accepted/reserved member counts. An invitation reserves capacity according to backend rules; do not calculate or enforce event capacity only in the browser.

### Payments

- `GET /payments/mine/` — current student's payment obligations/submissions.
- `POST /payments/{payment_id}/submissions/` — upload payment evidence.
- `GET /payments/review-queue/` — Accounts review queue.
- `GET /payments/submissions/{submission_id}/receipt/` — authorized private receipt download.
- `POST /payments/submissions/{submission_id}/review/` — Accounts verifies or rejects evidence.

Payment submission is multipart form data. Fields:

- `utr`
- `amount_paid`
- `transaction_date`
- `payer_name`
- `receipt` (PDF, PNG, or JPEG; maximum 5 MB)

The backend validates the UTR, amount/date, file extension and file signature. Rejection requires a review reason. A private receipt is not a public media URL: retrieve it through the authenticated receipt endpoint and handle the response as a file/blob. Never expose a private bucket URL or bypass the authorization endpoint.

**Never request or store a UPI PIN, OTP, banking password, or card security code.** Payment evidence is the transaction reference and receipt; Accounts staff perform verification.

### Badges, awards and credentials

- `GET /badge-templates/`, `POST /badge-templates/`
- `GET /badge-templates/{id}/`, `PATCH /badge-templates/{id}/`
- `GET /events/{event_slug}/badges/`, `POST /events/{event_slug}/badges/`
- `GET /events/{event_slug}/badges/{id}/`, `PATCH /events/{event_slug}/badges/{id}/`
- `GET /events/{event_slug}/badges/{event_badge_id}/awards/`
- `POST /events/{event_slug}/badges/{event_badge_id}/awards/`
- `POST /events/{event_slug}/badges/{event_badge_id}/awards/generate-attendance/`
- `POST /badge-awards/{award_id}/review/`
- `POST /badge-awards/bulk-review/`
- `POST /badge-awards/{award_id}/issue-credential/`
- `POST /badge-awards/bulk-issue-credentials/`
- `POST /events/{event_slug}/badges/{event_badge_id}/credentials/issue-manual/`
- `POST /events/{event_slug}/teams/{team_id}/badges/{event_badge_id}/issue-credentials/`

Badge-award review uses `status` and optional `review_notes`. Credential issuance is restricted to eligible/approved awards and privileged users. Bulk operations are server-side operations; show the response counts and per-record outcomes rather than assuming every item succeeded.

### Certificates and credential verification

- `GET /certificate-templates/`, `POST /certificate-templates/`
- `GET /certificate-templates/{id}/`, `PATCH /certificate-templates/{id}/`
- `GET /certificate-templates/{id}/preview/` — PDF preview.
- `GET /credentials/my/` — current student's credentials.
- `GET /credentials/{credential_id}/certificate/` — authenticated PDF download.
- `POST /credentials/{credential_id}/replace/` — privileged reissue/replacement.
- `POST /credentials/{credential_id}/revoke/` — privileged revocation; reason required.
- `GET /credentials/verify/{public_id}/` — public verification lookup.

Public verification uses an opaque public credential identifier, not a student's email or sequential database ID. Revoked credentials remain visible so a verifier can see their revoked state. The frontend should clearly distinguish valid and revoked results and must not infer validity from the existence of a PDF alone.

## 6. Request and response conventions

- Use JSON for ordinary API requests.
- Use `multipart/form-data` for receipt and certificate-template file uploads.
- Send dates as ISO date strings and date-times as ISO 8601 values, as specified by the schema.
- UUIDs and event slugs appear in different routes; pass the exact identifier type required by the route.
- Collection endpoints use page-number pagination: default page size 20; `page` and `page_size` query parameters are supported; maximum page size is 100.
- Apply filters only where documented in the schema. Registration listing supports documented status/event/date filters.
- Treat server-returned status values as canonical. Do not invent status strings or rely on frontend-only state transitions.

### Error handling

Use HTTP status codes and the response body:

- `400`: validation/business-rule error. Display field-level messages when supplied.
- `401`: missing, invalid or expired authentication. Attempt one safe refresh if appropriate; otherwise sign out.
- `403`: authenticated but not permitted. Show an access-denied state.
- `404`: resource not found or not visible to this user.
- `409`: conflicting state (for example, a capacity or duplicate-resource conflict) where returned by the endpoint.
- `429`: throttled. Explain that the user should wait; do not automatically retry rapidly.
- `5xx`: server-side failure. Show a generic message and allow a deliberate retry; do not expose stack traces.

Validation response shapes can differ by endpoint. Preserve the response body in the API client layer and map field errors without assuming every error is a single `detail` string.

## 7. Suggested frontend structure

A practical React structure:

```text
src/
  api/
    client.ts
    auth.ts
    events.ts
    registrations.ts
    teams.ts
    payments.ts
    badges.ts
    credentials.ts
  auth/
    AuthProvider.tsx
    ProtectedRoute.tsx
    RoleGate.tsx
  components/
  features/
    auth/
    student/
    events/
    registrations/
    teams/
    accounts/
    admin/
    credentials/
  pages/
  routes/
  types/
```

Recommended implementation sequence:

1. API client and environment configuration.
2. Sign-in/session lifecycle and `GET /auth/me/`.
3. Role-aware routing and navigation.
4. Public event listing and event detail.
5. Student registration and team workflows.
6. Student payment submission and Accounts review.
7. Admin event/registration/attendance management.
8. Badge award and credential administration.
9. Student credential list, PDF download and public verification.

Keep API calls in a shared client/service layer. Centralize the Bearer header and refresh handling. Prevent multiple simultaneous refresh requests from racing and overwriting rotated refresh tokens. Cancel or ignore stale requests when a user signs out or changes account.

## 8. File handling and security

- Upload receipts using `FormData`; do not manually set the multipart boundary header.
- Download PDFs/receipts as blobs and create temporary browser object URLs; revoke object URLs after use.
- Do not assume every file URL is public. Payment receipts are private and must be fetched through the authorized endpoint.
- Do not store privileged secrets in frontend code or local storage configuration.
- Avoid logging access/refresh tokens, receipt contents, or personal payment data.
- Do not trust client-side role checks, event capacity, payment status, attendance, or credential status. Always render the server's latest state.
- Use HTTPS in production. Configure the frontend API origin via environment variables.
- The frontend's Vercel origin must be added to backend CORS and CSRF trusted-origin settings before browser integration works.

## 9. Integration test checklist

Before declaring a feature complete, test with real API responses:

- [ ] Student registration, email verification and sign-in (after production email is activated).
- [ ] Google sign-in exchanges an ID token for platform JWTs.
- [ ] Access-token refresh rotates and stores the replacement refresh token.
- [ ] Logout invalidates the refresh token.
- [ ] `/auth/me/` role drives the correct navigation.
- [ ] Student cannot access admin or Accounts endpoints by manually calling the API.
- [ ] Event list/detail, registration-window and capacity edge cases.
- [ ] Individual registration review, cancellation, attendance and substitution.
- [ ] Team invite, accept/decline, submit, review, member addition and substitution.
- [ ] Payment receipt upload, Accounts review and private receipt download.
- [ ] Badge award review, credential issuance and bulk-operation outcomes.
- [ ] Student PDF download and public valid/revoked credential verification.
- [ ] Pagination, validation errors, 401/403/404/409/429 and server errors.
- [ ] Browser CORS requests from the deployed Vercel origin.

## 10. Backend status and known deployment dependencies

The backend has a passing full test suite (291 tests at the time this guide was prepared). The current development branch is `integration/capacity-waitlist-postgres`. The production Render service and Vercel frontend have not yet been deployed.

Deployment values still need to be filled with real provider-assigned values, including the Render hostname and final Vercel HTTPS origin. The backend deployment checklist is in [`render-deployment.md`](render-deployment.md).

Email delivery is deliberately disabled in the initial Render configuration. Notification records remain queued until an authorized sender is configured. This affects email verification, password-reset messages and other email notifications; do not tell users an email was sent until delivery has been enabled and tested.

## 11. Handover references

- OpenAPI schema: [`../schema.yml`](../schema.yml)
- Backend deployment checklist: [`render-deployment.md`](render-deployment.md)
- Root Render Blueprint: [`../../render.yaml`](../../render.yaml)
- API docs routes: `/api/v1/docs/`, `/api/v1/redoc/`, `/api/v1/schema/`

**Frontend team rule:** when an endpoint's exact payload or response is unclear, inspect the OpenAPI schema and confirm against a backend developer. Do not guess request fields, status values, or permission rules.
