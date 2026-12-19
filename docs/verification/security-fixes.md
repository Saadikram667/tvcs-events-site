# Security fixes: every finding from the two reviews

Sources: `docs/verification/security-static.md` (SEC-xx) and `docs/verification/security-dynamic.md` (H, D, M, A, S, C, K, V ids).
Tests named below are in `tests/staff/` unless a path is given. Full suite on Docker PostgreSQL 16: see the last section.
"Fixed" means code plus a test. Items marked "not tested here" need a real deployment.

## What was built

| Piece | Where |
|---|---|
| One staff gate (active + staff + OTP-verified session when `STAFF_REQUIRE_OTP` + permission) | `staff/permissions.py`; used by `events/views.py::_require_staff`, `society/permissions.py::require_staff` (all media routes), `staff/admin_site.py` (`/django-admin/`) |
| Sign-in `/staff/login/`, `/staff/2fa/verify/`, `/staff/2fa/setup/`, `/staff/2fa/backup-codes/`, `/staff/logout/` (POST) | `staff/views.py`, `staff/urls.py`, `templates/staff/` |
| `/django-admin/` has no password form of its own; it hands over to `/staff/login/` and needs a verified session | `staff/admin_site.py`, `staff/admin_config.py` |
| Login throttle, atomic slots, doubling lock, shared store | `staff/ratelimit.py`, `settings.LOGIN_THROTTLE` |
| Shared `DatabaseCache`, table created by `migrate` | `settings.CACHES`, `staff/migrations/0001_cache_table.py` |
| CSP, Permissions-Policy, CORP, `no-store` on private paths | `staff/middleware.py` |
| `create_staff_user` | `staff/management/commands/create_staff_user.py` |
| Safe number parsing | `staff/inputs.py` |

## Static review (SEC)

| Id | Status | Test or reason |
|---|---|---|
| SEC-01 | **Fixed** | `test_gate.py::test_media_requires_otp_on_every_route`, `::test_events_staff_api_requires_otp`, `::test_django_admin_requires_otp`, `::test_admin_no_longer_has_a_password_form`, `::test_media_works_after_second_factor` |
| SEC-02 | **Fixed** except CAPTCHA | `test_login.py::test_cache_is_the_shared_database_cache`, `::test_events_limiter_counts_across_instances_and_keeps_its_window` (also catches that `DatabaseCache.incr` resets a 1 h window to 300 s), `::test_client_ip_trusts_forwarding_headers_only_when_told_to`. CAPTCHA/Turnstile on `registrations/` and `tickets/recover/`: **not fixed**, needs a product and vendor decision; owner: events/front end. |
| SEC-03 | **Fixed by the front-end rewrite, verified here** | `frontend/legacy/prototype.js` is deleted; `grep -r admin2026 static_build templates frontend` is empty (checked in this wave). No server-side test. |
| SEC-04 | **Fixed** | `test_inputs.py::test_csv_export_respects_the_details_permission` (export without `view_registration_details` has no `father_name` or `email` column); the audit row records `details_included`. |
| SEC-05 | **Fixed** (CSP enforced by default; `CSP_REPORT_ONLY=true` for a first deploy) | `test_headers.py::test_csp_hash_matches_the_inline_theme_script_actually_served`, `::test_csp_directives`, `::test_csp_names_the_supabase_hosts`, `::test_csp_allows_the_tus_override_and_stays_closed_without_supabase`, `::test_report_only_switch`, `::test_vite_dev_server_allowed_only_in_debug`. `style-src` keeps `'unsafe-inline'` (84 `style=` attributes in templates, plus `el.style`); remove it when those become classes. |
| SEC-06 | **Not fixed** | Seat squatting needs a product decision (email confirmation step that holds a seat 15 min, per-email caps). Owner: product, then events. The shared rate limit (SEC-02) and CAPTCHA reduce scripted abuse only. |
| SEC-07 | **Not fixed** | Magic-byte check and quarantine bucket need a real Supabase project to test and a bucket design (media owner). The pending cap (SEC-15) limits the volume; `purge_pending_media` still needs scheduling (cron owner). |
| SEC-08 | **Fixed** | `test_login.py::test_lockout_per_user_and_ip_hides_correct_password`, `::test_lockout_per_ip_across_usernames`, `::test_success_clears_the_pair_counter`, `::test_lock_cools_down_exponentially`, `::test_otp_step_is_throttled`, `::test_same_generic_text_for_every_failure`. 5 tries per (user, IP) and 20 per IP per 15 min; the attempt is counted before the password is checked, so a parallel burst cannot out-run the limit; each lock lasts 15 min and doubles on repeats within 24 h (cap 24 h). |
| SEC-09 | **Fixed** | `test_inputs.py::test_parse_int`, `::test_public_media_list_never_500s`, `::test_unicode_digit_event_ids_on_public_posts`. One helper, `staff/inputs.py`, used by media and the events API paging. Events `services.to_int` already handled this. |
| SEC-10 | **Fixed** | `test_inputs.py::test_deeply_nested_json_is_a_400_not_a_500` (media). The events parser already caught `RecursionError`. |
| SEC-11 | **Fixed** | `test_hardening.py::test_ticket_does_not_open_another_events_door` (409 `wrong_event` when the door's `event_id` differs from the ticket's event). |
| SEC-12 | **Not fixed** | A purpose-specific ticket key changes every issued token, and a single-use recovery link needs a schema change. Owner: events. Do it before launch, while no real tickets exist. |
| SEC-13 | **Fixed** | `test_hardening.py::test_storage_client_never_follows_redirects_with_the_service_key` (no redirects, read timeout 8 s, one retry: worst case about 22 s), `::test_settings_refuse_unsafe_production_values` (https required outside DEBUG). |
| SEC-14 | **Mostly fixed** | `.env.example` now `DJANGO_DEBUG=false`; start-up refuses `VERCEL_ENV=production` with DEBUG or a key under 50 characters; `SESSION_COOKIE_AGE` 8 h, SameSite Lax explicit; `VITE_DEV_SERVER` ignored outside DEBUG; HSTS default 300 s. Tests: `test_hardening.py::test_settings_refuse_unsafe_production_values`. **Not fixed:** `sslmode=verify-full` (needs the Supabase CA file on Vercel, unverified), HSTS preload (deliberate). |
| SEC-15 | **Fixed** | `test_hardening.py::test_pending_uploads_are_capped_per_user_and_actions_are_audited` (20 pending per user, then 429; sign, complete and delete write `AuditLog` rows). |
| SEC-16 | **Partly fixed** | `.gitignore` gained `test-results/`, `playwright-report/`, `*.pem`, `*.key`, `*.sqlite3`. **Not fixed:** the events test fixtures still try `DATABASE_URL` first (owned by the events tests; changing the provider order touches all database selection), and the root `index.html` prototype copy. |
| SEC-17 | **Not fixed** (dev-ops) | Hash-pinned `requirements.lock` and CI audits need network and a CI system. `cors: true` in `vite.config.ts` is fixed (see V1). |
| SEC-18 | **Not mine** | The cron view lives in `events/` (`site_urls.py`, written by the cron agent) and was not reviewed here. Requirements stay as listed in the static report. |
| SEC-19 | **Not mine** | Retention is implemented by the cron agent (`tests/events/test_wave2_cron.py`); not reviewed here. The period itself is a product decision. |
| SEC-20 | **Fixed (documented)** | `settings.py` comment and `docs/API.md`; `test_login.py::test_client_ip_trusts_forwarding_headers_only_when_told_to`. |
| SEC-21 | **Fixed** | `events/views.py` keys `recover-student` and `ticket-student` on (student, IP). `test_inputs.py::test_recovery_and_ticket_throttles_are_per_student_and_ip` checks the limiter keys only; it does not drive the HTTP views (the response is a generic 202 either way). |
| SEC-22 | **Fixed** | `test_hardening.py::test_settings_refuse_unsafe_production_values` (anon key equal to the service key, or a JWT with `role: service_role`, stops start-up outside DEBUG). |

