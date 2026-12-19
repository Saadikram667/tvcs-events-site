# Tech Visionary Computer Science Society – Project Status

Last updated: 2026-12-08. This file is the single place that says what the site is, what was decided and why, what worked, what broke, and what state it is in now. The older files (`HANDOFF.md`, `SESSION-HANDOFF.md`, `REDESIGN-HANDOFF.md`) hold the blow-by-blow history and are still correct; this one is the summary.

---

## 1. What the site is

An events site for the Tech Visionary Computer Science Society. A student can browse events, register, check in, send feedback and collect a certificate. An admin can manage all of it.

It is a **working prototype**: one file, no server, no database. Everything is stored in the visitor's own browser.

| Item | Value |
|---|---|
| Main file | `index.html` (about 225 KB: HTML, CSS and vanilla JS in one file) |
| Original backup | `index.before-redesign.html` (untouched, the only backup kept in the folder) |
| Routing | Hash routes (`#home`, `#events`, `#past-events`, `#society`, `#memories`, `#register`, `#feedback`, `#certificates`, `#privacy`) |
| Data | `localStorage` key `society_proto_v2`; team memories in IndexedDB `tvcs_memories` |
| Theme | `localStorage` key `tvcs_theme` (`dark` default, or `light`) |
| 3D | Three.js r128 (hero chip). Falls back to a flat chip drawing if WebGL fails |
| Background | One canvas, `#net`, drawn by the `mb*` functions in the main script |
| Fonts | Geist, Geist Mono; Playfair Display italic for names on certificates |
| Admin passcode | `admin2026` (prototype only, it is in the page source) |

Demo data to try the flows: student `DEMO-003` with ticket `TKT-DEMO3` (can send feedback), student `DEMO-004` with ticket `TKT-DEMO4` (can get a certificate), certificate `CERT-DEMO3` (for the verify page).

### Pages

- **Home** – hero with the 3D chip, event carousel with filters, "how it works", links to past events, team and memories.
- **Events** – every event has its own page with its own theme, images and videos (themes live in the `EVT` array).
- **Past events** – recaps and media. The old "Moments" block was removed.
- **Our Team** – three groups: volunteers, executive members, main selected members.
- **Team Memories** – photos and videos, stored in the browser (IndexedDB).
- **Sign up** – registration form. The two check boxes were removed.
- **Feedback** – students send feedback. It is **not shown publicly**; only admins see it.
- **Certificates** – get and verify a certificate.
- **Admin** – passcode gate, stats, per-event tables, CSV export, certificate issue/revoke, and a Feedback tab.
- **Footer** – black, with a gold top line, nav lists, a contact column and a "Back to top" button.

---

## 2. Design system (current)

**Look in one line:** black and gold, quiet chrome, one bright moment (the 3D chip on a circuit-board background).

**Theme tokens** live on `:root` (dark) and `:root[data-theme="light"]`. `--ink`, `--bgr` and `--accr` are `r,g,b` triplets used like `rgba(var(--ink),.1)`.

| | Dark | Light |
|---|---|---|
| Background | `#0a0a0b` | `#f7f4ee` |
| Surface / surface 2 | `#121214` / `#1a1a1d` | `#fdfbf7` / `#efe9df` |
| Text / muted | `#ece8df` / `#a39d90` | `#1f1b16` / `#5e554a` |
| Gold / gold light | `#d8ae48` / `#ebcb7a` | `#8a5f0a` / `#6e4b05` |
| Live (status dot only) | `#4cc38a` | `#16a34a` |

- A small script in the `<head>` reads `tvcs_theme` and sets `data-theme` before first paint, so there is no wrong-colour flash on load.
- The toggle button (`#tgl`) calls `applyTheme()`, which saves the choice, updates the browser `theme-color`, and rebuilds the canvas.
- "Moments" (event art, event hero, code card, footer) stay dark in both themes.
- Event pages keep their own colours on purpose (this includes blue). That was the Round 2 request.

