# Events API (v1)

Base path `/api/v1/`. Implemented in `events/views.py`, routes in `events/urls.py`, rules in `events/services.py`.
All bodies are JSON (`Content-Type: application/json`), all responses are JSON except the CSV export.

## Conventions

**Times.** Stored in UTC. Every timestamp in a response is an ISO 8601 UTC string with a `Z` (for example `2026-12-31T13:00:00.000000Z`). Request times may be ISO strings with an offset (`2026-12-31T18:00+05:00`) or without one; **without an offset they are read in `SOCIETY_TIMEZONE`** (env var, IANA name, default `UTC`). `GET /meta/` returns the zone name for display.

**Server clock.** Registration windows, check-in windows and the `state` field use the server clock only. Nothing the browser sends (body, headers, device time) is read. Use `server_now` from list/detail responses to correct your countdown (`offset = server_now - Date.now()`).

**CSRF (browser calls).** Django's CSRF protection covers every POST/PATCH/DELETE, public ones included.
1. On page load call `GET /api/v1/csrf/`. It sets the `csrftoken` cookie and returns `{"csrf_token": "...", "header": "X-CSRFToken"}`.
2. Send `X-CSRFToken: <csrf_token>` on every unsafe request, with `credentials: "same-origin"`.
3. Failure answers `403 {"error": {"code": "csrf_failed", ...}}`; fetch a fresh token and retry once.

**Errors.** The events, registration, check-in and certificate endpoints use this shape. The media, team and content endpoints use the flatter `{"error": "<code>", "message": "..."}` documented in `docs/MEDIA.md`. Unknown `/api/` paths (`404 not_found`) and wrong HTTP methods (`405 method_not_allowed`, with an `Allow` header) also answer in JSON:
```json
{"error": {"code": "duplicate_registration", "message": "student-facing text", "fields": {"student_id": "..."}}}
```
`code` is stable, `message` is safe to show, `fields` appears for validation errors (field name to message). Some errors add extra keys (`opens_at`, `closed_at`). Show `message` as is; branch on `code`.

**Headers.** Send `X-Correlation-ID: <your id>` to have it echoed (generated when absent) on every response, and logged for support. All responses are `Cache-Control: no-store` except event list/detail (`public, max-age=3`) and public testimonials (`max-age=30`).

**Idempotency.** `POST /registrations/` accepts `Idempotency-Key: <8-64 chars of A-Z a-z 0-9 _ ->`. Generate one per form load (`crypto.randomUUID()`) and reuse it on retries and double clicks. A replay returns `200` (first call is `201`) with the same registration and ticket and `"replayed": true`, and creates no second row. The same key with a different student or event is `409 idempotency_conflict`.

**Rate limits** (per client IP, plus per student for ticket checks). Over the limit: `429`, `Retry-After` header, code `rate_limited`. Defaults (attempts / window): register 240 / 10 min (campus Wi-Fi shares an IP), tickets/recover 10 / 15 min, feedback 60 / 10 min, certificates/claim 60 / 10 min, verify 120 / 10 min, redeem 30 / 10 min, plus 30 per hour per (event, student id) on feedback and claim, and 5 per hour per student id on recovery. Override with `settings.EVENTS_RATE_LIMITS = {"verify": (attempts, seconds)}`. The counter lives in Django's cache, which is a shared database table (`CACHES`, created by `migrate`) so serverless instances share it. Set `TRUST_X_FORWARDED_FOR=true` on Vercel, otherwise the client IP is the proxy's. The two per-student limits are keyed on (student, IP).

**Student ID.** Any spelling is accepted (`cs-12345`, ` CS 12345 `, look-alike dashes U+2010 to U+2015 and U+2212); it is normalised to upper case without spaces or dashes, so `CS-123`, `CS 123` and `cs123` are the same student and cannot take two seats. Valid after normalising: `^[A-Z0-9]{3,20}$`.

**Ticket token.** `TKT-XXXX-XXXX-XXXX-XXXX-XXXX` (100 bits). Case, spaces and dashes are ignored when it is typed back. The QR code encodes exactly this string. Only its SHA-256 is stored.

**Roles (Django Groups, created by `migrate`).** `Admin`, `Organiser`, `Check-in volunteer`. A staff user needs `is_staff=True` plus one group. Every staff endpoint checks its permission on the server.

