# Final integration pass (2026-12-09)

Run by the integrating session against the new application, not the prototype. Dev server: `manage.py runserver` on SQLite with `DJANGO_DEBUG=true`, `DEMO_MODE=true` and `seed_demo --with-testimonials`. Browser: Playwright Chromium on Windows. Nothing here ran against a real Supabase project, a real SMTP server or a real Vercel deployment.

## Automated

| Check | Result |
|---|---|
| `npm run typecheck` (strict `tsc --noEmit`) | clean |
| `npm run build` (typecheck + Vite build) | passes; `frontend/legacy/` is gone |
| `npm run test:unit` | 11 passed |
| `pytest` (all of `tests/`, `events/`, `society/`) | all pass on Docker `postgres:16-alpine`; includes the 100-requests-for-60-seats test and 53 staff/security tests |
| `manage.py check --deploy` with production variables | only `security.W021` (HSTS preload, left off on purpose) |
| `collectstatic` with `DJANGO_DEBUG=false` | 211 files, 503 post-processed; `/` renders with hashed asset names |
| `admin2026` in `frontend/`, `static_build/`, `templates/` | not present (it remains only in the preserved reference copies under `docs/reference/`) |

## Live checks (browser and curl)

- Home at 1440 and 375 px, dark and light: matches the prototype except for demo event names and the corrected banner copy; no console errors or warnings; no horizontal overflow at 375 px.
- Unauthenticated requests: `/django-admin/` redirects to `/staff/login/`; `/staff/checkin/<id>/` redirects to login; every `/api/v1/staff/*` route returns 401; `/cron/daily/` returns 503 with no `CRON_SECRET`.
- Staff sign-in (`create_staff_user`, `/staff/login/`), then the Admin overlay: all seven tabs present; Overview shows live counts; Memories lists events from the database. Console clean.
- Production-mode CSP includes the Supabase origin in `img-src`, `media-src` and `connect-src` when `SUPABASE_URL` is set.

## Performance (indicative only)

Localhost, unthrottled, uncompressed, dev server, 1440x900, Chromium. These show relative behaviour and regressions; they are not field data and are not a substitute for a real-network run on the deployed site.

| Measure | Value |
|---|---|
| TTFB (warm) | 4 to 29 ms |
| First contentful paint | 330 to 370 ms |
| Largest contentful paint, Home | 240 to 350 ms |
| Requests on Home | 15 |
| Cumulative layout shift, Home, cold cache | 0.005 (0.514 before the fix below) |
| Cumulative layout shift, `#events` deep link | 0.14, from the page's own scroll to that section |

Build output sizes (from `npm run build`): main JS 155.5 kB (51.7 kB gzip), main CSS 48.3 kB (10.8 kB gzip) plus 4.4 kB, Three.js chunk 514.6 kB (130.5 kB gzip) loaded lazily after idle, jsQR 130.7 kB loaded only on the staff check-in page.

**Regression found and fixed in this pass.** The first cold load showed a layout shift of 0.514. The server HTML had no active view, and the script that activates one is a deferred module, so the first paint showed an empty `main` and the footer jumped when the script ran (the prototype ran synchronously before first paint). The Home view elements and `body[data-page="home"]` are now rendered active in the HTML, which is the state the router produces for `/`. Deep links to other pages still render Home for a moment before the router switches (`#register` measured 0.001, `#events` 0.14).

## Not verified

- Supabase: database, Storage, signed TUS uploads, the TUS `x-signature` route, real file limits and the plan needed for 150 MiB videos.
- Email delivery through a real SMTP provider.
- Vercel: that Node is available to run `npm ci && npm run build` in the Python build, the cron schedule the plan allows, and `X-Forwarded-For` behaviour for rate limiting. The Vercel docs confirm Python 3.12 as the default, `[tool.vercel.scripts] build`, and a WSGI `maxDuration` setting; they do not say whether Node runs.
- A real phone camera scanning the QR check-in.
- Screen-reader testing and a measured Lighthouse run.
- A pixel-level screenshot comparison beyond the viewport checks above and `stage1-visual.md`.