**Unslop rules applied:** sentence case, weights 600 or less, no gradient text, no glows or spotlights on UI, no hover lift or tilt, one easing curve, radii 8–10 for controls, 12–16 for cards, 18–20 for panels, mint green only as the status dot.

### The background

A circuit board seen in perspective. Chips with pin rows, copper traces and buses running into the distance, gold pads, soft bokeh. Light runs along the traces. The cursor (or a wandering light when idle / on touch screens) lights nearby traces and speeds the flow. A dark veil keeps the hero text readable.

Added in the latest pass:
- a faint grid and via dots under the traces (the board surface);
- small silkscreen part labels (U1, U2 …) and a pin-1 dot on the chips;
- a soft gold glow under the hero chip, on its own layer so it scrolls away with the chip (desktop only, 900px and wider). The rings, pad dots and fanned lines first drawn there were removed: they read as a stray circle and extra lines behind the chip.

Knobs: `MBPAL` (colours and strengths per theme, including the flow colour list), and the veil gradients (`mbVeil`, `mbTop`, `mbLeft`) in `mbBuild`.

### The 3D chip

The chip turns toward the cursor, measured from the chip itself, and leans and swells slightly when the cursor is close. When the mouse is idle for 4 seconds it drifts on its own. The strength is set in the chip's `draw()` function:

| Setting | Value now | Notes |
|---|---|---|
| Turn left/right | `tx * 0.32` | first version was 0.65 – too much |
| Tilt up/down | `ty * 0.22` | first version was 0.5 |
| Slide | `tx * 0.12`, `ty * 0.08` | |
| Swell near cursor | `near * 0.025` | |
| Smoothing | `dt * 5` | original was 4.5, first rework 9 |

---

## 3. History: what was done, in order

1. **Redesign (6 changes) and colour suggestions.** First big rework from the original file.
2. **Round 2 (11 changes).** Zoom-out, "Terminal Aurora" palette, new nav, faster "What members say", removed sign-up check boxes, removed Moments, per-event themed pages, Our Team page with three groups, feedback hidden from students, Admin feedback tab.
3. **Round 3.** End-to-end test with the agency-agents (Evidence Collector and Reality Checker), unslop pass, black footer with gold line, black and gold accent, a new perspective circuit-board background, light and dark theme toggle.
4. **Background pass 2.** Board surface, part labels, gold socket under the chip, chip follows the mouse more.
5. **Chip tuning and footer fix.** Chip reaction was too strong, so it was cut to about a third. Footer rail overlap and bottom row fixed.

---

## 4. Decisions and why

| Decision | Why |
|---|---|
| Keep everything in one `index.html` | It is a prototype that has to open by double-click and be handed over as one file. |
| Data in `localStorage` / IndexedDB only | No server exists. The site says so in the top bar and the footer ("data stays in this browser"). |
| Black and gold, with gold as the only accent | The society's logo is gold on black, and the user asked for black and gold. |
| Mint green only as the "live" status dot | Unslop rule: one accent, semantic colour only where it means something. |
| Per-event pages keep their own colours | Round 2 request: each event gets its own theme. |
| Feedback hidden from students, shown in Admin | Round 2 request. |
| Gold socket on a separate canvas layer, drawn after the dark veil | The veil removes about 70% of anything under it in the middle of the screen, which hid the socket completely. A separate layer also lets it scroll with the chip. |
| Socket rebuilt when `#scene` gets a size | At first build the hero scene has width 0, so the socket was skipped. A `ResizeObserver` rebuilds once. |
| Chip reaction measured from the chip, not the page | Feels like the chip is "looking at" the cursor, but strength kept low after user feedback ("it is to much reactive"). |
| Dark "moment" blocks stay dark in light theme | They are the rich spots; flipping them would lose the contrast. |
| Hide the progress rail while the footer is on screen | The fixed rail ran over the footer's text. |
| Only one backup kept in the folder | The user wanted a tidy project folder. |

---

## 5. What worked