| Permission | Volunteer | Organiser | Admin |
|---|---|---|---|
| view events, view registration list (name, student id, department, semester, status, check-in) | yes | yes | yes |
| check in | yes | yes | yes |
| email, father's name, photo consent in lists (`view_registration_details`) | no | yes | yes |
| accessibility needs (`view_accessibility_needs`) | no | yes | yes |
| CSV export (`export_registrations`) | no | yes | yes |
| create/edit events, cancel registrations, feedback, certificates, testimonials | no | yes | yes |
| review event ideas (`review_ideas`) | no | yes | yes |
| delete event, read audit log | no | no | yes |

Staff errors: `401 not_authenticated`, `403 two_factor_required` (when `STAFF_REQUIRE_OTP` is on, the default outside DEBUG, and the session lacks a verified `django_otp` device), `403 forbidden`.

## Public endpoints

### `GET /csrf/`
Response `200`: `{"csrf_token": string, "header": "X-CSRFToken"}` and the `csrftoken` cookie.

### `GET /meta/`
`{"server_now", "timezone", "departments": [string], "semester_min": 1, "semester_max": 12}`. Use `departments` for the dropdown.

### `GET /events/?when=upcoming|past|all`
Published events only. Upcoming = starts in the future (soonest first); past sorted newest first; default `all`. Any other value is `400 invalid_filter`.
```json
{"server_now": "...Z", "events": [{
  "id": 3, "name": "...", "category": "Talks", "venue": "...", "starts_at": "...Z",
  "registration_opens_at": "...Z", "registration_closes_at": "...Z", "registration_cutoff": "...Z",
  "capacity": 60, "seats_taken": 41, "seats_left": 19, "waitlist_count": 0, "waitlist_capacity": 10,
  "state": "open", "is_past": false, "theme": -1, "about": "...", "video_url": "", "has_video": false, "checked_in_count": 0,
  "registration_enabled": true, "feedback_enabled": true, "certificates_enabled": true,
  "cover": {"url": "https://.../cover.jpg", "focus_x": 50, "focus_y": 50}}]}
```
`state`: `off` (online registration is switched off for this event: it stays listed and its media stays in the gallery; check `registration_enabled` and do not show a register button), `soon` (before opening), `open`, `full` (no open seat: registering joins the waitlist), `sold` (the waitlist is full too: registering is `409 event_full`), `closed` (at or after `registration_cutoff`, which is the earlier of closing time and start).
The three switches (`registration_enabled`, `feedback_enabled`, `certificates_enabled`) are per event and default to true. Feedback off: the feedback form is not offered and the certificate no longer needs feedback. Certificates off: no certificate can be claimed or issued. `cover` is `null` when the event has no ready cover picture; otherwise `focus_x`/`focus_y` (0-100, percent) are the CSS `object-position` the picture should be centred on. `seats_taken` counts confirmed registrations only; `seats_left` is `capacity - seats_taken - waitlist_count` (one seat is held for each waiting student), never below 0. `theme` is -1 (automatic) or 0..7. Never contains student data.

### `GET /events/{id}/`
`{"server_now", "event": {...same shape...}}`. `404 event_not_found` for unknown or unpublished.

### `POST /registrations/`
Header `Idempotency-Key` (recommended). Body:
```json
{"event_id": 3, "full_name": "Ayesha Khan", "father_name": "Imran Khan", "email": "a@college.edu",
 "student_id": "CS-12345", "department": "<one of /meta departments>", "semester": 3,
 "accessibility_needs": "optional, max 200", "photo_consent": false, "consent": true}
```
Rules: names 2-80 letters (also marks, spaces, `.`, `'`, `’`, `-`); text fields must be JSON strings (`true`, numbers and lists are refused); email must start with a letter or digit and look like `name@domain.tld` (a TLD of 2 or more letters; `a@b.c`, `<x>@y.zz` and `=cmd@y.zz` are refused); `photo_consent`, when sent, must be a real boolean; semester 1-12; `consent` must be `true`; `department` must be in the list.

`201` (first call) or `200` (replay):
```json
{"registration": {"status": "confirmed|waitlisted", "join_order": 7, "waitlist_position": 2,
  "full_name": "...", "student_id": "CS-12345", "event": {"id": 3, "name": "...", "starts_at": "...Z", "venue": "..."},
  "ticket_token": "TKT-....", "qr_png": "data:image/png;base64,...", "replayed": false}}
```
`waitlist_position` only when waitlisted. Show the token and QR on the ticket; it is what staff scan or type at check-in. Feedback and certificates no longer take the ticket: they use the Student ID plus the registered email. A confirmation email is queued in the outbox (sent by a later stage).

Errors: `400 validation` (all `fields`), `400 invalid_idempotency_key`, `404 event_not_found`, `409 registration_off` (the event has online registration switched off), `409 registration_not_open` (`opens_at`), `409 registration_closed`, `409 duplicate_registration`, `409 idempotency_conflict`, `429`.

