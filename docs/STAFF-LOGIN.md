# Staff sign-in

Two ways to finish a staff sign-in, chosen per account:

| Account | Step 1 | Step 2 |
|---|---|---|
| Designated admin account(s) (only when `STAFF_EMAIL_2FA_TO` is set) | username + password at `/staff/login/` | a six-digit, single-use code emailed to the private address, entered at `/staff/2fa/verify/` |
| Every other staff account (and everyone, while `STAFF_EMAIL_2FA_TO` is empty) | username + password | authenticator-app code or a backup code, unchanged |

Bookmarkable dashboard link: **`/admin/`**. Signed out it sends you to the sign-in page and, after password and code, to `/#admin`. With a password-only session it goes to the code step. When already verified it goes straight to `/#admin`. (`/django-admin/` is Django's own admin and is unchanged.)

## What the emailed code guarantees

- Generated on the server with `secrets` (6 digits), sent only after the username and password were accepted.
- Stored only as a salted, keyed hash (`StaffLoginCode`), compared in constant time. Never in a response, a log line, an audit row or the email subject.
- Single use. A new code (resend) invalidates the previous one. Expires after `STAFF_EMAIL_CODE_TTL_SECONDS` (300). Dies after `STAFF_EMAIL_CODE_MAX_ATTEMPTS` (5) wrong entries; a new one must then be requested.
- Resend only after `STAFF_EMAIL_CODE_RESEND_SECONDS` (60), counted from the last send attempt (also a failed one). At most 10 codes per account per hour, and 10 code entries per account per 15 minutes (then a lock that doubles on repeats, like the password throttle).
- If sending fails, the person sees "We could not send the code right now", stays unverified, the undelivered code is dead, and an `auth.email_code_failed` audit row is written (no code, masked address). Nothing bypasses the code, not DEBUG, not `?next=`, not re-opening `/staff/` pages: the shared gate (`staff/permissions.py`) requires an email-code session for a designated account even when `STAFF_REQUIRE_OTP` is off, and authenticator codes and authenticator enrolment are refused for that account.
- The destination is private server configuration. The page shows only a masked form (`o***@e***.test`); logs and audit rows carry only the masked form.
- The console email backend is refused for these mails outside DEBUG (it would print the code into the server log): the send then counts as a delivery failure.

Audit actions: `auth.email_code_sent`, `auth.email_code_failed`, `auth.email_code_limited`, `auth.email_code_rejected` (with a reason, never the code), `auth.email_code_locked`, `auth.email_code_ok`.

## Owner set-up (production, in this order)

1. **Deploy this code and run the migration first, with the feature still off.** The new `staff_emailcodedevice` table is queried by django-otp on every sign-in, even for accounts that never use the emailed code, so a deploy without `migrate` breaks authenticator sign-in too. Use the project's usual release steps (README, "Release steps: `migrate`, `create_staff_user`, deploy"; against the live database `scripts\prod_manage.py migrate` as described in the README). Do this before setting any variable below.
2. **Enrol an authenticator for your admin account** (sign in at `/staff/login/`, scan the QR code, save the backup codes). While the emailed code is on it is not used, but it is your fallback: without it, switching the feature off would send a password-only session to authenticator enrolment, where a stolen password could register the attacker's authenticator.
3. **Make sure mail works.** In the hosting environment set the existing variables: `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend`, `EMAIL_HOST`, `EMAIL_PORT` (587), `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS=true`, `DEFAULT_FROM_EMAIL` (an address your mail provider lets you send from). Optional: `EMAIL_TIMEOUT` (seconds, default 10). Do not leave `EMAIL_BACKEND` on the console backend: the code mail is refused there. Redeploy and confirm that event emails (ticket, reminder) arrive.
4. Make sure the admin account is a superuser (`create_staff_user <name> --role admin --superuser`), or list it in `STAFF_EMAIL_2FA_ACCOUNTS`.
5. **Set the new variables** (server environment only; never in the repo; never the public contact address) and redeploy:
   - `STAFF_EMAIL_2FA_TO` = the private mailbox that receives the code (empty = feature off).
   - `STAFF_EMAIL_2FA_ACCOUNTS` = comma-separated usernames; empty = every superuser.
   - Optional: `STAFF_EMAIL_CODE_TTL_SECONDS` (300), `STAFF_EMAIL_CODE_RESEND_SECONDS` (60), `STAFF_EMAIL_CODE_MAX_ATTEMPTS` (5).
6. Test in a private window: `/admin/` -> username and password -> check the private mailbox -> enter the code -> the site opens at `/#admin`. Keep an already signed-in session open in another browser until this works.

**Break-glass.** If mail breaks, remove `STAFF_EMAIL_2FA_TO` from the environment and redeploy. Designated accounts fall back to the authenticator flow, which is why step 2 matters: an account with no authenticator would be sent to enrolment with a password alone.

## Known limits

- The resend delay is not atomic: two parallel password logins inside the same instant can each send a code. The first code is invalidated by the second and the hourly cap bounds the total.
- Only `tests/staff` forces `STAFF_EMAIL_2FA_TO` off. If your local `.env` sets it, superuser sign-in tests elsewhere may expect the authenticator flow.

## Local development

With `DJANGO_DEBUG=true` and no `EMAIL_HOST`, mail goes to the file backend and is written into `.dev-mail/` (gitignored; override with `EMAIL_FILE_PATH`). Open the newest file there to read the code. It is never printed to the console or the log (the console backend is not used for these mails even if configured). To try it: set `STAFF_EMAIL_2FA_TO=owner@example.test` in your `.env`.

Tests use Django's in-memory outbox (`mail.outbox`) and force the feature off by default (`tests/staff/conftest.py`).

## Known follow-ups (outside the sign-in code)

- **The overlay does not open from `#admin` yet (frontend, not done here).** `/admin/` lands on `/#admin`; the router treats an unknown hash as Home and leaves it in the address bar. Add after `initAdmin()` in `frontend/ts/main.ts`: `if (location.hash === '#admin') window.dispatchEvent(new CustomEvent('tvcs:open-admin'));` (the overlay listens for that event; check how it behaves without a session).
- The shared email layout footer (`templates/email/_layout.html`) says "used to register for an event". The code mail extends it and adds its own wording in the body; a `{% block footer %}` in the layout would let this mail replace that line.
