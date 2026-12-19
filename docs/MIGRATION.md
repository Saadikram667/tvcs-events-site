# Migration plan: prototype to Django application

Source of truth for design: `docs/reference/prototype/index.html` (never edit). Older notes: `docs/reference/*.md`.
Rule order when sources differ: development brief > final HTML (visuals) > `PROJECT-STATUS.md` > `HANDOFF.md`.

## Stage log

| Stage | State |
|---|---|
| 1. Foundation: Django + Vite/TS skeleton, prototype extracted into templates/CSS/legacy JS | **done**, builds and serves |
| 1b. Visual fidelity check of stage 1 against the prototype (both themes, 1440 and 375) | **done**: see `docs/verification/stage1-visual.md` (viewport-only; one 27px initial-scroll difference on a fresh `#home` load; no console errors) |
| 2a. Models, migrations, JSON API (`events/`, `docs/API.md`) | **done**: 226 tests pass on Docker PostgreSQL 16 (incl. 100 requests for 60 seats = 60 confirmed + 40 waitlisted) |
| 2b. Effects modules (`frontend/ts/effects/`), self-hosted fonts | **done**: `docs/verification/effects-perf.md` |
| 2c. Media backend + TUS upload module (`society/`, `frontend/ts/media/`, `docs/MEDIA.md`) | **done** with mocked HTTP; never run against a real Supabase project |
| 2d. Security review (static + dynamic): `docs/verification/security-*.md` | **done**, findings being fixed in wave 2 |
| 3. Staff login + TOTP, shared 2FA gate, shared rate-limit cache, CSP, security fixes | **done**: `docs/verification/security-fixes.md` (53 tests in `tests/staff/`); open items listed there and in README section 18 |
| 4. Certificate PDF, `/verify/`, `/ticket/recover/`, email outbox sender, cron | **done**: 219 `tests/events` at the time; real email sending unverified |
| 5. Front end wired to the API (replace `localStorage` prototype logic), admin overlay, memories, check-in page | public site **done** (see 5c); admin and check-in see 5b |
| 5b. Admin overlay (`frontend/ts/admin/`, `templates/partials/admin.html`) and staff check-in page (`/staff/checkin/<id>/`, `frontend/ts/checkin/`, `events/checkin_views.py`) | **done**, browser-verified at 1440 and 375 on SQLite with fake storage (details below) |
| 6. Final integration and retest | **done**: `docs/verification/integration.md` (348 tests on PostgreSQL, typecheck, build, live browser and curl checks; cold-load layout shift 0.514 found and fixed). Media `event_id` converted to a real foreign key (`society/0002`) |
| 7. Vercel build, performance | local production-mode build verified; indicative localhost performance recorded; **a real Vercel deployment has not been run** (Node in the Python build, cron limits, proxy headers unverified) |
| 8. README final pass | **done** (sections 15 and 18); real content, credentials and accounts remain as listed there |
| 5c. Public front end (frontend core): `frontend/legacy/prototype.js` deleted; `frontend/ts/api/client.ts`, `lib/{dom,format,validate,evtheme,state,router,ui}.ts`, `pages/{upcoming,past,eventpage,register,feedback,certificates,memories,reviews}.ts`; `events/management/commands/seed_demo.py` | **done**, browser-verified (README section 18) |

### Notes from 5c for the other agents