### `POST /tickets/recover/`
Body `{"student_id": "...", "email": "..."}`. Always `202` with the same body whether or not a registration matches:
`{"status": "ok", "message": "If a ticket matches those details, we have emailed a link to it. It can take a minute and may land in your spam or junk folder, so check there too. The link works for one hour."}`
If it matches, an outbox email is queued containing `{PUBLIC_SITE_URL}/ticket/recover/<signed token>/` (valid `TICKET_RECOVERY_TTL_SECONDS`, default 3600). Nothing about the ticket is revealed here.

### `POST /tickets/recover/redeem/`
Body `{"token": "<signed token from the link>"}`. `200 {"registration": {...same as register...}}` (token and QR again). `400 recovery_link_invalid` when malformed, expired or the registration was cancelled. The frontend route `/ticket/recover/<token>/` should call this on load.

### `POST /feedback/`
Body `{"event_id": 3, "student_id": "CS-12345", "email": "the-email-used-to-register@college.edu", "rating": 1-5, "usefulness": 1-5, "comment": "required, 1-600 chars"}`. `ticket_token` / `ticket_id` is no longer read. `comment` is the short answer "one thing to keep or improve". `usefulness` is required on new submissions (old rows without it stay valid).
`201 {"status": "received", "certificate_available": bool}`. The response never echoes the feedback, and feedback is not readable through any public endpoint.
The server matches event + normalised student id + lower-cased email against a registration that is **confirmed and checked in**. Every mismatch (unknown student, wrong email, not checked in, waitlisted, cancelled, unknown event) is the same `404 attendance_not_found` with the same text, so records cannot be enumerated.
Errors in check order: `400 missing_fields` (student id or email empty), `409 feedback_off` (event has feedback switched off), `400 validation` (`rating`, `usefulness`, `comment`: all in `fields`), `404 attendance_not_found`, `409 feedback_exists` (only after a successful match; the text says feedback was already sent), `429`.

### `POST /certificates/claim/`
Body `{"event_id": 3, "student_id": "CS-12345", "email": "ayesha@example.com"}`. A student id alone is guessable, so the **registered email is required too**. The server matches event + normalised student id + lower-cased email against the registration, checks eligibility (certificates on, confirmed, checked in if `requires_checkin`, feedback sent only when `feedback_enabled` and `requires_feedback`, not revoked), issues the certificate on first use and returns the same one afterwards. **Nothing is emailed**: the page draws the certificate and offers PNG and JPG downloads. `200`:
```json
{"certificate": {"public_id": "CERT-XXXX-XXXX-XXXX-XXXX-XXXX-XXXX-XXXX", "status": "valid", "holder_name": "Ayesha Khan",
  "issued_at": "...Z", "event": {"id": 3, "name": "...", "starts_at": "...Z", "venue": "..."}, "event_date": "YYYY-MM-DD", "society_name": "...",
  "verify_url": "https://site/verify/CERT-...", "qr": "data:image/png;base64,...",
  "pdf_url": "https://site/certificates/CERT-....pdf?s=<signature>", "pdf_expires_in_seconds": 600}}
```
Errors in check order: `400 missing_fields` (student id or email empty), `409 certificates_off` (event-level, public information), `404 attendance_not_found` (unknown event, unknown student or wrong email: one neutral answer), `409 waitlisted | ticket_cancelled | not_checked_in | feedback_required` (only after the email matched), `403 certificate_revoked`, `429` (throttle scope `claim`). The signed PDF (`pdf_url`, 10 minutes) still exists for staff and old links but the public page no longer shows it.
The old emailed-link flow (`/certificate-link/<token>/`, `/certificates/claim/redeem/`, `CERTIFICATE_LINK_TTL_SECONDS`) is gone. `certificate_link` outbox rows queued before the change are skipped when the cron reaches them.

### `POST /ideas/`
Private event suggestions. Body `{"title": "<=120, required", "description": "<=1000, required", "event_type": "<=60, optional", "name": "<=80, optional", "email": "optional, same validation as registration", "website": ""}`. `website` is a honeypot: render it as a hidden, unfocusable input with a neutral id and name (not "website", which password managers autofill) and send it empty; when it is filled the request is answered exactly like a success and the idea is saved with status `archived`, so an autofilled field never loses a real idea. `201 {"status": "received", "message": "Thank you. Your idea was sent to the organisers."}`. Errors: `400 validation` (`fields`), `429` (5 per hour per client address; `settings.EVENTS_RATE_LIMITS["idea"]`). Ideas are never returned by any public endpoint.

