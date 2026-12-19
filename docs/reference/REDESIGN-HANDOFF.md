# Redesign hand-off: society events website

Written for: you (the owner) and any Claude session that continues this work. State as of 8 December 2026.
Related files: `HANDOFF.md` (build guide for the real, server-backed site) and `SESSION-HANDOFF.md` (earlier work log). Both still describe the OLD design (violet/amber, footer, pause button, 7 pages). This file is the current truth.

## 1. Current state in one paragraph

The redesign you asked for is built in `index.html` and tested in a browser. All six requested changes are in. All 9 routes load with no console errors and no sideways scroll at 375, 768, 1180, 1280 and 1440 px. The 3D chip renders. Feedback, certificate lookup, certificate verify, Admin and the new Team Memories upload/delete all work. It is still a browser-only prototype (data in `localStorage`, media in IndexedDB). Nothing is deployed. The test web server was stopped and test data cleaned up. A colour-scheme change was only suggested, not applied.

## 2. Files in the project folder

| File | What it is |
|---|---|
| `index.html` | The site. One file, about 195 KB. Edit this. |
| `index.before-redesign.html` | Untouched copy from before this redesign (171,173 bytes). Copy it over `index.html` to roll back. |
| `REDESIGN-HANDOFF.md` | This file. |
| `HANDOFF.md`, `SESSION-HANDOFF.md` | Older docs, now out of date. |
| `.claude/skills/` | Copied skills: hallmark, 21st-* (ai, cli-use, design-sync, registry, ui-build, ui-explore, ui-reference, ui-review, video), hairline-adopt, hairline-create. They were copied, not installed as plugins, so they will not auto-update. |
| `.playwright-mcp/` | Created by the browser test tool (logs and snapshots). Safe to delete. |
| `../astryx-trial/` | Separate trial folder (next to the project folder). Astryx installed there only. Not connected to the site. |

Temporary working files are in `C:\Users\DELL\AppData\Local\Temp\claude\s\744892995819\scratchpad\` (scripts `splice.mjs`, `apply-js.mjs`, `apply-3d.mjs`, `apply-a11y.mjs`, `apply-review.mjs`, fragments `bg.js`, `mm.js`, `new-sections.html`, screenshots). Windows may clear this folder. Nothing in it is needed to run the site.

## 3. Everything that was done

### Earlier in the conversation
- Read `index.html`, `HANDOFF.md`, `SESSION-HANDOFF.md`.
- Tried the Astryx commands in a separate folder (`astryx-trial`). Result: Astryx is React 19 + StyleX and needs a build step, so it cannot be used in this no-build single HTML file. You chose "try it in a separate folder". It is reference only.
- Installed the three skill repos for this project only (Hallmark, 21st skills, Hairline) into `.claude/skills/`.

### The redesign (your numbered list)
1. **Layout.** Followed the "Society Event Prototype" order. Footer and its CSS removed. Home page order is now: hero, marquee, events, reviews, how it works, a three-card "more" strip. `#events` is now a spot on the home view, not its own page (the nav item "Events" scrolls to it). Responsive checks pass at the five widths above. Nav order: Home, Events, Sign up, Past events, About us, Team memories, Feedback, Certificates, Admin.
2. **Background.** The old dot-and-line constellation was replaced by a motherboard drawn on the existing `#net` canvas:
   - A still layer (chips, pins, traces, 45-degree corners, parallel buses, vias) is drawn once per resize into an offscreen canvas.
   - Each frame draws only moving glow pulses along the traces. Pulse colours are gold, ice blue, mint (the array `MBCOL` in the script).
   - The cursor lights nearby traces and speeds up and spawns pulses on them. No lines are drawn to the cursor.
   - On touch devices, and on desktop after about 3.5 s without mouse movement, a virtual cursor wanders on its own.
   - A dark radial veil keeps text readable. The pixel ratio is capped (1.5 on touch devices). Drawing stops when the tab is hidden or Admin is open. Reduced motion draws one still frame.