- Light and dark theme with no wrong-colour flash on load.
- The perspective board background in both themes, with a clean console (no errors or warnings in the last runs).
- The 3D chip, its pulses along the traces, and the fallback to the flat chip when WebGL fails.
- 375px (phone) layout: hero stacks, footer collapses to one column, mobile menu works.
- Admin flows (passcode, tabs, CSV export with spreadsheet-formula protection, issue/revoke certificates, feedback tab).
- Both test agents (Evidence Collector, Reality Checker) ended Round 3 with no blockers.

---

## 6. What failed, and the fix

| Problem | Cause | Fix |
|---|---|---|
| Dark smudge behind the chip in light mode | Dark radial plate and halo meshes in the 3D scene | Hidden when the theme is light |
| Console `IndexSizeError` (negative arc radius) | Traces could wander behind the camera | `z` clamped in `mbProj` |
| Console `TypeError` reading `x` of null in Three's `Vector3.copy` | `getPointAt` returned null at exactly 0 or 1 | `u` clamped to 0.001–0.999 and result guarded |
| Hero text crossed by traces | Veil too weak | Stronger veil plus a left-side dim at 900px and wider |
| Admin passcode wiped while typing | A 30 ms deferred clear | Clear is now synchronous (`openAdm`) |
| `[YEAR]` number overlapped its title | Size and colour | Smaller, quieter |
| Progress-rail dots took keyboard focus | They were focusable links | `tabIndex = -1` |
| Gold socket invisible | Drawn before the dark veil, which erased it | Drawn after the veil |
| Socket missing entirely | `#scene` had width 0 when the board first built | `ResizeObserver` rebuilds when it has a size |
| Board grid barely visible | Alpha too low under the veil | Alpha raised (still subtle) |
| Chip too reactive | First rework used large turn and fast smoothing | Cut to about a third (see section 2) |
| Footer rail overlap | Fixed progress rail has a higher z-index than the footer | Rail fades out once the footer is in view |
| Page seemed to jump when toggling the theme in a test | Test artefact: Playwright scrolled up to reach the hidden header button | Not a site bug; a script click does not move the page |

### Process lessons (for whoever works on it next)

- The browser caches `index.html` hard. When testing, add a query string (`index.html?v=7`) or you will look at the old page and think your change did nothing.
- Screenshots taken in the middle of a section's reveal animation look faint or dark. Wait about a second.
- Playwright screenshots have to be saved under `.playwright-mcp/`. Delete that folder when done.
- Stop the test server by its PID only. Do not run a broad `taskkill`.

---

## 7. Current state

**Done and verified in a browser (Playwright, 2026-12-08):**
- Dark home at 1440px, light home at 1440px, dark home at 375px, console clean.
- Chip at the mouse extremes (far left, far right, over the chip, above it): turns a little, stays readable.
- Footer at 1440px dark and light, and 375px dark (before the rail fix; the rail fix itself was checked at 1440px dark).

**Placeholders you still have to fill in:**
- Footer contact column: `[EMAIL]`, `[ROOM OR OFFICE]`, `[@INSTAGRAM] · [@LINKEDIN]`.
- Demo event names such as `[EVENT NAME 1]`.

### Known issues, not fixed

- Unknown routes silently show Home (no "not found" page).
- "Reset demo data" does not clear IndexedDB memories.
- The verify page masks placeholder names oddly.
- Upcoming events accept check-in, feedback and certificates (labelled "Demo only").
- Event pages use their own colours, including blue, so they do not match black and gold.
- Spacing is not fully on a 4px grid in older rules.
- The gold socket only shows at 900px and wider.

### Not tested

- Real phones and touch input.
- Safari and Firefox.
- A frame-level wrong-theme flash on load.
- Text contrast over the animated canvas (checked by eye only).
- The footer in light mode at 375px, and the rail fix on a phone.

---

## 8. Possible next steps (only if wanted)

1. Fill in the placeholders (contact details, real event names).
2. A "not found" page for unknown routes.
3. Make "Reset demo data" clear team memories too.
4. Recolour event themes toward gold, or leave them as they are.
5. Tidy the spacing to a 4px grid.
6. Test on a real phone and in Safari/Firefox.
7. Move to a real backend if the site goes live (the prototype stores nothing outside the browser, so real registrations cannot work yet).
