/** Pure check-in helpers. No imports and erasable syntax only, so `node --test` can run them (tests/unit). */

/** The ticket token from scanned or typed text (QR encodes exactly TKT-XXXX-XXXX-XXXX-XXXX-XXXX), or null. */
export function extractToken(text: string): string | null {
  const m = /TKT[-\s]?((?:[A-Z0-9]{4}[-\s]?){4}[A-Z0-9]{4})/i.exec(text.trim());
  if (!m?.[1]) return null;
  const body = m[1].replace(/[^A-Za-z0-9]/g, '').toUpperCase();
  return `TKT-${body.match(/.{4}/g)!.join('-')}`;
}

/** True when a scan should be sent: not the same code again within `windowMs`, and nothing in flight. */
export function shouldProcess(last: { text: string; at: number } | null, text: string, now: number, busy: boolean, windowMs = 4000): boolean {
  if (busy) return false;
  return !(last && last.text === text && now - last.at < windowMs);
}

export type Tone = 'good' | 'warn' | 'bad';
export interface Outcome { tone: Tone; title: string; detail: string }

interface CheckInOk { already_checked_in: boolean; registration: { full_name: string; student_id: string; status: string; checked_in_at: string | null; event: { id: number; name: string } } }

export function describeSuccess(r: CheckInOk, timeText: string): Outcome {
  const who = `${r.registration.full_name} (${r.registration.student_id})`;
  return r.already_checked_in
    ? { tone: 'warn', title: 'Already checked in', detail: `${who} was checked in at ${timeText}. Nothing changed.` }
    : { tone: 'good', title: 'Checked in', detail: `${who} is confirmed. Checked in at ${timeText}.` };
}

/** Message for an API error code from POST /staff/check-in/ (docs/API.md). `timeText` formats opens_at / closed_at. */
export function describeError(code: string, serverMessage: string, timeText = ''): Outcome {
  switch (code) {
    case 'wrong_event': return { tone: 'bad', title: 'Wrong event', detail: 'This ticket belongs to a different event. Nobody was checked in.' };
    case 'check_in_not_open': return { tone: 'warn', title: 'Check-in is not open yet', detail: timeText ? `Check-in opens ${timeText}.` : serverMessage };
    case 'check_in_closed': return { tone: 'bad', title: 'Check-in has closed', detail: timeText ? `Check-in closed ${timeText}.` : serverMessage };
    case 'waitlisted': return { tone: 'warn', title: 'On the waitlist', detail: 'This student has no seat yet, so they cannot be checked in.' };
    case 'ticket_cancelled': return { tone: 'bad', title: 'Registration cancelled', detail: 'This registration was cancelled.' };
    case 'ticket_not_found': return { tone: 'bad', title: 'Unknown ticket', detail: 'No registration matches this ticket. Try the Student ID instead.' };
    case 'not_registered': return { tone: 'bad', title: 'Not registered', detail: 'No registration with that Student ID for this event.' };
    case 'not_authenticated': return { tone: 'bad', title: 'Signed out', detail: 'Your session ended. Reload the page and sign in again.' };
    case 'two_factor_required': return { tone: 'bad', title: 'Two-step sign-in needed', detail: 'Finish two-step sign-in, then reload this page.' };
    case 'forbidden': return { tone: 'bad', title: 'Not allowed', detail: 'Your role cannot check students in.' };
    case 'rate_limited': return { tone: 'warn', title: 'Slow down', detail: 'Too many attempts. Wait a moment and try again.' };
    case 'network': return { tone: 'warn', title: 'No connection', detail: 'Could not reach the server. The student was not checked in. Try again.' };
    default: return { tone: 'bad', title: 'Could not check in', detail: serverMessage || 'Something went wrong. Try again.' };
  }
}
