# Security re-test (fixes verification + new code)

Scope: local copy only, authorised, no external host contacted, no source edited, nothing deployed or committed.
Method: in-process Django test client against PostgreSQL 16 (throw-away Docker container from `tests/events/conftest.py`) and SQLite, plus a production-like settings run (`DJANGO_DEBUG=false`, 70-char key, `check --deploy`), plus read-only requests to the dev server on :8000. Test scripts lived outside the repo (scratchpad); nothing was added to `tests/`.
Baseline: the existing suite is green (348 tests, 0 failures) on Docker PostgreSQL.
Status words: **Reproduced** = I ran it and saw the behaviour. **Unconfirmed** = by reading only or needs a real deployment.

## Summary

| Severity | Count | Ids |
|---|---|---|
| Critical | 0 | |
| High | 1 | R1 |
| Medium | 1 | R2 |
| Low | 6 | R3 to R8 |
| Info | 6 | R9 to R14 |

The single staff gate holds on every route and role I tried. The one serious problem is configuration, not code: the documented way to leave 2FA enforcement on (an empty `STAFF_REQUIRE_OTP=`) switches it off.

## Findings

### R1 (High, Reproduced) Empty `STAFF_REQUIRE_OTP=` turns the second factor OFF in production
- Where: `config/settings.py:14-15` (`env_bool`) and `:172`; `.env.example:59` (`STAFF_REQUIRE_OTP=` with the comment "empty = enforce"); `docs/verification/security-fixes.md` release step 4 ("set `STAFF_REQUIRE_OTP` empty or true").
- Cause: `env_bool` does `os.environ.get(name, str(default))`. An env var that is set but empty returns `""`, the default is never used, and `"" in {"1","true",...}` is False.
- Reproduction (production-like, `DJANGO_DEBUG=false`):
  ```
  unset STAFF_REQUIRE_OTP                  -> settings.STAFF_REQUIRE_OTP == True
  STAFF_REQUIRE_OTP=""                     -> False   <- what `cp .env.example .env` gives
  STAFF_REQUIRE_OTP=true / false           -> True / False
  python -c "from dotenv import dotenv_values; print(repr(dotenv_values('.env.example')['STAFF_REQUIRE_OTP']))"  -> ''
  ```
  With it False, `staff.permissions.check` never asks for `is_verified`, so a password-only session passes the gate on the events staff API, the media API and `/django-admin/`.
- Impact: the 2FA work is silently void for any deployment that starts from `.env.example` or follows the release note. A stolen or guessed staff password becomes full access (export of registrant emails, certificate issue, and for a superuser `/django-admin/`). Whether Vercel accepts an empty value is unverified; the finding does not depend on it (any `.env` copied from the example, Docker or another host is enough).
- Fix: `STAFF_REQUIRE_OTP = env_bool(...)` must treat empty as unset (`os.environ.get(name) or str(default)`), apply the same to every `env_bool`. In `.env.example` write `STAFF_REQUIRE_OTP=true`. Add a start-up refusal: not DEBUG and `STAFF_REQUIRE_OTP` False unless an explicit `ALLOW_NO_OTP=true`. Add a test that sets the env var to `""`.

### R2 (Medium, Reproduced) Login and public rate limits key on the full IPv6 address (a /64 rotates for free)
- Where: `staff/ratelimit.py:10-21` (`client_ip` returns `str(ipaddress.ip_address(ip))`), used by `login_view` (`staff/views.py:79-82`) and every `events.views.allow` limiter.
- Reproduction (PostgreSQL, TRUST off):
  ```python
  for i in range(1, 61):
      client.post("/staff/login/", {"username": u, "password": "wrong"}, REMOTE_ADDR=f"2001:db8:abcd:12::{i:x}")
  # 60 x HTTP 200 (no 429). The same loop from one IPv4 address gives 5 x 200 then 429.
  client_ip(REMOTE_ADDR="::ffff:1.2.3.4") -> "::ffff:102:304"   (a different bucket from "1.2.3.4")
  ```
- Impact: a client with an ordinary IPv6 allocation (a /64 is the norm) gets unlimited password guesses against the "5 per user per IP" and "20 per IP" limits, and unlimited registrations, feedback and recovery requests. Whether Vercel delivers IPv6 client addresses to the function is unconfirmed here. With 2FA enforced the guesses only reveal the password, and OTP has its own limit (R6), so the severity stays Medium. Combined with R1 (2FA off) the same bypass is unlimited guessing straight to full staff access.
- Fix: normalise before keying: IPv4-mapped IPv6 to IPv4, other IPv6 to its /64 (`ipaddress.ip_network(f"{ip}/64", strict=False).network_address`). Add a slow per-username global backstop (for example 200 failures per hour triggers a CAPTCHA or a delay, not a hard lock) so IP rotation of any kind cannot give unlimited guesses.

