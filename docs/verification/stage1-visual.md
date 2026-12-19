# Stage 1b visual verification: prototype (:8001) vs Django stage 1 (:8000)

Date: 2026-12-08 (captures roughly 23:36-23:50 local). Read-only check; no source edited.
Django :8000 needed no retry; no breakage seen.

## What was captured
- 44 screenshots per site, viewport only (not full page): `docs/reference/screenshots/prototype/` and `docs/reference/screenshots/django-stage1/`, same file names, e.g. `home-1440-dark.png`.
- Views: home, register, society, past-events, memories, event-1, feedback, certificates, privacy, admin-gate (overlay with passcode form), admin (unlocked with `admin2026`, Overview tab).
- Widths 1440x900 and 375x812; themes dark and light.
- Method: Playwright Chromium, fresh browser context per site/width/theme, `localStorage.tvcs_theme` pre-set, load with `?v=1#<view>`, wait 1.5 s. Admin: at 375 the burger menu was opened first, then `#admb` clicked.
- Theme set via localStorage; `data-theme` confirmed correct on every capture. Separately, clicking `#tgl` on both sites (1440): dark -> light, localStorage and aria-label updated, back to dark. Same on both.
- Per-view document title, hash, scrollHeight, scrollWidth recorded: identical on both sites for all 44 views.

## Differences
Every pair (44) was pixel-diffed (Pillow, per-pixel threshold 16) and the largest-diff pairs were opened and compared by eye (home 1440 dark, home 375 light, event-1 1440 dark and 375 dark, memories 375 dark, certificates 375 light, society 1440 light, admin 1440 dark, plus the re-captured home pairs). The remaining pairs were judged by diff percentage and bounding box only, not opened one by one.

| # | View / width / theme | Difference | Evidence |
|---|---|---|---|
| 1 | home, all 4 width/theme combos (also any initial load of `#home`) | **Initial scroll position.** On a fresh load of `...#home`, the prototype ends scrolled down (scrollY 27.2 px at 1440, 28.8 px at 375) so the "Working prototype." banner is scrolled out of view. Django stays at scrollY 0 with the banner visible. Reproduced 4/4 loads each, both widths. Content below is shifted ~27-29 px, which is why the raw home diffs are 11-27%. Cause not verified (likely native fragment scroll in the prototype with inline CSS vs Django's external CSS; the router only scrolls on later hash changes). Other views are not affected (their diffs are <0.5%). | `home-*` pairs; scroll probe |
| 2 | home, after forcing scrollTo(0,0) on both | Residual 1.3-2.0% pixel diff, by eye animation only (chip rotation/glow, marquee position, typing "next event" line, canvas particles). No layout, colour, or text difference seen. | temp re-capture, viewed 1440 dark |

Everything else: no visible difference found in the pairs I viewed. Small diffs elsewhere (0.003-0.5%) are scattered particle dots from the canvas background, a ticking countdown/clock minute in seed-relative dates (e.g. "11:39 PM" vs "11:40 PM" on event-1, because captures ran minutes apart), and anti-aliasing of those text pixels.

Raw diff % (threshold>16, whole viewport): admin 0-0.04, admin-gate 0-0.007, other views 0.003-0.50, home 10.9-27.2 (explained by #1).

## Console findings
Errors and warnings, page errors and failed requests were collected for every one of the 44 loads per site (plus the #tgl test).
- Django: none. Prototype: none.
- One uncategorised "Failed to load resource ... 404" appeared once on the very first throwaway prototype load (no URL captured); it did not recur in any later load of either site. Probably a favicon request; not confirmed.
- The prototype loads Google Fonts from the network; no failure was seen.

## Not tested
- Full-page (below the fold) rendering; only the first viewport was captured and diffed. Scroll-reveal sections lower down were not compared.
- Interactions beyond theme toggle and Admin unlock (forms, registration, check-in, feedback, certificate generation, other admin tabs, burger menu rendering itself, hover/focus states).
- Other viewports (768, 1920), reduced-motion, Firefox/WebKit.
- Hash navigation between views by clicking nav (each view was a fresh load).
- Deep-link scroll behaviour for non-home views beyond the pixel evidence.
- Note: a banner appears only in the scrolled-top state; whether #1 is regressive or an improvement is a product call.

## Verdict
PASS with one reproducible behavioural difference (#1, initial scroll on `#home` deep link). No colour, typography, layout, theme, or console regression found in the tested scope.