### `GET /verify/{public_id}/`
Always `200` and always these keys (unknown ids answer the same way):
`{"valid": bool, "status": "valid|revoked|unknown", "holder": "Ayesha K."|null, "event": "..."|null, "issued_on": "YYYY-MM-DD"|null}`
Only `valid` carries holder (first name plus last initial), event and date. `revoked` also covers a cancelled registration. A deleted event makes the certificate `unknown`. The id is matched ignoring case, spaces and dash placement.

### `GET /testimonials/`
`{"testimonials": [{"quote", "attribution", "rating": 1-5|null}]}`: only staff-approved quotes, empty by default (hide the strip when empty). Separate from feedback.

## Staff endpoints (session cookie, CSRF header on writes)

Sign-in is built (`/staff/login/`, `/staff/2fa/verify/`, `/staff/2fa/setup/`; see README section 8). These endpoints need a staff session with a verified second factor when `STAFF_REQUIRE_OTP` is on; the media API and `/django-admin/` use the same gate (`staff/permissions.py`). The CSV export leaves out `father_name` and `email` unless the user also has `view_registration_details`.

| Method and path | Permission | Notes |
|---|---|---|
| `GET /staff/me/` | any staff | `{"username", "roles", "is_superuser", "permissions": {name: bool}}` (now also `review_ideas`); use it to show or hide UI |
| `GET /staff/events/` | view_event | all events incl. unpublished, with flags, check-in minutes |
| `POST /staff/events/` | add_event | body below; `201 {"event"}` |
| `GET /staff/events/{id}/` | view_event | `{"event"}` |
| `PATCH /staff/events/{id}/` | change_event | any subset of the fields; `{"event"}`. Lowering `capacity` or `waitlist_capacity` never removes anyone; raising `capacity` moves nobody up (see promote) |
| `DELETE /staff/events/{id}/` | delete_event | removes registrations, feedback, certificates; audited. Ask for confirmation in the UI |
| `GET /staff/events/{id}/registrations/` | view_registration | query `page`, `page_size` (max 100), `status`, `checked_in=true|false`, `q` (name contains, or student id prefix) |
| `GET /staff/events/{id}/registrations/export.csv` | export_registrations | CSV (UTF-8 with BOM), audited |
| `POST /staff/registrations/{id}/cancel/` | cancel_registration | `{"registration"}`; the freed seat stays free until staff promote someone |
| `POST /staff/registrations/{id}/promote/` | cancel_registration | `{"registration"}`; moves one waitlisted student onto the list and emails their ticket. `409 not_waitlisted`, `409 no_free_seat` |
| `POST /staff/check-in/` | check_in_registration | `{"ticket_token": "..."}` (QR scan) or `{"event_id": 3, "student_id": "CS-1"}` |
| `POST /staff/events/{id}/attendance/` | check_in_registration | manual attendance, see below |
| `GET /staff/ideas/?status=&page=` | review_ideas | `{"results": [idea], "counts": {"new","review","planned","archived"}, page...}`; idea = `{id, title, description, event_type, name, email, status, created_at, updated_at}`. `status` not one of the four: `400 invalid_filter`. Use `counts.new` for the overview badge (or call with `page_size=1`) |
| `PATCH /staff/ideas/{id}/` | review_ideas | `{"status": "new|review|planned|archived"}` -> `{"idea"}`; audited. `404 idea_not_found` |
| `DELETE /staff/ideas/{id}/` | review_ideas | `{"deleted": true}`; audited |
| `GET /staff/feedback/?event=&page=` | view_feedback | includes names and student ids; each row has `rating`, `usefulness` (null on old rows), `comment`; plus `average_rating` and `average_usefulness` |
| `DELETE /staff/feedback/{id}/` | delete_feedback | audited |
| `GET /staff/certificates/?event=&page=` | view_certificate | |
| `POST /staff/certificates/` | issue_certificate | `{"registration_id": 5}`; obeys the event policy (`409 not_eligible` with `reason`; `409 certificates_off` when the event has certificates off) |
| `POST /staff/events/{id}/certificates/bulk-issue/` | issue_certificate | `{"issued": n}` for every eligible registration without one; `409 certificates_off` |
| `POST /staff/certificates/{id}/revoke/` and `/restore/` | revoke_certificate | audited |
| `GET /staff/testimonials/`, `POST /staff/testimonials/` | view / add_testimonial | body `{"quote" (<=300), "attribution", "rating", "approved"}`; new ones are unapproved unless `approved: true` |
| `PATCH` / `DELETE /staff/testimonials/{id}/` | change / delete_testimonial | |
| `GET /staff/audit-log/?action=&page=` | view_auditlog | |