### R3 (Low, Reproduced) Check-in: a token for another event is accepted when `event_id` is present but not parseable
- Where: `events/services.py:508-510` and `:516` (the second copy is dead code), `events/views.py:367` (`_int_or_404` turns bad input into `None`).
- Reproduction over HTTP (verified check-in volunteer, OTP on, door = event A, token belongs to event B, check-in window of B open):
  ```
  POST /api/v1/staff/check-in/  {"ticket_token": "<B token>", "event_id": <A id>}  -> 409 wrong_event   (fixed, as claimed)
  POST /api/v1/staff/check-in/  {"ticket_token": "<B token>", "event_id": "abc"}   -> 200, B's student checked in
  POST /api/v1/staff/check-in/  {"ticket_token": "<B token>", "event_id": null}    -> 200
  POST /api/v1/staff/check-in/  {"ticket_token": "<B token>", "event_id": -1}      -> 200
  ```
  Service level, same result for `10**12` and `True`.
  The staff page always sends `event_id`, but `Number(root.dataset.eventId)` is `NaN` (serialised as `null`) if the attribute is ever missing, which silently disables the check.
- Impact: needs a check-in-permission account and a malformed or missing field, so it is a robustness gap, not an exploit. It fails open where the SEC-11 fix intends to fail closed.
- Fix: in `staff_check_in`, if the body has an `event_id` key and `to_int` returns None, answer 400 `validation`; for the token path require an event id. Delete the duplicate block at `services.py:516-517`.

### R4 (Low, Reproduced on PostgreSQL) NUL byte in an input gives HTTP 500
- Where: login username `staff/views.py:80-87`; staff registrations `q` `events/views.py:330`; audit log `action` `events/views.py:486`.
- Reproduction: `POST /staff/login/` with `username=a%00b` -> `psycopg.DataError: PostgreSQL text fields cannot contain NUL (0x00) bytes` (500). `GET /api/v1/staff/events/N/registrations/?q=%00` and `GET /api/v1/staff/audit-log/?action=%00` do the same (staff only). I ran this on PostgreSQL only; SQLite may behave differently.
- Impact: unauthenticated noise (500s, a consumed throttle slot, error logs). No data exposure.
- Fix: strip or reject `\x00` in one helper in `staff/inputs.py` and use it for those three inputs, or catch `DataError`.

### R5 (Low, Reproduced) Public media list exposes media of unpublished events
- Where: `society/media_views.py:80` (`MediaAsset.objects.filter(status="ready")`), new FK `society/models.py:27`.
- Reproduction: create a ready asset with `event_id` of an event whose `published=False`; `GET /api/v1/media/` as anonymous returns it with `event_id` and the public storage URL. `?event=<id>` filters by it too.
- Impact: the existence of an unpublished event (and its photos) is public. Pending rows, `original_name`, `uploaded_by`, `size_bytes` and `status` do not leak (checked with `?status=pending` and others).
- Fix: `public_list` should use `Q(event__isnull=True) | Q(event__published=True)`.

### R6 (Low, Reproduced) The 2FA throttle is global per user, so a stolen password can lock the real user out
- Where: `staff/views.py:115` and `:149` (`_limit("otp", user.pk)`), `staff/ratelimit.py:50-64`.
- Reproduction: attacker signs in with the password and sends 8 wrong codes (6 x 200, then 429). The real user signs in from another IP and sends the correct code: 429.
- Impact: denial of service for the account (15 min, doubling to 24 h on repeats) by anyone who has the password. Not an auth bypass. The fixes doc lists the login-side lockout as a chosen trade-off but not this one.
- Fix: key the OTP bucket on (user, IP) with a higher global cap, or count only wrong codes from sessions that have not recently passed 2FA.

