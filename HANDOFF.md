# Society Events Website: hand-off

Written for: the society organiser, and whoever builds the real site.

## 1. What is in this folder

| File | What it is |
|---|---|
| `index.html` | The final working prototype. One file. Double-click it to open it in a browser. |
| `HANDOFF.md` | This guide. |

Links to the same prototype and the design canvas (private until you share them):
- Prototype: https://claude.ai/artifact/6FnzmuRVQPwjb7QBHhUMnH
- Design canvas (5 pages as drawings): https://claude.ai/artifact/NasxHTk897Sy5GLd3TdMZQ

How to use the prototype:
- **Admin:** press the Admin tab. Demo passcode: `admin2026`. Settings has "Reset demo data".
- **Samples to try:**
  - Student `DEMO-003`, ticket `TKT-DEMO3`, event [PAST EVENT 1]: checked in, no feedback yet.
  - Student `DEMO-004`, ticket `TKT-DEMO4`, event [PAST EVENT 2]: has a certificate.
  - Certificate ID `CERT-DEMO3` verifies as valid.
  - [EVENT NAME 4] is full, so the next person joins the waitlist.
  - [EVENT NAME 2] opens about 3 hours after you first open the page.
- **Data:** everything you type is saved in your own browser only (key `society_proto_v2`). Nobody else sees it.
- **Internet needed for:** the fonts and the 3D hero (both load from the web). Without them the page still works with a flat hero and system fonts.

## 2. The pages

One page is shown at a time, chosen by the address ending (`#home`, `#register`, and so on).

| Page | Address | What it does |
|---|---|---|
| Home | `#home` | 3D hero, live countdown, upcoming events (filter: all, open now, opens soon, full), how it works |
| Register | `#register` | Event picker with seats and opening time, the form, on-screen ticket you can flip to a QR, Find my ticket |
| Past events | `#past-events` | Featured recap, filters, six events, photo wall |
| Our society | `#society` | Mission, vision, team and each post's part in events, who does what, FAQ, contact |
| Feedback | `#feedback` | Needs Student ID and Ticket ID, only after check-in. Stars, comment, optional first name |
| Certificates | `#certificates` | Show your certificate (flips to a QR and ID), verify any certificate by ID |
| Privacy | `#privacy` | What is collected, why, who sees it, how long it is kept |
| Admin | button in the menu | Overview, Events, Registrations (with door check-in), Feedback, Certificates, Settings |

The student journey: **register, attend (check in), feedback, certificate.** Certificates only unlock after check-in and feedback.

## 3. Registration form fields (as you asked)

Full name, Father's name, Email, Student ID/ARN number (example `CS-12345`), Department (dropdown), Semester. Also optional accessibility needs, optional photo permission, and a required consent box.

Rules in the prototype: names use letters only; Student ID is 3 to 20 letters, numbers or dashes; semester 1 to 12; one registration per Student ID per event (case, spaces and look-alike dashes are ignored).

## 4. What is real in the prototype and what is a stand-in

| Part | In the prototype | In the real site |
|---|---|---|
| Opening and closing times | Checked in the visitor's browser | **Must be checked on the server clock**, inside the same step that saves the registration |
| Seats and waitlist | Counted in the browser | Atomic seat claim in the database, waitlist in the order people joined, move up when a seat frees |
| Check-in | A "Demo only" button on the ticket | Organisers scan a secret QR token. Remove the self check-in button |
| QR codes | A look-alike picture, not scannable | A real QR code holding a secret token |
| Certificates | Drawn in the browser, can be forged | Made on the server as a PDF, with an unguessable ID and a verify page |
| Admin login | A passcode kept in the page | Real organiser login, roles, audit log |
| Emails | None | Ticket, reminders, waitlist promotion |
| Data | Browser storage | A database |

## 5. Decisions already made

