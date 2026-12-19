# Prototype inventory

What the approved prototype (`docs/reference/prototype/index.html`, 2557 lines) contains, and which parts are real behaviour versus browser-storage simulation. Line numbers refer to that file.

## Views (hash routes)

One page is visible at a time (`[data-view]`); the router is `route()` (line ~2525).

| Hash | View | Notes |
|---|---|---|
| `#home` | Hero + 3D chip + typed code card, marquee, upcoming-events carousel, "What members say", How it works, "More" links | `#events` is not a page: it shows Home and scrolls to the carousel (kept) |
| `#events` | Home, scrolled to `#events` | nav "Events" |
| `#past-events` | Latest recap, category pills, past-event cards | |
| `#society` | "Our Team": name, mission, story/timeline, team (Main selected members, Elective members, Volunteers), contact, FAQ | all copy is `[PLACEHOLDER]` text |
| `#memories` | Team memories grid, filters (All, Team, Behind the scenes, Event prep, Videos), lightbox | |
| `#event-<id>` | One event's own page, own colour theme (8 themes in `EVT`), details, gallery | back link goes to Events or Past events by date |
| `#register` | Registration form, seat bar, ticket (flips to QR), "Find my ticket" | |
| `#feedback` | Feedback form (event, Student ID, Ticket ID, stars, comment) | |
| `#certificates` | Show my certificate (flips to QR + ID), verify by ID | |
| `#privacy` | Six panels | |
| Admin | overlay opened by the nav button | tabs: Overview, Events, Registrations, Feedback, Certificates, Memories, Settings |

Unknown hashes fall back to Home. Title becomes `<Page> | Tech Visionary Computer Science Society`; nav item gets `aria-current="page"`; focus moves to the page heading; scroll resets.

## Forms and validation

- Registration: event, full name (letters, marks, space . ' ’ -, 2-80), father's name (same rule), email, Student ID/ARN (3-20 of A-Z 0-9 -, normalised), department (allow-list select), semester (1-12), accessibility needs (optional, 200). The two former checkboxes are gone. Errors appear in one `role=alert` box with `aria-invalid` and focus.
- Ticket lookup: Student ID + email. Feedback: event, Student ID, Ticket ID, 1-5 stars, comment (<=600), and a "show my first name" checkbox (**removed in the new build: feedback is private**). Certificate: event, Student ID, Ticket ID. Verify: certificate ID.
- Admin: per-event editors (name, category, venue, three datetime-locals, seats, theme, about), registrations table with check-in checkbox, door check-in by Student ID, CSV text box, feedback list, certificate table (issue all, cancel/restore), memories upload form, settings (passcode, reset demo data). Destructive buttons use "press again to confirm" (4 s).

## Real versus simulated

| Part | Prototype | New build |
|---|---|---|
| Registration window, seats, waitlist | browser clock and `localStorage` | server clock, PostgreSQL row lock, unique constraints |
| Tickets and QR | `TKT-...` id in storage; look-alike QR canvas | secret token (hash stored), real QR PNG |
| Check-in | "Demo only" button on the ticket, admin checkbox | organiser check-in (scan or manual) inside a window |
| Feedback | stored, also shown on Home strip | private, staff only |
| Certificates | drawn on a canvas client-side | server PDF (ReportLab), unguessable public id, `/verify/<id>/` |
| Admin | passcode `admin2026` in page source | Django auth, roles, TOTP 2FA, audit log |
| Media | IndexedDB blobs | Supabase Storage (TUS resumable), metadata in PostgreSQL |
| Emails | none | outbox + scheduled drain |
| Theme preference | `localStorage tvcs_theme` | unchanged (non-sensitive) |

## Animations and effects

Reveal on scroll (`data-reveal`), count-up numbers, progress bar and left rail (hidden near the footer), step rail, hero parallax (`.pz`), typed "next event" line, typed code card, circuit-board canvas (`#net`, `mb*`, ~290 lines), Three.js chip (r128, loaded from a CDN after idle, flat SVG chip fallback), flip ticket and certificate, marquee, reviews strip, carousel drag/keys, toast, mobile menu, lightbox, theme toggle, `prefers-reduced-motion` support (no pause button).

## Misleading or outdated copy to correct (listed so none is missed)

Header strip "Working prototype ... Data stays in this browser only"; footer "Prototype: data stays in this browser"; register panel sample note "Try a sample"; ticket text "(Sample QR, not scannable ...)" and the "Demo only: simulate check-in" button; feedback panel note about DEMO-003 and "simulate check-in"; certificates sample IDs and "(Sample QR, not scannable)"; Memories note "In this demo they are saved in this browser only"; admin gate "Demo passcode"; admin Overview and Settings notes; privacy "Public reviews show a first name only if you tick the box" and "This demo keeps everything in your own browser only"; Admin feedback text "shown on the home page as 'A student'"; "What members say / Real words from students..." lead.

## Known prototype issues (from PROJECT-STATUS.md) to resolve or carry

Unknown routes silently show Home; "Reset demo data" ignores IndexedDB; verify page masks placeholder names oddly; upcoming events accept check-in/feedback/certificates (demo bypass, removed); event pages use their own colours (kept on purpose); spacing not fully on a 4px grid (kept, CSS is preserved).