- **Admin contract.** The public site never opens the admin itself: `frontend/ts/admin` handles clicks on `#admb`, `#mm-manage` and `[data-evadd]` and the `tvcs:open-admin` event (`detail: {tab:'mm', eventId?: number}`). The effects pause while `document.body` has class `adm-open`. `templates/partials/admin.html` still has a hidden block of stand-in ids (`adm-form`, `adm-x`, `adm-tabs`, `adm-body`) for the old script; it can be deleted now.
- **CSP (security agent).** Needed by the public pages: `img-src 'self' data:` (QR PNGs and the certificate canvas `toDataURL`) plus the Supabase public media host; `media-src 'self'` plus the same host (video galleries; a mocked `https://example.com` video was blocked by `media-src 'self' blob:`); no inline scripts or handlers are used. The recap links (`video_url`) are plain `<a target=_blank rel="noopener noreferrer">`, no embedding.
- **Consent.** The API requires `consent: true`, so the registration form now has one required checkbox (`#rg-consent`). `photo_consent` is always sent as `false` (no UI for it).
- **Secrets in URLs.** `#recover=<token>` and `#verify=<id>` are read once and replaced with `#register` / `#certificates` through `history.replaceState`. Ticket tokens are only ever kept in the DOM, never in storage.
- **Dev note.** `PUBLIC_SITE_URL` points `verify_url` at another port in local dev; the PDF link is rebuilt on the current origin (path must match `/certificates/CERT-....pdf`).
- **Shared Playwright browser.** Other agents drive the same Playwright page; open your own context with `page.context().browser().newContext()` for walks.

## Decisions (and why)

1. **One Django-rendered shell, hash router kept.** `templates/index.html` includes one partial per `data-view`. `#home`, `#event-3`, back/forward, titles and focus handling keep working with no compatibility layer. Page data comes from JSON endpoints. Real Django URLs exist only where something outside the browser must reach them: `/verify/<id>/`, `/ticket/recover/<token>/`, `/certificates/<id>.pdf`, `/staff/login/`, `/staff/checkin/<event>/`, `/cron/<job>/`, `/api/v1/...`.
2. **Python 3.12** (`.python-version`). The machine also has 3.15, which current wheels (psycopg, Pillow) and Vercel do not target.
3. **Vite builds to `static_build/`** (generated, untracked); Django serves it through `STATICFILES_DIRS`; `collectstatic` writes `staticfiles/` (generated, untracked). `{% vite_assets 'ts/main.ts' %}` reads the manifest; with `VITE_DEV_SERVER` set it points at the dev server.
4. **Three.js is pinned to r128** (`three@0.128.0`) so the chip looks exactly like the approved prototype. Current three removed `sRGBEncoding`/`.encoding`/`convertSRGBToLinear`; porting is a possible later task, to be done only with a before/after screenshot comparison.
5. **PDF: ReportLab** (pure Python). WeasyPrint needs Pango/Cairo system libraries that Vercel's runtime does not provide. Bundle Geist and Playfair Display TTFs in `static/fonts/`.
6. **No background workers on Vercel.** Emails go to an outbox table (queued/sent/failed, attempt count). A Vercel Cron job calls `/cron/outbox/` (bearer `CRON_SECRET`) which drains it with `select_for_update(skip_locked=True)`. Nothing slow runs inside the seat transaction.
7. **Seats:** lock the event row (`select_for_update`), count confirmed registrations, insert confirmed or waitlisted with a monotonic join order. Unique (event, normalized Student ID) and unique idempotency key. Only a hash of the ticket token is stored; the raw token is shown once and emailed.
8. **Feedback is private.** It is shown only to authorised staff. The home-page "What members say" strip is backed by a separate, staff-approved `Testimonial` model, empty by default (section hidden when empty).
9. **Team group order and labels** follow the final HTML: Main selected members, Elective members, Volunteers.

## Supabase facts (from the official docs, read 2026-12-08)