- **Colours (violet and amber on deep indigo, as you asked):** deep indigo base `#0A0A24`, cards `#14123A` and `#1D1A52`, violet `#7C3AED` for fills (always with white text), light violet `#B79CFF` for large text, amber `#FFB81C` for the main buttons (dark text on it), thin lines and badges, light amber `#FFD166`, text `#F2F0FF`, muted text `#B9B6DC`, error `#FF6B81`. All are variables at the top of the style block (`--bg --surface --surface2 --violet --violet-lt --amber --amber-lt --text --muted`), so changing one changes the whole site.
- **Fonts:** Unbounded for headlines, Big Shoulders Display for big day numbers and the footer word, Inter for text, JetBrains Mono for small labels, Playfair Display italic for certificate names.
- **Ideas taken from your "Tech Society website mockup" (that file was not changed):** grid that lights up around the cursor, spotlight on each card that follows the mouse, progress rail on the left with a dot per section, typed "next event" line in the hero, big day number and seat bar on every event row, history timeline with years, wins list with medal circles, scrolling reviews strip, huge outlined society name in the footer.
- **Motion:** network-of-dots background, scroll reveals, count-up numbers, draggable event row, tilting cards, flipping ticket and certificate, 3D hero. "Pause motion" stops everything. Reduced-motion devices get no animation.
- **3D:** loads after the page is usable, from a pinned library file that the browser verifies. Falls back to a flat hero on data-saver, old devices or a lost graphics context.
- **No membership signup** on the society page. It shows the team, their posts and their part in events.

## 6. Questions only you can answer

1. Society name, college name, founded year, email and social handles (replace every placeholder, see section 11).
2. **Why is father's name collected?** Write the reason in the form note and the privacy page, or drop the field.
3. The real list of departments, and whether semesters go up to 12.
4. How long are student details kept after an event? (`[RETENTION PERIOD]` on the privacy page.)
5. Time zone for event times.
6. How many events open at the same moment, and roughly how many students? This decides how much protection against a registration rush the real site needs.
7. Who may see student details: only the event's organisers, or all organisers?
8. Do students sign in with a college email, or just use Student ID plus a ticket?

## 7. Recommended way to build the real site

These are recommendations, not decisions. Check current versions and docs before you install anything.

- **Site:** Next.js with TypeScript, hosted on Vercel.
- **Database:** Postgres (for example through the Vercel Marketplace), with an ORM such as Drizzle or Prisma.
- **Organiser login:** a ready-made auth service with roles (admin, event organiser, check-in volunteer).
- **Student identity:** college email magic link, or Student ID plus the secret ticket as in the prototype.
- **Email:** a transactional email service for tickets and reminders.
- **QR:** a QR code library to make codes, and a camera scanner page for organisers.
- **Certificates:** make the PDF on the server. Keep the verify page public and showing only a shortened name.
- **Rush protection:** rate limiting and a bot check on the register and lookup endpoints.
- **3D and fonts:** bundle Three.js and the fonts into the site instead of loading them from other websites.

### Data (one table each)

- **events:** name, category, venue, starts_at, registration_opens_at, registration_closes_at (all stored as UTC with the event time zone), capacity, video link.
- **registrations:** event, normalised Student ID, name, father's name, email, department, semester, accessibility needs, photo consent, status (seated, waitlist, cancelled), join order, hashed ticket secret, checked_in_at. **Unique on (event, Student ID).**
- **feedback:** one per registration, rating 1 to 5, comment, show-first-name flag.
- **certificates:** one per registration, random verify ID (at least 128 bits), issued_at, revoked_at.
- **organisers** and an **audit log** of who changed times, exported lists or cancelled certificates.

### Rules the server must enforce

1. Registration opens and closes on the **server clock**. The countdown on screen is only a display.
2. Duplicate check by a database unique rule, plus an idempotency key on submit, so a double click or a rush cannot register twice.
3. Seat claim in one atomic step: take a seat only while seats are free, otherwise add to the waitlist in the same step.
4. When a registration is cancelled, the first person on the waitlist moves up and is emailed.
5. Lowering capacity never removes anyone.
6. Check-in only by an organiser scanning the secret token or searching by Student ID.
7. Feedback and certificate need the matching secret ticket, a check-in and a seated (not waitlisted) registration.
8. Deleting a registration or event removes its feedback and certificates. Prefer soft delete in the real database.

### Build order

1. Move the pages into components, keep the design variables, keep the 7 pages.
2. Database, organiser login, event create and edit (with validation: opens before closes, closes before the event).
3. Registration with all server rules and the emailed ticket with a real QR.
4. Organiser check-in: scan page, manual search, live count, offline fallback.
5. Feedback, PDF certificates, verify page, bulk issue.
6. Hardening: roles, rate limits, bot check, CSP, audit log, retention job, privacy page final text.
7. Polish and tests: the checks in section 10 become automated tests.

## 8. Security checklist for the real build

Taken from the independent security review of the prototype.