### R7 (Low, config trap; spoof half Reproduced, shared-IP half is a deployment assumption) `TRUST_X_FORWARDED_FOR` fails badly both ways
- Where: `config/settings.py:175` (default False), `.env.example:60` (ships `true`), `staff/ratelimit.py:16-17`.
- Reproduction: with TRUST on and no overwriting proxy, 30 wrong logins with rotating `X-Forwarded-For` (rightmost) and then rotating `X-Vercel-Forwarded-For` all return 200, so both login limits are bypassed. A leftmost spoof with a real proxy appending the true IP on the right is correctly ignored (429 after 5). Not run, only reasoned from the code: with TRUST off behind a proxy every visitor would share the proxy's address, so 20 failed logins by anyone would lock the whole login page for 15 min (doubling).
- Impact: the settings are documented but one wrong value defeats or DoSes the throttle, and the example file ships the permissive value.
- Fix: honour `X-Vercel-Forwarded-For` / `X-Real-IP` only when `os.environ.get("VERCEL")` is set (or an explicit second flag), default the example to `false`, and log a start-up warning when TRUST is on without `VERCEL`.

### R8 (Low, Unconfirmed) Database cache culling can evict live rate-limit keys
- Where: `config/settings.py:201-208` (`MAX_ENTRIES` 100 000, `CULL_FREQUENCY` 4), Django `DatabaseCache._cull`.
- Reasoning only: when the table is over the cap Django deletes the lowest `cache_key` values (the keys are SHA-256 hex, so effectively random), not the oldest, so a flood of distinct keys can drop lock and slot rows. Every `set` and `add` also runs `COUNT(*)`. Reaching 100 000 live rows needs many IPs, so this is low; I did not load-test it.
- Fix: Redis/Upstash for counters, or a dedicated table with an age-based purge.

### Info
- **R9** Failed-login log line writes the submitted username (`staff/views.py:89`, `%r`, first 60 characters). People paste passwords into the username box; they would sit in Vercel logs. Log a hash, or only "unknown user".
- **R10** `DJANGO_SECRET_KEY=change-me` (`.env.example:6`) is accepted outside `VERCEL_ENV=production` (`config/settings.py:216` is the only length check). Ticket tokens are `HMAC(SECRET_KEY, registration.public_id)`, so a guessable key weakens them. Apply the 50-character check whenever DEBUG is off.
- **R11** `PUBLIC_SITE_URL` is not validated in production; if unset, certificate QR links and emails point to `http://localhost:8000`.
- **R12** No role except superuser holds `society.manage_media` (`events/apps.py:12`). Admin and Organiser get 403 on all media routes (matrix below). Fails closed, so not a vulnerability, but whoever "fixes" it should add the permission to a role deliberately.
- **R13** Migration `society/0002_media_event_fk.py` does `RemoveField(event_id)` then `AddField(event)`: any existing event-linked rows lose the link (they become team memories). Harmless on an empty database; not run with data (unconfirmed).
- **R14** The prototype `index.html` (contains `admin2026`) is still a tracked file at the repo root (also under `docs/reference/`). Django does not serve it (404 in the production-like run). Vercel behaviour is unverified; consider `.vercelignore` for `db.sqlite3` (holds a `demo_admin` superuser in the working tree, gitignored), `tests/`, `docs/`, `index.html`, `.playwright-mcp/`. `/static/staticfiles.json` (file list) is public, which is harmless.

## What I tested and found HOLDING

**1. Staff gate (`staff/permissions.py`).** `STAFF_REQUIRE_OTP=True`, 30 routes (every `/api/v1/staff/*`, every `/api/v1/media/*` staff route, `/django-admin/` and sub-pages, `/staff/checkin/<id>/`) with: no session, password-only Admin, password-only **superuser** (all permissions, so only the OTP check can deny), verified volunteer, organiser, admin, superuser.
- No session and password-only (including superuser): every route 401/403 or a redirect to sign-in; `/django-admin/*` redirects to `/staff/login/`; nothing returned 200.
- Role matrix as designed (V = volunteer, O = organiser, A = admin, S = superuser): staff events list/GET V/O/A/S 200; create/patch event 403 for V; export, bulk-issue, cancel, feedback, certificates, testimonials 403 for V, 200 for O/A/S; audit log 403 for V and O; `DELETE event` only A and S; media routes 403 for V/O/A and usable only by S; django-admin model pages S only. No escalation found.
- Inactive user or `is_staff` removed mid-session: next request 401/403. Deleting the TOTP device drops the verified session. A verified session of user A does not carry over when user B logs in on the same browser. User B's 2FA code on A's session is rejected. A password-only session cannot enrol a second device or reach backup codes once a device exists.
- `/certificates/<id>.pdf` without a signature falls back to the staff gate (`events.view_certificate`): anonymous 403, password-only superuser 403, password-only admin 403, verified volunteer 403, verified organiser 200 `%PDF` (tested).
- IDOR: staff endpoints are global by role (no per-event ownership); that is the design. Public endpoints need student id + ticket token + event id and answer wrong-student and wrong-token identically.