**Event body (create, and PATCH subset).** `name` (<=100), `category` (<=60), `venue` (<=100), `starts_at`, `registration_opens_at`, `registration_closes_at`, `capacity` (1-5000), optional `waitlist_capacity` (0-5000, default 10), `theme` (-1..7, default -1), `about` (<=600), `video_url` (http/https or empty), `published` (default true), `check_in_opens_minutes_before` (default 60), `check_in_closes_minutes_after` (default 240), `requires_checkin` and `requires_feedback` (default true; `requires_feedback` only counts while `feedback_enabled`), `registration_enabled`, `feedback_enabled`, `certificates_enabled` (booleans, default true; a non-boolean is `400 validation`), `cover_id` (id of a **ready image** asset of media category `cover`; `null` clears it; anything else is `400 validation` with `fields.cover_id`), `cover_focus_x`, `cover_focus_y` (whole numbers 0-100, default 50). Replacing or clearing a cover deletes the old asset (and its stored file) unless another event still uses it; deleting an event deletes its cover the same way. The staff event JSON adds `cover_id`. Times must satisfy opens < closes <= starts, else `400 validation`: "Opening must come before closing, and closing before the event date."

**Manual attendance** `POST /staff/events/{id}/attendance/` with `{"student_id": "CS-1", "full_name": "required", "email": "..."}`. `email` is required when the event has feedback or certificates enabled (they are sent there), otherwise optional; it must be a valid address. Needs `check_in_registration`. Works whether or not online registration is enabled and ignores capacity and the check-in window (staff vouch for the person). Finds the active registration for that student id (normalised like everywhere else) or creates one (`source: "manual"`, `semester` null, no father's name or department); a waitlisted row becomes confirmed; the student is marked checked in; an existing registration is never duplicated or overwritten (its email is only filled when it had none). Writes an audit row `attendance.manual`. `201` for a new registration, `200` when it already existed: `{"created": bool, "already_checked_in": bool, "registration": {...staff row...}}`. Errors: `400 validation` (`fields`: `student_id`, `full_name`, `email`), `404 event_not_found`.

**Registration row (staff list).** `id, join_order, status, full_name, student_id, department, semester (null for walk-ins), source ("online" | "manual"), checked_in_at, created_at, feedback_sent, certificate_id`; plus `father_name, email, photo_consent` with `view_registration_details`; plus `accessibility_needs` only with `view_accessibility_needs` (the key is absent otherwise).

**Check-in answer.** `{"already_checked_in": bool, "registration": {"full_name", "student_id", "status", "checked_in_at", "event": {"id", "name"}}}`. A repeat scan is `200` with `already_checked_in: true` and changes nothing. Window: from `check_in_opens_minutes_before` before the start until `check_in_closes_minutes_after` after it. Errors: `404 ticket_not_found | not_registered`, `409 waitlisted | ticket_cancelled | check_in_not_open (opens_at) | check_in_closed (closed_at)`.

**Pagination.** `{"results": [...], "page", "page_size", "total", "pages"}`.

**CSV.** Columns `join_order,status,full_name,father_name,student_id,email,department,semester,checked_in_at,feedback_sent,certificate_id` (+ `accessibility_needs` for users who may see it). Any cell starting with `=`, `+`, `-`, `@`, tab or CR is prefixed with `'`. Fetch with the session cookie (a normal link works); response is `Content-Disposition: attachment`.

## Error code index

`validation` 400 (fields) | `invalid_json` 400 | `body_too_large` 413 | `invalid_idempotency_key` 400 | `missing_fields` 400 | `csrf_failed` 403 | `method_not_allowed` 405 (`Allow` header) | `rate_limited` 429 | `not_authenticated` 401 | `two_factor_required` 403 | `forbidden` 403 | `event_not_found` 404 | `registration_not_found` 404 | `certificate_not_found` 404 | `feedback_not_found` 404 | `testimonial_not_found` 404 | `ticket_not_found` 404 | `not_registered` 404 | `registration_not_open` 409 | `registration_closed` 409 | `duplicate_registration` 409 | `event_full` 409 | `not_waitlisted` 409 | `no_free_seat` 409 | `idempotency_conflict` 409 | `waitlisted` 409 | `not_checked_in` 409 | `feedback_exists` 409 | `feedback_required` 409 | `not_eligible` 409 | `ticket_cancelled` 409 | `check_in_not_open` 409 | `check_in_closed` 409 | `registration_off` 409 | `feedback_off` 409 | `certificates_off` 409 | `attendance_not_found` 404 (feedback; one answer for every mismatch) | `certificate_link_invalid` 400 | `idea_not_found` 404 | `invalid_filter` 400 | `wrong_event` 409 (token scan with an `event_id` for another event) | `recovery_link_invalid` 400 | `certificate_revoked` 403 | `certificate_unavailable` 503.

## Hooks for later stages

- **Email outbox.** `OutboxMessage` rows (`ticket`, `recovery`, `waitlist_promotion`, `reminder`; the old `certificate_link` kind is kept only so queued rows can be skipped; unique `dedupe_key`). The cron sender should wrap `services.claim_outbox_batch()` in `transaction.atomic()` (it uses `select_for_update(skip_locked=True)`) and call `mark_outbox_sent` / `mark_outbox_failed` (exponential backoff, 5 attempts). Payloads never contain the ticket token: build the ticket email with `services.ticket_token_for(registration)` and `services.qr_png(token)`; build a fresh recovery link with `services.build_recovery_link(registration_id)`.
- **Staff login and 2FA.** Log users in with Django sessions plus `django_otp`; `request.user.is_verified()` is what the API checks when `STAFF_REQUIRE_OTP` is true.
- **PDF.** `Certificate.public_id`, `registration.full_name`, `event` fields are everything the certificate needs; check `revoked_at` before serving.
- **Frontend routes** the shell must own: `/ticket/recover/<token>/` (calls redeem) and `/verify/<id>/` (calls `GET /verify/<id>/`).

## Wave 2 additions

Written first so the front end can code against it. Everything below is additive: no existing field was removed or renamed.

### Pages outside `/api/v1/` (plain Django views, `events/site_views.py`)

| Route | Behaviour |
|---|---|
| `GET /verify/<public_id>/` | `302` to `/#verify=<public_id>` (id canonicalised when it parses, else the cleaned input; max 64 chars of `A-Z a-z 0-9 -`). The shell reads the fragment and calls `GET /api/v1/verify/<id>/` (the JSON verify, unchanged). Never 404: unknown ids are answered by the JSON call. This is the URL in the certificate QR code. |
| `GET /ticket/recover/<signed-token>/` | Checks signature and age (`TICKET_RECOVERY_TTL_SECONDS`). Valid: `302` to `/#recover=<signed-token>`. Invalid or expired: `302` to `/#recover=invalid` (the shell calls redeem as usual, gets `recovery_link_invalid`, and shows "request a new link"). The fragment is never sent to a server or in `Referer`; the response carries `Cache-Control: no-store` and `Referrer-Policy: no-referrer`. **The raw ticket token never appears in a URL.** |
| `GET /certificates/<public_id>.pdf?s=<signature>` | Streams `application/pdf` (`Content-Disposition: attachment`, `Cache-Control: no-store`). `s` is a `django.core.signing` token bound to that public id, valid 600 s (`CERT_PDF_URL_TTL_SECONDS`). A session of a staff user holding `events.view_certificate` (and a verified second factor when `STAFF_REQUIRE_OTP`) may fetch any certificate without `s`. Errors (plain JSON, same shape as the API): `403 pdf_link_invalid` (missing, tampered, expired, or signed for another id), `404 certificate_not_found` (unknown or revoked), `429 rate_limited`. Rendered in the request that serves it, never cached. |

### Registration response (`POST /registrations/`, `POST /tickets/recover/redeem/`)

The `registration` object gains:
- `qr`: `data:image/png;base64,...`, a real scannable QR PNG of exactly `ticket_token`. (`qr_png` is kept with the same value.)
- `calendar`: `{"title": event name, "location": venue, "description": string, "starts_at": "...Z", "ends_at": "...Z", "timezone": "Asia/Karachi", "google_url": "https://calendar.google.com/calendar/render?..."}`. Events have no end time in the data model, so `ends_at` is `starts_at` plus `CALENDAR_DEFAULT_MINUTES` (default 120); show it as "approximate" or build the `.ics` without DTEND. The description never contains the ticket token.

`POST /tickets/recover/redeem/` is unchanged otherwise: `{"token": "<signed token from the fragment>"}` -> `200 {"registration": {...}}`, `Cache-Control: no-store`, rate limited (30 per 10 min per IP, `429 rate_limited`), `400 recovery_link_invalid` when malformed, tampered, older than the TTL or cancelled. Redeeming the same link again within the TTL works (replay allowed by design: a student may reopen the email).

### `POST /certificates/claim/` (extended)

`certificate` gains:
- `pdf_url`: **short-lived signed URL** `https://site/certificates/<id>.pdf?s=<signature>` (replaces the unsigned one above). `pdf_expires_in_seconds: 600`. Claim again for a new one; the claim is idempotent.
- `qr`: data URI PNG encoding the absolute verify URL (`verify_url`, which is `PUBLIC_SITE_URL + "/verify/<id>/"`).
- `event_date`: `YYYY-MM-DD` of the event start in `SOCIETY_TIMEZONE`; `society_name`.
- Already present and used by the on-screen card: `holder_name`, `event.name`, `event.starts_at`, `event.venue`, `public_id`, `verify_url`, `issued_at`.

### Scheduled jobs (`events/cron.py`, never public)

`GET` or `POST /cron/outbox/ | /cron/reminders/ | /cron/retention/ | /cron/daily/` with header `Authorization: Bearer <CRON_SECRET>`. `401 cron_unauthorized` for a missing or wrong secret, `503 cron_not_configured` when `CRON_SECRET` is empty (the jobs refuse to run unauthenticated). Responses are JSON counts, `Cache-Control: no-store`, `X-Robots-Tag: noindex`. Not in `/api/v1/`; the front end never calls them.

## Page wording: `/api/v1/content/` (staff, permission `society.manage_content`)

- `GET` returns `{"sections": [{"id", "title", "where", "fields": [{"key", "label", "kind", "limit", "default", "value"}]}]}`. `value` is empty when nothing is saved, and the public page then shows `default` (the `[...]` placeholder). `Cache-Control: private, no-store`.
- `PATCH {"values": {"contact_email": "...", ...}}` saves the keys sent and returns the same listing. An empty value removes the override. Unknown keys, non-text values and values over the field's `limit` return 400 with `fields`, and nothing is saved. Text is one paragraph: line breaks and tabs become spaces. The `departments` field is the exception: one department per line (at most 40, 100 characters each, repeats dropped); it replaces the `DEPARTMENTS` setting for the registration list and its server-side check.
- The list of editable keys is `society/content.py`. Templates read them as `{{ T.key }}`; a test fails if a template uses a key that is not listed there.

## Wave 3 additions

Everything above that mentions switches, covers, ideas, usefulness, manual attendance and the certificate claim is new in this wave. In short: `POST /feedback/` and `POST /certificates/claim/` no longer take `ticket_token`; the old `ticket_mismatch` code is gone (use `attendance_not_found`); `POST /certificates/claim/` takes `event_id`, `student_id` and the registered `email` and returns the certificate directly (no emailed link, no redeem endpoint).

### Retention (`/cron/retention/`)
The response gains `ideas_anonymised`. Ideas older than `RETENTION_DAYS` (counted from creation) lose `name`, `email` and the address fingerprint; the title and text stay. Registrations are now selected as "not anonymised yet" rather than "has an email", so walk-ins added without an email are wiped too.

### Media categories (`/api/v1/media/`, errors use the flat shape of `docs/MEDIA.md`)
`category` accepts, besides `team`, `bts`, `prep`, `prof`: `cover` ("Event cover", photos only: a video is `400 invalid` with `fields.content_type`) and `site` ("Site media", photo or video). A `site` **video is capped at 8 MB** on the server (`fields.size`); this is the proxy for the "5 second background clip" rule because the server cannot measure the length. Photos stay 10 MB, other videos `MEDIA_VIDEO_MAX_MIB`. Public `GET /api/v1/media/` never returns `prof`, `cover` or `site` assets. Upload flow is unchanged (`sign` -> upload -> `complete`), using the same permission (`society.manage_media`); then pass the asset id to the event (`cover_id`) or to the site endpoint below (`manage_content`).

### `GET /api/v1/site/` (public, `Cache-Control: public, max-age=60`)
```json
{"panels": {"past":     {"kind": "image|video", "url": "https://...", "focus_x": 50, "focus_y": 50},
            "team":     null,
            "memories": null},
 "team_campus": {"url": "https://..."},
 "contacts": {"email":     {"label": "hello@college.edu", "href": "mailto:hello@college.edu"},
              "instagram": {"label": "@society", "href": "https://www.instagram.com/society/"},
              "linkedin":  {"label": "LinkedIn", "href": "https://www.linkedin.com/company/society/"},
              "place":     {"label": "Room 4, Block B"}}}
```
Every panel and `team_campus` is `null` when unset or when its upload is not finished; a `video` panel is a muted looping background clip, `focus_x/y` are percentages for `object-position`. `contacts` holds only values that are really filled in: a value that still equals the `[...]` placeholder default (or any `[bracketed]` text) is `null`, and only valid targets are returned (`mailto:` for a valid email; Instagram as `@name` or an https instagram.com link; LinkedIn only as an https linkedin.com link; `place` is plain text with no `href`). Never render a link for a `null` entry. The values come from Admin > Content (`contact_email`, `contact_instagram`, `contact_linkedin`, `contact_place`; same keys and defaults as before, the Instagram and LinkedIn fields now allow 200 characters). Errors on the `/site/` endpoints use the nested shape `{"error": {"code", "message"}}`.

### `/api/v1/site/staff/` (permission `society.manage_content`)
- `GET` returns `{"items": {"panel_past": {...}|null, "panel_team": ..., "panel_memories": ..., "team_campus": ...}}`; each entry is `{"asset_id", "kind", "url", "focus_x", "focus_y", "updated_at"}`. `Cache-Control: private, no-store`.
- `PUT {"key": "panel_past|panel_team|panel_memories|team_campus", "asset_id": 12 | null, "focus_x": 0-100, "focus_y": 0-100}` sets or clears one spot (focus optional) and returns the same listing. The asset must be a **ready** upload in category `site`; `team_campus` must be a photo. A replaced or cleared asset is deleted (with its stored file) unless another spot still uses it. `400 validation` otherwise; audited as `site_media.set`.

### Team
`GET/POST/PATCH /api/v1/team/` (staff, `manage_team`) items gain `avatar` (`""`, `"male"` or `"female"`; an unknown value is `400 invalid` with `fields.avatar`). `photo_url` is `""` when there is no ready photo; **an uploaded photo wins over the avatar**, the avatar is the fallback and `""` keeps today's initials look. New public `GET /api/v1/team/public/` returns `{"groups": [{"id": "chair", "label": "Chairperson", "members": [{"name", "role", "bio", "photo_url", "avatar", "initials"}]}]}` for published members in display order (groups with nobody have an empty `members` list).

**Team groups** (staff, `manage_team`). The headings on the Our Team page are rows of `TeamGroup`: the four original keys `chair`, `elective`, `selected`, `volunteer` (seeded by migration `society.0008`, cannot be deleted) plus any you add. `GET /api/v1/team/` now returns `groups: [{id (the key), pk, label, intro, position, builtin, count}]` in page order, and a member's `group` is any existing key. `POST /api/v1/team/groups/` `{label, intro?}` adds a group at the end (key is a slug of the label, made unique; at most 30 groups). `PATCH /api/v1/team/groups/<pk>/` changes `label` and `intro` (an original group's line under its heading is edited in Admin > Content, so its `intro` is ignored on the page). `DELETE` is `400 builtin` for an original group and `409 not_empty` while it has people. `POST /api/v1/team/groups/order/` `{ids: [pk, ...]}` lists every group exactly once, first on the page first (`400 invalid` otherwise). A group you added is left off the public page until it has a published person; an original group with nobody keeps its placeholder cards. `GET /api/v1/team/public/` follows the same order.