3. **3D chip.** Kept Three.js r128 with its integrity hash and the fallback to the flat chip. Added sRGB output, ACES tone mapping, converted colours so the gold stays gold, a hemisphere light plus a rim light, a clearcoat physical material for the chip and cube, sRGB textures at higher anisotropy, and a pixel ratio that updates on resize. Motion is now time-based (same feel at 60 and 144 Hz), the scroll influence is smoothed, and the chip sways slowly when nobody is moving the pointer.
4. **Society page.** Exact order: society name with logo, mission and purpose, story and future plans, team (photo, full name, role, short description), contact the society head, questions and answers (9 FAQs). Content that did not exist is an editable `[PLACEHOLDER]`. The logo is copied from the header logo by script.
5. **Pause Motion removed.** Button, CSS and its click handling are gone. The `paused` flag stays, driven only by the system "reduce motion" setting (now also reacting live when that setting changes).
6. **Team Memories page.** New nav item and page with filter pills (All, Team, Behind the scenes, Event prep, Videos), a responsive gallery, a photo lightbox (Esc closes, focus is trapped and returned) and native video controls. Upload and manage is in Admin, new "Memories" tab (passcode `admin2026`), reached directly from the "Add or manage memories" button on the page. Files go into IndexedDB (`tvcs_memories` / `media`).
   - Allowed: JPG, PNG, WebP, GIF, AVIF (up to 10 MB), MP4, WebM (up to 150 MB). SVG and empty files are refused.
   - Each upload can have a group, a caption and a photo description (for screen readers). Delete is two-press.

### Review passes
- Hallmark static linter run on `index.html`. About 100 of its findings are old styling debt (colour literals outside tokens, width transitions, missing Hallmark stamp) and were left. The two `#000` backgrounds I added were switched to `var(--bg)`.
- Code review agent and accessibility agent each reviewed the new code. Their findings and what was done are in sections 4 and 6.

## 4. Failures that came up, and the fix

| What went wrong | Cause | Fix |
|---|---|---|
| Edits, writes and shell commands were refused several times | A project gate hook requires facts before the first edit/create (callers, affected functions, data fields, verbatim user instruction) | State the facts in text, then retry the same call. Done every time. |
| Whole-file view and 25k-token read cap | `index.html` is large (two base64 images) | Read in offsets, grep for landmarks, edit with scripted exact-string replacements that assert one match each |
| Astryx cannot be used in the site | Needs React and a build step | Kept it in `astryx-trial` as reference only |
| `file:` pages were blocked in the test browser | Browser policy | Served over a local HTTP server (port 8765), stopped afterwards |
| Page would have blanked after the HTML split | Script still pointed at removed elements (`#pause` button, the stats ids `#s-ev` and similar) and `route()` knew no `memories` page | Removed the pause wiring, guarded `renderStats`, added `memories` and the events-on-home mapping to `PAGES`/`route()` |
| Lightbox could not take focus | It sat inside `<main>`, which is made inert while the lightbox is open | Moved `#lb` to the end of `<body>` at startup |
| Full-page screenshot showed big blank bands on the Society page | Reveal-on-scroll content is only shown after it scrolls into view | Not a bug. Scrolled through the page first, then the screenshot showed everything |
| Some of my own test scripts failed | Test mistakes: used `require` in the browser tool, read the Admin tab before waiting for it, switched reduced motion with a hash change that does not reload the page, forgot the event dropdown for the certificate lookup | Fixed the tests. The site was right in each case |
| A stray `reduced.png` appeared in the project folder | Screenshot path was relative | Deleted it |

### Fixes from the code review (all applied)
1. Object URLs leaked and deleted videos stayed in memory: old list is now revoked before it is replaced.
2. Arriving at `#events` could glide instead of jump: now uses an instant scroll.
3. Hashes like `#constructor` gave a blank page (this also existed in the old file): unknown hashes now go to Home.
4. Double click on Upload could store duplicates: the button is disabled until the tab re-renders.
5. The "not enough storage" message was likely never shown: the error path now reads the request error too.
6. The photo viewer stayed open when the page changed (for example browser Back): `route()` now closes it.
7. Empty files passed validation: zero-byte files are refused.

## 5. Decisions you should know about
- Stats panel, "who does what" and "wins" were dropped from the Society page to keep exactly your six blocks.
- Privacy is no longer in the menu (footer removed). It is reachable from the registration form hint and the last FAQ.
- The CSS variable names `--violet` and `--amber` no longer match their values (silver and gold). They are only names; renaming was not worth the risk.
- The "Working prototype" note under the top bar is still there, without the pause button.
- Hairline figures were not used (they are standalone HTML pieces, not a fit). Hallmark was used only as a lint/review aid, with no hooks installed.