- Runtime DB connection: transaction pooler, port 6543 (IPv4). Disable prepared statements (`prepare_threshold=None`) and server-side cursors (`DISABLE_SERVER_SIDE_CURSORS`). No session state, advisory locks or LISTEN/NOTIFY in transaction mode. `sslmode=require`.
- Migrations: direct connection (port 5432, IPv6 unless the IPv4 add-on) or the session pooler (port 5432, IPv4). Settings use `DATABASE_URL_MIGRATE` for `manage.py migrate`.
- Resumable uploads: TUS at `https://<ref>.storage.supabase.co/storage/v1/upload/resumable`, chunk size exactly 6 MiB, `x-upsert` optional. Auth by user JWT bearer, **or** a signed upload token (`createSignedUploadUrl` -> token sent in the `x-signature` header). The server issues the signed token; the service-role key never reaches the browser. The docs do not say whether an extra Authorization header is also needed with the signed token: verify against a real project.
- **Limit dependency:** Free plan global file limit is 50 MB and a bucket cannot exceed it. The required 150 MiB videos need a paid plan with the global limit raised in Storage Settings. Record this; do not reduce the limit.
- Vercel: Django is detected through `manage.py`; entry from `WSGI_APPLICATION`; `collectstatic` runs automatically when `STATIC_ROOT` is set; `[tool.vercel.scripts] build` in `pyproject.toml` runs after dependency install (a Build Command in project settings overrides it). The docs do not state the Python version rules, cron configuration, or how to run `npm run build`: these are **unverified until a real deployment**.

## Ownership while agents work in parallel

Edit shared files (`config/settings.py`, `config/urls.py`, `package.json`, `requirements*.txt`, `frontend/ts/main.ts`) only with small additive `Edit`s after re-reading them. Do not rewrite them wholesale.

| Area | Paths |
|---|---|
| Events domain, registration rules, API | `events/`, `tests/events/` |
| Visual effects modules | `frontend/ts/effects/` |
| Media, Supabase Storage | `society/` (media models/views), `frontend/ts/media/` |
| Front-end core (data layer, forms, admin UI) | `frontend/ts/` (except `effects/`, `media/`), `frontend/legacy/prototype.js` |
| Docs | `README.md`, `docs/` |

## Admin overlay and check-in page (stage 5b)

- **Gate:** no passcode. On open the overlay calls `GET /api/v1/staff/me/`; 401/403 shows "Organisers only" with `/staff/login/?next=/` (or `/staff/2fa/verify/` for `two_factor_required`). `initAdmin()` is called from `frontend/ts/main.ts`; it also listens for `tvcs:open-admin` (`{tab?, eventId?}`) and, in the capture phase, owns clicks on `#admb`, `#mm-manage`, `[data-evadd]`. It dispatches `tvcs:media-changed` after an upload or delete so the public Memories grid can refresh.
- **Interim shim:** `partials/admin.html` keeps empty hidden stand-ins for `#adm-form`, `#adm-x`, `#adm-tabs`, `#adm-body` because `frontend/legacy/prototype.js` still binds them at load (and still contains `admin2026`). Delete the shim and the legacy admin code together; `grep admin2026 static_build` is clean only after that.
- **Role-aware:** `can()` reads `staff/me` permissions. `staff/me` does not list `view_registration`, `add_testimonial`, `delete_testimonial` or `society.manage_media`; proxies used: `view_event`, `change_testimonial`, and a 403 from `media/staff/`. Adding them to `staff_me` would make the UI exact.
- **Check-in page:** gate is `staff.permissions.check(user, "events.check_in_registration")` (anonymous -> login redirect, no OTP -> 2FA redirect, wrong role -> 403). Scanning: native `BarcodeDetector`, else `jsqr@1.4.0` (pinned, ~131 kB min / 47 kB gzip, loaded only when needed; chosen over `@zxing/browser`, which is several times larger). Camera needs `Permissions-Policy: camera=(self)`.
- **Server change:** `events/services.check_in` now rejects a token scan whose `event_id` is another event with `409 wrong_event` (before this a ticket for event B scanned at event A's door checked the student in to B).
- **Gaps:** no demo-reset endpoint exists (`POST /api/v1/staff/demo/reset/` is called; 404 shows "not available"); check-in cannot be undone (API has no uncheck); the real Supabase upload path is unverified. Tests: `npm run test:unit` (Node >= 22.18), `DJANGO_DEBUG=true pytest tests/checkin`.