### Editing media and video links
- `PATCH /api/v1/media/{id}/` (staff) changes only the fields sent: `caption` (<=120), `alt_text` (<=150, photos only), `link_url`, and `category` (`team`, `bts` or `prep`). Cover, profile and site files are edited where they are used (`400 not_editable`). The error `message` is the first field error.
- `link_url` (also accepted on `POST /api/v1/media/sign/`) is an `http(s)` address of a video hosted elsewhere (YouTube, Drive...). It is for photos only (`400` on a video), at most 500 characters, and every public media item carries it (`""` when unset). The site shows that picture as a play button that opens the address in a new tab. This replaces uploading the video file on the free storage plan.

### Roles
`review_ideas` is given to `Organiser` and `Admin` (not to `Check-in volunteer`) by the migrate-time role setup. Run `python manage.py migrate` (or the next deploy) so existing groups receive it.

### Migrations
- `society/0007_mediaasset_link_url`: `MediaAsset.link_url` (text, default empty). Run `migrate` after `0006`.
- `society/0006_sitemedia_avatar_categories`: `MediaAsset.category` max length 4 -> 8 with the new `cover` and `site` choices, new `SiteMedia` table, `TeamMember.avatar` (default empty).
- `events/0002_switches_cover_ideas` (depends on society 0006): `Event.registration_enabled`, `feedback_enabled`, `certificates_enabled` (default true), `Event.cover` (FK, SET_NULL) with `cover_focus_x/y` (default 50, CHECK <= 100); `Registration.source` (default `online`), `Registration.semester` nullable (CHECK now allows NULL); `Feedback.usefulness` (nullable, CHECK 1..5); `EventIdea` table with the `review_ideas` permission; the new `certificate_link` outbox kind. All additive. The semester change cannot be reversed while rows with a NULL semester exist (walk-ins): delete or fill them first.
