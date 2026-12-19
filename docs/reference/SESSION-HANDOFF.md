# Session hand-off: society events website

Written for: whoever continues this work (you, or a new Claude session). Last updated 3 December 2026.
The build guide for the real site is `HANDOFF.md`. This file is the work log: where things stand and what to do next.

## 1. Goals

Build the main website for a student society:
- Students register for events. Several events can be open at once, each with its own registration opening time.
- Pages: Home, Register, Past events, Our society, Feedback, Certificates, Privacy, plus an Admin area opened from the menu.
- Registration form fields, exactly: Full name, Father's name, Email, Student ID/ARN number (placeholder `CS-12345`), Department (dropdown), Semester.
- Our society page has no membership signup. It shows the team, their posts and their part in events.
- Look: modern, animated, attractive. Violet `#7C3AED` and amber `#FFB81C` on deep indigo `#0A0A24` (latest request, replaced the earlier black/blue/crimson/gold). Constellation-dots background, 3D touch (3D hero, tilting cards, flipping ticket and certificate), ideas from the "Tech Society website mockup".
- Rule from you: do not edit your reference files. I never did.

## 2. Current state

- **Finished:** a working single-file prototype in the new palette. The whole student journey works in the browser: register, check in, feedback, certificate, verify. The Admin area works (passcode `admin2026`, demo only).
- **Tests on the final file:** 39 of 39 scripted end-to-end checks pass. Lighthouse mobile gives 100, 100, 100, 100. The 7 pages fit at phone width with no sideways scroll.
- **Published:** design canvas (version 14, 5 boards) and prototype artifact (version 6). Links are in section 3.
- **Not real yet:** it is a browser-only prototype. Data lives in your browser's `localStorage` (key `society_proto_v2`). Opening-time checks, seats and waitlist, QR tickets, PDF certificates, emails and organiser login all need a server and database.
- **Not tested:** real phones, Safari, Firefox, a screen reader, real email, scanning a real QR code, many people registering at once.
- **Waiting on your answers:** why father's name is collected, the real department list, the semester range, how long to keep student details, the time zone. All the `[SQUARE BRACKET]` text is placeholder and must be replaced with real society facts.

## 3. Active files

Project folder `c:\Users\DELL\OneDrive\Desktop\saad things\our society website`:

| File | What it is |
|---|---|
| `index.html` | The final prototype, about 130 KB, one file. Double-click to open. Edit this one if you continue by hand. |
| `HANDOFF.md` | Build guide for the real site: pages, form rules, real-vs-demo table, recommended stack, data model, server rules, security checklist, test cases, placeholder list. |
| `SESSION-HANDOFF.md` | This file. |

Working copies from this session. They sit in a temporary folder that Windows may clear, so do not rely on them: `C:\Users\DELL\AppData\Local\Temp\claude\4173d42e6665f18a\e736b0c9-1d0a-46e1-a69b-09e441a01e81\scratchpad\`
- `animation\index.html`: the source the final `index.html` was built from (script embedded). `animation\index.before-palette.html` is the copy from before the colour change.
- `tools\app.js`: the script on its own. `tools\*.py`: one-time edit scripts, not needed again.
- `design\project\`: the 5 design pages (`Main`, `Event`, `Certificates`, `Society`, `Admin` as `.dc.html`) and `canvas.json`.

Online:
- Design canvas: https://claude.ai/artifact/NasxHTk897Sy5GLd3TdMZQ (private until you share it)
- Prototype: https://claude.ai/artifact/6FnzmuRVQPwjb7QBHhUMnH (anyone with the link)

Memory note for future sessions: `C:\Users\DELL\.claude\projects\c--Users-DELL-OneDrive-Desktop-saad-things-our-society-website\memory\society-events-site.md`.

## 4. Changes made (in order)

1. Researched references and gave ideas with links only, as asked. You picked four designs and I combined them.
2. Built the design canvas with five boards, then added the Our society, Admin, Registration, Feedback and Certificates pages and a Past events page.
3. Applied your first colour scheme and the constellation-dots background from your "Tech Visionary" reference.
4. Built the working prototype: hash routing (`#home #register #past-events #society #feedback #certificates #privacy`), Admin as an overlay dialog, 3D hero with Three.js (pinned version, integrity-checked, falls back to a flat hero).
5. Tested end to end with scripts, independent browser QA, code review and security review. Fixed everything found: certificate name clipping, comment overflow, orphaned records, focus trap, CSV formula injection, hidden accessibility notes, delete timers, waitlist order, unclear form errors, layout slips.
6. Hardened it: escaped all text, cleaned input, random long ticket and certificate IDs, feedback and certificate need Student ID plus ticket, stored data is checked on load, starter Content Security Policy.
7. Latest request: recoloured to violet and amber on deep indigo and added the mockup ideas (lit cursor grid, card spotlight, progress rail, typed next-event line, day numerals with seat bars, history timeline, wins list, reviews strip, outlined footer word, Big Shoulders Display and JetBrains Mono). Rebuilt `index.html`, re-ran the tests, republished both artifacts, updated `HANDOFF.md` and the memory note, deleted test leftovers, stopped the test server.

## 5. What failed, and why

| What failed | Why | Fix |
|---|---|---|
| Dribbble pages would not load | The site showed a human check (HTTP 202) | You solved the check in the shared browser, then I read the pages |
| Design canvas publish refused | The editor had re-saved some files, so my copy was out of date | Read the live file, re-applied my edits, republished |
| A shell script broke on quoting | Heredoc quotes clashed | Wrote scripts as files instead |
| 3D hero never started | The scene `div` had no `id="scene"` | Added the id. Also softened the harsh lighting |
| `file:` pages blocked in the test browser | Browser policy | Served a copy over a local web server |
| Old page kept showing | Browser cache | Added `?v=N` to the test address |
| Sideways scroll on phones | Orbit ring, giant faint word, gallery and table text were wider than the screen | Media rules, scaled font, positioned wrappers |
| Two-step delete misbehaved | One shared timer for all buttons | Each button has its own timer |
| New progress rail looked broken | Its CSS class `.rail` clashed with the existing steps rail | Renamed to `.prog` |
| Three of my own test checks failed | Test mistakes (crash on a missing key, ticket ID read twice, wrong expected length 24 vs 23), not site bugs | Fixed the tests. The site was right |
| Edits and deletes were refused at first | The project's gate hook wants facts stated before the first edit, create or delete | State the facts, then repeat the same call |

Nothing known is still broken in the prototype.

## 6. Next steps

1. **You:** open `index.html`, click through every page, and say what to change. Answer the five open questions in section 2.
2. **Replace placeholders:** search `index.html` for `[`. The list is in `HANDOFF.md` section 11. Sample events, students and certificates are in the `seed()` function at the bottom of the script.
3. **Decide the build route.** Recommended: Next.js with TypeScript on Vercel, a Postgres database, a ready-made organiser login, an email service. Details and build order are in `HANDOFF.md` sections 7 and 8.
4. **Build the server rules first** (they are the real risk): opening and closing on the server clock, one seat claim per step, waitlist in join order, one registration per Student ID per event, check-in by an organiser scanning a secret QR.
5. **Turn the test cases in `HANDOFF.md` section 10 into automated tests.**
6. **Still untested:** try it on real phones, in Safari and Firefox, with a screen reader, and load-test a rush of registrations once a server exists.
7. If the temporary working folder is gone, edit `index.html` in the project folder directly. Nothing else is needed.