## Dynamic test (H, D, M, A, S, C, K, V)

| Id | Status | Test or reason |
|---|---|---|
| H1 | Pass | no change |
| H2 | **Fixed** | CSP tests under SEC-05 |
| H3 | **Fixed** | `test_headers.py::test_permissions_policy_camera_only_on_the_scanner` (`camera=(self)` only under `/staff/checkin/`) |
| H4 | Pass | no change; HSTS default lowered (SEC-14) |
| H5 | Open, not tested here | Needs a production-style `collectstatic` run and a real deployment (WhiteNoise headers, `.webp` type). |
| H6 | Pass | no change |
| H7 | **Fixed** | `test_headers.py::test_private_and_error_responses_are_no_store`, `test_gate.py::test_media_requires_otp_on_every_route` (`no-store` on denials) |
| H8, H10, H11, H12 | Pass | no change |
| H9 | **Fixed** | `test_headers.py::test_index_only_allows_safe_methods` |
| H13 | Not fixed | `.vite/manifest.json` is public build metadata, no secrets. Owner: build config; exclude `.vite/` from `collectstatic` if wanted. |
| D1, D2, D3, D5, D6 | Info | DEBUG-only behaviour; production refuses to start with DEBUG on Vercel production (SEC-14). |
| D4 | Pass | no change |
| M1, M2, M3, M4, M5, M6, M7, M8, M9, M10, M12, M13 | Pass | no change; `society/tests/test_media_api.py` still passes unchanged |
| M11 | Info | Any `manage_media` user can act on any asset: intended, documented here. Actions are now audited (SEC-15). |
| M14 | **Fixed** | `test_inputs.py::test_public_media_list_never_500s` |
| M15 | **Fixed** | same test (`offset` is clamped to 100 000; `limit` to 1..200) |
| M16 | **Fixed** | SEC-01 tests |
| M17 | **Fixed** | SEC-15 |
| M18 | Not fixed | = SEC-07 |
| M19 | **Fixed** | `test_hardening.py::test_bidi_overrides_are_stripped_from_captions` |
| M20 | **Partly fixed** | `HEAD` now works on media list and `/` (`test_headers.py::test_public_media_list_answers_head`). A JSON 404 for unknown `/api/` paths: not fixed, cosmetic. |
| A1, A2, A5 | Pass | no change |
| A3 | **Fixed** | `/django-admin/login/` no longer takes passwords: `test_gate.py::test_admin_no_longer_has_a_password_form`; the only password form is throttled (SEC-08) |
| A4 | **Fixed** | `test_gate.py::test_django_admin_requires_otp` |
| S1, S2, S3, S4, S6 | Pass / dev-only | no change |
| S5 | Environment | Start the static server with `--bind 127.0.0.1`. Not code. |
| C1, C2, C4 | Pass | no change |
| C3 | Info | The legacy script is gone; CSP is the backstop. Owner: front end (keep `textContent`/escaping). |
| C5 | **Fixed by the front-end rewrite** | see SEC-03 |
| C6 | **Already fixed** | Fonts are self-hosted; `grep googleapis\|gstatic` over templates, frontend and the bundle is empty, and `font-src 'self'` would block them. |
| K1 | Info | no change |
| K2 | Pass | no change |
| K3 | Not fixed | `frontend/ts/admin/dom.ts` and `frontend/ts/media/upload.ts` read the `csrftoken` cookie, so `CSRF_COOKIE_HTTPONLY` would break uploads. Owner: front end (switch to the `/api/v1/csrf/` token, then set it). |
| K4 | **Fixed** | `SESSION_COOKIE_AGE` 8 h (SEC-14) |
| V1 | **Fixed** | `vite.config.ts`: CORS limited to `localhost:8000` and `127.0.0.1:8000`. Verified by `vite build` only (dev server not run). |