**2. Throttle and redirects.** Untrusted mode ignores `X-Forwarded-For`, `X-Real-IP` and `X-Vercel-Forwarded-For`. 25 parallel correct-password logins on PostgreSQL: exactly 5 got through (attempt counted before the password check, atomic `cache.add` slots). After the lock the correct password is refused. Username variants: the bucket key is `strip().lower()`, so case and whitespace variants (`ALICE`, `Alice `, ` alice`) share one bucket by construction (not observed directly: my variant loop aborted on the NUL-byte case, R4). Zero-width and full-width variants get their own pair bucket but `authenticate` rejected `ALICE`, `alice `, full-width and Kelvin-sign forms (checked directly), and the 20-per-IP cap still bounds them. `next=` open redirect closed (tested) for `//host`, `///host`, `////host`, `/\host`, `\\host`, `https:`, `http:host`, `javascript:`, tab and CRLF variants, `//host/%2f..` on POST login (OTP off, unenrolled user), on GET login while signed in, and on `/django-admin/login/?next=//evil.com`. The unsafe values become `/staff/`; `/%5chost`, `/%09/host`, `/..//host` come back as same-origin paths. The 2FA verify/setup pages and the check-in page use the same `safe_next` / `quote`; I checked those by reading and a single `/staff/checkin/1/?x=//evil.com` request, not by driving the 2FA flow with hostile `next` values.

**3. Check-in.** Replay returns `already_checked_in` with the original timestamp. 12 simultaneous check-ins of one ticket on PostgreSQL: exactly one `already=False`. Cancelled, waitlisted, too early, too late all refused. Manual entry with another event's student id: 404 `not_registered`.

**4. Registration, tickets, feedback, certificates.** 20 concurrent registrations for 5 seats on PostgreSQL: exactly 5 confirmed, join orders 1..20 unique. Idempotency: same key and body replays the same ticket; same key with a different student or event gives 409 `idempotency_conflict`; a fresh key for a registered student gives 409 `duplicate_registration` (no ticket leak). Token format `TKT-` plus 20 symbols (100 bits); case, dash and space variants normalise to the same hash; garbage, NUL, 1000-char and null never match. Feedback before check-in is refused; certificate before feedback is refused; rating `0, 6, True, "x", 5.5, None, [5], {}, fullwidth digit` rejected; a cancelled registration cannot claim (`ticket_mismatch`). `verify` returns the same five keys for valid and unknown, holder masked as `Ayesha K.`. Signed PDF: valid 200 `%PDF`; missing, garbage, tampered, token for another certificate, token with the recovery salt, expired (+601 s) all 403; revoked 404; lower-case id 404. CSV: cells starting `= + - @ TAB CR` get a leading quote (checked with a hostile email and accessibility text); the "no father or email column without `view_registration_details`" rule was not re-run by me (covered by `tests/staff/test_inputs.py`, which passes).

**5. CSP.** `/`, `/staff/login/`, `/staff/`, `/staff/checkin/<id>/` and the live dev server: exactly one inline script, its sha256 is in `script-src`, no `unsafe-inline` or `unsafe-eval` for scripts, no `on*=` attributes, no `javascript:` URLs; camera allowed only under `/staff/checkin/`; private paths `no-store`; production-like run adds HSTS, `upgrade-insecure-requests`, CORP, COOP, `DisallowedHost` 400 for a bad Host and `X-Forwarded-Host` ignored. `style-src 'unsafe-inline'` remains (known, accepted). Frontend: `innerHTML` is only used through the escaping `html` tag (every interpolation escaped, quotes included) or constant markup; admin and check-in code use `createElement`/`textContent`; `raw()` only receives constants; URLs go through `safeUrl` (http/https) or a path whitelist (certificate PDF); the lightbox sets `src` via `safeUrl` and text via `textContent`. Django templates: no `|safe`; `next` is validated before rendering.

