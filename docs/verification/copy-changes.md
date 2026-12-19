# Copy changes (prototype to production)

Where the approved prototype's wording was only true for a browser-storage demo, it was replaced. Layout, classes and style are untouched. Placeholders that stand for facts the society must supply stay as `[...]`.

| Where | Prototype | Now | Why |
|---|---|---|---|
| Top strip (`partials/chrome.html`) | "Working prototype. ... then open Admin. Data stays in this browser only." | "Student events. Register for a seat, check in with your QR ticket, send feedback and collect a certificate anyone can verify." | data is on the server |
| Footer (`footer.html`) | "Prototype: data stays in this browser" | "Your details are used for society events only" | same |
| Registration | sample note "Try a sample: DEMO-003 ..." | removed | no sample data in production |
| Registration form | no consent box | one required checkbox "I agree that the society may use these details as described above and in the privacy notice." | the API requires `consent: true` |
| Find my ticket | "Enter the Student ID/ARN number and email you registered with" + "Find ticket" showing tickets | explains that a link is emailed; button "Email me a link"; always the same server message | a ticket must not be shown to whoever knows an ID and an email |
| Ticket card | "(Sample QR, not scannable ...)", "Demo only: simulate check-in at the door" button | real scannable QR from the API; no check-in button (staff scan at the door) | check-in is an organiser action |
| Ticket card | "You are registered" | adds the waitlist position and "We also email your ticket to you" | matches the outbox email |
| Feedback panel | note about DEMO-003 / "Simulate check-in" | "You need the Ticket ID from your ticket. Lost it? Use Find my ticket on the sign-up page." | no sample data |
| Feedback form | checkbox "Show my first name with my review" | removed | feedback is private, never shown publicly |
| Feedback side panel | "not listed on this page" | "It is private: it is never shown on this site" | accurate |
| Certificates | sample ID CERT-DEMO3 and sample login note; "(Sample QR, not scannable.)"; canvas QR | removed; real QR image; "Download PDF" link (signed, 10 minutes) with an explanation | real certificates |
| Certificates hint | "registered, checked in and sent feedback" | "... checked in at the event ..." | clarity |
| Memories | "In this demo they are saved in this browser only ..." | "Organisers sign in to upload. Photos and videos appear here for everyone once they are uploaded." | media is on the server |
| Memories empty/error states | "browser blocks local storage" | "Memories could not be loaded. Please check your connection and reload the page." | no local storage any more |
| Reviews lead (`reviews.html`) | "Real words from students who came, checked in and told us how it went." | "Quotes from students, shared with permission and approved by our organisers." | the strip shows approved testimonials only, never feedback; hidden when there are none |
| Privacy, "Who can see it" | "Public reviews show a first name only if you tick the box." | "Your feedback is private ... Anyone with a certificate ID ... sees only your first name and the initial of your last name." | matches the API |
| Privacy, "Your choices" | "This demo keeps everything in your own browser only." | "Your details are stored on our server, not in your browser. We only keep a theme preference ... in your browser." | accurate |
| Past events, latest recap | "[00] photos" | removed (shows "N checked in"); summary uses the event's About text, placeholder only when empty | no fake numbers |
| "Watch recap" | toast "The recap video would play here" | real link to the event's video URL (new tab) when it has one | real behaviour |
| Admin gate / Overview / Settings / admin feedback notes | demo passcode, demo notes | replaced by the admin overlay (owned by the admin work, not this file) | |

Unchanged on purpose: Our Team content and order (Main selected members, Elective members, Volunteers), `[RETENTION PERIOD]`, `[REASON]`, `[EMAIL]`, `[DATE]`, `[ABOUT THIS EVENT ...]`, `[ORGANISER NAME]`/`[ROLE]` on the certificate, `[VENUE]` demo values.