## 6. Open items and risks (nothing here is blocking)
1. **WCAG 2.2.2 (accessibility, Level A).** With no pause button, the canvas, marquee, reviews carousel and 3D scene keep moving for people who have not turned on "reduce motion". I followed your request to remove it. If you must meet that standard, restore one "Pause motion" button: the `paused` flag, `applyPause()` and the `.paused` CSS rule still exist, so it is a few lines.
2. **Videos have no captions or description field.** Fine for silent clips; a problem for videos with speech.
3. Accessibility items I did not apply: Delete buttons in the Memories list are all just "Delete" (no file name), upload errors are toast-only, team names are `<b>` not headings, and "Add or manage memories" returns focus to the header after Admin closes.
4. **Uploads are browser-only.** Memories added in one browser are invisible to everyone else. The real site needs server storage (see `HANDOFF.md`).
5. **All `[BRACKET]` text is placeholder** and must be replaced: society name sentence, mission, goals, timeline, 4 team members (photo, name, post, description), head's contact details, several FAQ answers. To add a team photo, replace the `[PHOTO]` box with `<img src="photos/name.jpg" alt="">`.
6. **Not tested:** real phones, Safari, Firefox, a screen reader, and the motherboard canvas performance on large or high-DPI screens (it fills a full-size canvas each frame, with the pixel ratio capped).
7. `favicon.ico` returns 404 (harmless, existed before).
8. `HANDOFF.md` and `SESSION-HANDOFF.md` need updating to match the new design if you keep using them.
9. Skills in `.claude/skills/` were copied, not installed as plugins.

## 7. How to run, test and roll back
- Run: double-click `index.html` or serve the folder (`python -m http.server 8765`, then open `http://127.0.0.1:8765/index.html`).
- Demo data and codes: Admin passcode `admin2026`. Samples: Student ID `DEMO-003` with ticket `TKT-DEMO3` (feedback); `DEMO-004` with `TKT-DEMO4` (certificate, choose the event the form accepts); certificate ID `CERT-DEMO3` (verify).
- Quick checks: open every nav item, resize to phone width, open the Society page and check the order, upload a photo and a video in Admin > Memories, open the photo viewer with Esc, reload and confirm the files persist, then delete them.
- Roll back: copy `index.before-redesign.html` over `index.html`. Clear the saved memories by deleting site data for the page, or delete them in Admin > Memories.
- Colours are `:root` variables (`--bg --surface --surface2 --violet --violet-lt --amber --amber-lt --text --muted --field`). The motherboard and 3D colours are set separately: `MBCOL` in the background script and the `col(0x...)` values in `init3D`. A full re-colour needs both.

## 8. Colour scheme ideas (suggestions only, not applied)
Current: black `#050506`, silver `#C7CCD4`, gold `#FFB81C`.

| Scheme | Base | Accent 1 | Accent 2 |
|---|---|---|---|
| Terminal Aurora (recommended) | `#0B0F14` | `#3DF5B0` | `#6CB6FF` |
| Synthwave Silicon | `#0D0B1A` | `#FF4FD8` | `#2CE5F5` |
| Solar Compiler | `#12100E` | `#FFA62B` | `#FF6B5A` |

Optional extra: pick one accent at random on each visit so the site feels slightly different every time.

## 9. Suggested next steps
1. Fill in the placeholders (section 6, item 5) and add real team photos.
2. Decide on the pause button (section 6, item 1) and on captions for videos.
3. Pick a colour scheme, or say "rotating accent".
4. Test on a real phone and in Safari and Firefox.
5. When ready for the real site, follow `HANDOFF.md`, and store Memories on a server instead of the browser.

## 10. Round 2 changes (8 December 2026)
Done in `index.html`. A copy from before this round is in the scratchpad as `index.before-v3.html` (Windows may clear it).
1. Sizing: type, spacing, hero and 3D scene are about 12% smaller on screens wider than 700 px (block "slightly smaller type" at the end of the CSS).
2. Background: dark teal/navy base, amber-dominant glowing trace bundles (brighter and thicker near the bottom for depth), twinkling orange nodes, soft bokeh, chips with fine pins. Flow colours: `MBCOL`.
3. Colour scheme: Terminal Aurora (`#0B0F14` base, mint `#3DF5B0`, ice blue `#6CB6FF`). Amber is kept only in the background, as in your references.
4. Nav: text links with a glowing underline, "Sign up" as a button, quiet Admin button. The menu collapses at 1240 px.
5. "What members say" animation 60 s to 34 s (`.rvt`).
6. Sign-up: photo and agree tick boxes removed, with their checks, the admin note and the CSV column. Privacy text updated.
7. Past events: "Moments" removed.
8. Event pages at `#event-<id>`. Each event has one of 8 themes (automatic from its number, or chosen in Admin > Events), an About text (Admin > Events), details, and a photo/video gallery. Upload in Admin > Memories with "Show it on" set to the event. Team Memories shows only items not tied to an event. Deleting an event deletes its media.
9. About us renamed Our Team, with Main selected members, Elective members and Volunteers (placeholders). The other sections of the page were kept.
10. Feedback page no longer lists student feedback.
11. Admin > Feedback: filter by event, average, student name and ID, date, delete.
Note: the home "What members say" strip still shows reviews (anonymous unless the student ticked "show my first name").