**6. Media.** All sign/complete/delete routes need the gate plus `manage_media`. Server chooses the path (`media/<year>/<uuid>.<ext>` or `events/<id>/<uuid>.<ext>`); client `path`, `storage_path`, `status`, `uploaded_by`, `kind` ignored. Rejected: svg, html, extension mismatch, bidi filename, size 0/negative/bool/float/over 10 MB or 150 MB, event id 0, -1, string, 2^70, non-existent, bad category, long or non-string caption, arrays and oversized or deeply nested bodies. 21st pending upload gets 429. `complete`: not uploaded 409; wrong size or content type 422 and the object and row are removed; `asset_id` string, bool, 2^63, -1, float, null all 400/404. CSRF enforced (tested with `enforce_csrf_checks`) on login, media sign, staff check-in, staff events and public registration POSTs and on media DELETE; logout is POST only. The 2FA pages' CSRF was not driven separately (same middleware). Public list never shows pending rows, `original_name`, `uploaded_by`, `size_bytes` (apart from R5).

**7. Secrets.** Regex and keyword scan (JWT, AWS, Stripe, private key, `service_role`, DB URL with password, `admin2026`) over source, templates, docs, `static_build/`, `staticfiles/`: only placeholders in `.env.example` and the old prototype passcode in docs and the two prototype HTML copies. No `.env` file, no source maps, no key in the bundle. `check --deploy` with production values: only W021 (HSTS preload, deliberate). `/.env`, `/manage.py`, `/db.sqlite3`, `/static/.vite/manifest.json` all 404 in the production-like run. Cron: 503 with empty secret.

## Could not test (needs real Supabase / Vercel / a browser)
- Whether a signed TUS upload token can be reused to overwrite an object after `complete` (depends on Supabase `x-upsert`), bucket-level MIME and size enforcement, and the object's content type being client-controlled at upload time. No magic-byte check exists (SEC-07, known).
- Vercel overwriting `X-Forwarded-For`, `X-Vercel-Forwarded-For`, `X-Real-IP`, and whether IPv6 clients reach the function (decides R2 and R7 in practice).
- Behaviour of `DatabaseCache` through the Supabase transaction pooler under load (R8), production WhiteNoise headers (H5), real SMTP, and the cron call with Vercel's bearer header.
- A real browser run of the CSP (a violation from a third-party embed would only show in the console).
- Mail abuse (registering with someone else's email to send them a ticket mail) and seat squatting stay open as SEC-06; I did not re-test them.

## Fixes from earlier reviews that I re-checked and that hold
Run by me: SEC-01 (gate on all routes), SEC-05 (CSP hash and policy), SEC-08 (throttle: atomic, counted first; the doubling lock itself I did not time), SEC-09/10 for the media list and body parsing, SEC-11 (wrong_event for a valid event id; see R3 for the malformed-id gap), SEC-15 (pending cap of 20), H3 (camera only on the scanner), H7 (`no-store` on private paths), A3/A4 (admin has no password form, needs a verified session), M16 (media behind OTP), cron 503/401 behaviour.
Not re-run by me, covered by the repo's own tests (suite green) or reading only: SEC-04 CSV permission test, SEC-20, SEC-21, H9, M19 (my media test hit the filename, not the caption), K4, V1. SEC-06, SEC-07, SEC-12 remain open as recorded.


## Resolution (integrating session, 2026-12-09)

Fixed and covered by tests (`tests/staff/test_retest_fixes.py`, `tests/checkin/test_checkin_page.py`):

- **R1** `env_bool` now treats an empty value as unset, so `STAFF_REQUIRE_OTP=` keeps 2FA on; `.env.example` ships `true`; with `VERCEL_ENV=production` settings refuse to start if 2FA is off.
- **R2** `staff/ratelimit.py`: IPv4-mapped IPv6 maps to IPv4, and a new `throttle_ip()` keys every limiter (login, public API, PDF) on the IPv6 /64. Audit rows keep the exact address (`client_ip`, a `GenericIPAddressField`). Not done: the per-username backstop beyond the existing (user, IP) bucket.
- **R3** `staff_check_in` answers 400 when `event_id` is missing or unparseable; the duplicate dead block in `services.check_in` is removed. The check-in API now requires `event_id` for token scans too (two existing tests were updated).
- **R5** the public media list excludes media of unpublished events.
- **R7** `.env.example` ships `TRUST_X_FORWARDED_FOR=false` with a loud note to set it true on Vercel only.

Not fixed (accepted or deferred): R4 (NUL byte 500 on PostgreSQL), R6 (a stolen password can lock the OTP bucket), R8 (cache culling, unconfirmed), R9 to R14 (info). R6 is a denial of service for one account by someone who already has the password; R4 returns a 500 and leaks nothing.