## CSP result (answer to the front-end request)

`media-src` and `img-src` are built from `SUPABASE_URL`'s origin (public object URLs are `SUPABASE_URL/storage/v1/object/public/...`, same origin), so gallery images and videos load. `connect-src` has the `SUPABASE_URL` origin plus the origin of `storage.tus_endpoint()`, which honours `SUPABASE_TUS_ENDPOINT`. With `SUPABASE_URL` unset the policy collapses to `'self'` (`media-src 'self' blob:`), which is what you see on a local checkout without Supabase: set `SUPABASE_URL` in `.env` to test media locally. Covered by `test_csp_names_the_supabase_hosts` and `test_csp_allows_the_tus_override_and_stays_closed_without_supabase`. The inline-script hash is read from `templates/**/*.html` at start-up and compared with the served HTML in `test_csp_hash_matches_the_inline_theme_script_actually_served` (still green after `prototype.js` was deleted). Not tested in a real browser: a CSP violation at runtime (for example from a third-party embed) would only show in the console. Use `CSP_REPORT_ONLY=true` on the first deploy.

## Residual risks and decisions

- **First enrolment window.** Until a user confirms a device, the password alone can start enrolment (`create_staff_user` says so). Enrol straight away. After that, a password alone can neither enrol nor replace a device (`test_login.py::test_password_alone_cannot_add_an_authenticator_to_an_enrolled_account`). Lost phone: backup codes, or an administrator runs `create_staff_user <name> --role ... --reset-2fa`.
- **Lockout is also a denial of service** against a known username from one IP; chosen over per-username global locks, which would let anyone lock the administrator out from anywhere.
- **Counters on a database cache** cost one query per attempt, and `events.views.allow` is read-modify-write (a burst can lose a few counts: fine for abuse limits). Login uses atomic slots instead. Upgrade to Redis (Upstash) if request volume grows.
- **`TRUST_X_FORWARDED_FOR=true` on Vercel** relies on Vercel overwriting client-supplied `X-Forwarded-For` (stated in its docs; not re-fetched this session and not tested on a deployment). The code prefers `X-Vercel-Forwarded-For`, then `X-Real-IP`, then the rightmost `X-Forwarded-For` entry, never the leftmost.
- **Release steps:** `python manage.py migrate` (creates the `django_cache` table, or run `createcachetable`), `python manage.py create_staff_user <name> --role admin --superuser`, set `STAFF_REQUIRE_OTP` empty or true, `TRUST_X_FORWARDED_FOR=true`, `CSP_REPORT_ONLY=true` for the first deploy.
- `/django-admin/` OTP devices: the TOTP and static-token device admin pages exist there for administrators.
- **Test-suite ordering:** a root `conftest.py` runs `tests/events` first so the whole session uses PostgreSQL (a directory without the provider fixtures, such as `tests/checkin`, otherwise builds the test database on SQLite first and breaks everything after it).

## Results

Full suite on Docker PostgreSQL 16: 348 passed (staff tests: 53, in `tests/staff/`). `npm run typecheck`: clean. `manage.py check --deploy` with production variables: only W021 (HSTS preload, deliberate).