- Never log in students with Student ID alone. Use the secret ticket or a college sign-in.
- Hash organiser passwords properly, require two-step sign-in, use secure cookies and CSRF protection.
- Normalise Student IDs (case, spaces, look-alike dashes) before the unique check. Limit lengths. Allow-list the department and semester values.
- Escape all text everywhere it is shown. The prototype does this already (`esc()`), keep the habit.
- CSV export: prefix cells starting with `=`, `+`, `-` or `@` with a quote. Limit who can export. Log every export.
- Certificate IDs and tickets must be random and long. Verify page shows a shortened name or only "valid".
- Treat accessibility needs as sensitive: separate permission, short retention.
- Add a Content Security Policy and other security headers. The standalone prototype has a starter policy in a meta tag.
- Rate limit the ticket lookup and certificate verify, and answer them the same way whether or not a record exists.
- Delete data on a schedule and on request. Photo permission must really control whether a photo is shown.

## 9. How it was tested

On the final code (re-run after the violet and amber change), 3 December 2026:
- **Re-run after the palette change:** the scripted end-to-end run (39 checks) passed again, and Lighthouse on the final `index.html` gave 100, 100, 100 and 100 (mobile). The earlier, wider test round below was done on the previous colours with the same logic.
- **Scripted end-to-end run in a real browser:** 50+ checks. Every field-by-field validation, duplicate and look-alike-ID detection, waitlist, opening-time block, feedback gating, certificate gating and verify, long names on certificates, long comments, admin door check-in, two-step deletes, cascading deletes, empty-name and bad-time refusal, back and forward routing, a broken address hash. All passed.
- **Independent browser QA:** 10 problems reported (certificate name clipping, comment overflow, orphaned records, focus trap, CSV formulas, hidden accessibility notes, delete timers, waitlist, unclear form errors, small layout issues). All fixed and re-tested.
- **Independent code review (15 findings) and security review:** front-end issues fixed. The rest are listed in sections 4 and 8 because they need a server.
- **Lighthouse (mobile):** Accessibility 100, Best Practices 100, SEO 100. Desktop: 100, 100, 100 and 99 for the AI-agent check.
- **Phone width (400px):** all 7 pages fit with no sideways scroll.

**Not tested:** real phones, Safari and Firefox, a screen reader, a performance trace, real email, scanning a real QR code, a registration rush with many people at once.

## 10. Test cases to turn into automated tests

1. Register with each field empty, bad email, bad Student ID, semester 0 and 13, consent unticked.
2. Register twice with `CS-12345`, ` cs-12345 ` and a Student ID with a look-alike dash: one wins.
3. 100 people register for 60 seats at the same second: exactly 60 seated, the rest waitlisted, no duplicates.
4. Registration before the opening time and after the closing time is refused by the server even if the browser clock is changed.
5. Remove a seated student: the first waitlisted student moves up and gets an email.
6. Feedback and certificate refused for: wrong ticket, not checked in, waitlisted, feedback already sent.
7. Names with `<script>`, 600 unbroken letters, and emoji do not break any page, the CSV or the certificate.
8. Verify: valid, unknown ID, cancelled, event deleted.
9. Organiser roles: a volunteer cannot export or see accessibility needs.
10. Keyboard only: register, flip the ticket, use the Admin without a mouse.

## 11. Placeholders to replace

Search `index.html` for `[` to find them all. The main ones:

`[SOCIETY]` and `[SOCIETY NAME]`, `[EMAIL]`, `[@INSTAGRAM]`, `[@LINKEDIN]`, `[YEAR]`, `[DATE]`, `[VENUE]`, `[DEPARTMENT 1]` to `[DEPARTMENT 3]`, `[FULL NAME]`, `[POST]` and `[ROLE]` (team), `[ORGANISER NAME]` (certificate), `[REASON]` (why each detail is collected), `[RETENTION PERIOD]`, `[MONTHS]`, plus sample event names (`[EVENT NAME 1]` to `[EVENT NAME 4]`, `[PAST EVENT 1]` to `[PAST EVENT 6]`), sample students, photo slots (`[PHOTO 1]` to `[PHOTO 8]`), sponsor and document slots, and sentences in square brackets such as the mission, vision, timeline and FAQ answers.

Sample events, students and certificates live in the `seed()` function in the script at the bottom of `index.html`. Replace them with your real first event, or delete them in Admin.