## 11. Round 3: black and gold, light and dark theme, footer, new background, unslop pass

Backup before this round: nothing is kept in the project folder (the scratchpad holds `index.before-v3e.html`). `index.before-redesign.html` is still the untouched original.

### What changed
- **Theme system.** Tokens live in `:root` (dark) and `:root[data-theme="light"]` at the top of the stylesheet. `--ink`, `--bgr` and `--accr` are r,g,b triplets so `rgba(var(--ink),.1)` follows the theme. A script in `<head>` sets `data-theme` before first paint from localStorage key `tvcs_theme` (default dark). The toggle is `#tgl` in the header; `applyTheme()` in the main script saves the choice, updates `meta[name=theme-color]` and rebuilds the canvas through `mbTheme()`.
- **Black and gold.** Gold (`--amber`) is the single accent: buttons, active nav, headings in the footer, chip, certificate. Mint (`--live`) is only the status light (`.dot`, `.led`, `.st.open::before`). `.art`, `.evhero`, `.codecard` and `.foot` redefine the tokens to stay dark in both themes.
- **Footer.** `<footer class="foot">` after `</main>`: black, gold top hairline, brand, Explore, Take part, Contact (placeholders), copyright from JS, Back to top button. On phones it carries the bottom padding that `body` used to have, so the fixed Register bar does not sit on a bare strip.
- **Background.** Rewritten as a perspective circuit board (`mbProj` plane projection, depth-scaled traces, extruded chips with pins, bokeh, veil). Palettes are in `MBPAL.dark` / `MBPAL.light`. Cursor (or a wandering light on touch and when idle) lights nearby traces. A left-side dim keeps the hero copy readable from 900px wide up.
- **Unslop pass.** Geist and Geist Mono replace Inter, Unbounded, Big Shoulders and JetBrains Mono (Playfair Display italic stays for names on the certificate). No uppercase labels or tracking, weights 400-600, one easing `--ease`, radii 8-10 controls / 12-16 cards / 18-20 panels, no gradient text, glows, spotlights, hover lift, hover tilt, ghost text or marquee shimmer. Event cards use the event's own theme pattern as art instead of glossy orbs. Hero headline: "Find an event, register in a minute, get your certificate".
- **Round 3 CSS layer.** The last block of the stylesheet (`/* ===== Round 3 ...`) holds overrides that were easier to add than to rewrite the older rules; fold them in if you clean up.
- **3D chip, code card, certificate canvas:** recoloured gold and silver. In light theme the chip's dark plate and halo sprites are hidden (they smear on a light page).

### Bugs fixed on the way
- Canvas `arc` error from traces behind the camera plane (`mbProj` now clamps depth).
- `getPointAt` returning null in the chip pulse loop (clamped and guarded).
- Admin passcode field was cleared 30 ms after opening, which wiped a fast autofill.
- Progress-rail dots are no longer keyboard stops.

### Testing done
Evidence Collector (visuals, both themes, 375/768/1180/1440, all routes, overflow, focus, reduced motion, console) and Reality Checker (all flows, validation, XSS strings, Admin, theme toggle, footer links). No blockers.

### Known, not fixed
- `#event-999` and unknown hashes show Home silently.
- "Reset demo data" does not clear uploaded memories (IndexedDB `tvcs_memories`).
- The certificate verify page masks placeholder names oddly ("Issued to [SAMPLE 4").
- Upcoming events accept check-in, feedback and a certificate (the button says "Demo only").
- Event pages keep their own colours (some are blue, pink, etc.). That is the per-event theming from Round 2.
- Spacing is not fully on a 4px grid in the older rules. Not tested on real phones, Safari or Firefox; no frame-level check for a wrong-theme flash on load; contrast of text over the animated canvas was checked by eye only.

### Background pass 2 (after Round 3)
- Board surface grid and via dots, silkscreen part labels (U1..), a soft gold glow under the hero chip (own layer, scrolls with the chip, desktop only, rebuilt once #scene has a size; the rings, pad dots and fanned lines were removed because they cluttered the chip).
- 3D chip now turns toward the cursor measured from the chip itself, leans and swells when close (faster smoothing).
