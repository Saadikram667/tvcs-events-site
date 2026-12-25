/** Pure helpers for the admin overlay. No imports and erasable syntax only, so `node --test` can run them (tests/unit). */

const pad = (n: number): string => String(n).padStart(2, '0');

/** "YYYY-MM-DDTHH:mm" wall-clock time of an instant in an IANA zone (what <input type=datetime-local> holds). */
export function wallTime(instant: Date | string, timeZone: string): string {
  const d = typeof instant === 'string' ? new Date(instant) : instant;
  if (Number.isNaN(d.getTime())) return '';
  let parts: Intl.DateTimeFormatPart[];
  try {
    parts = new Intl.DateTimeFormat('en-CA', {
      timeZone, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
    }).formatToParts(d);
  } catch {
    parts = new Intl.DateTimeFormat('en-CA', {
      timeZone: 'UTC', hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
    }).formatToParts(d);
  }
  const g = (t: string): string => parts.find((p) => p.type === t)?.value ?? '00';
  return `${g('year')}-${g('month')}-${g('day')}T${g('hour')}:${g('minute')}`;
}

export const EVENT_TIME_ERROR = 'Opening must come before closing, and closing before the event date.';

/** Mirrors the server: opens < closes <= starts. Values are datetime-local strings (same format, so string order is time order). */
export function validateEventTimes(opens: string, closes: string, starts: string): string | null {
  if (!opens || !closes || !starts) return 'Fill in all three dates and times.';
  return opens < closes && closes <= starts ? null : EVENT_TIME_ERROR;
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1048576) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1048576).toFixed(1)} MB`;
}

/** File name from a Content-Disposition header; falls back when absent or unsafe. */
export function filenameFromDisposition(header: string | null, fallback: string): string {
  const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(header ?? '');
  const raw = m?.[1] ? m[1].trim() : '';
  const name = raw.replace(/[\\/:*?"<>|\u0000-\u001f]/g, '_');
  return name && name !== '.' && name !== '..' ? name : fallback;
}

export interface RegRow {
  status: string;
  checked_in_at: string | null;
  feedback_sent: boolean;
  certificate_id: string | null;
}

/** Registrations that would get a certificate under the event's policy (the server stays the authority). */
export function countEligible(rows: RegRow[], requiresCheckin: boolean, requiresFeedback: boolean): number {
  return rows.filter(
    (r) => r.status === 'confirmed' && !r.certificate_id && (!requiresCheckin || !!r.checked_in_at) && (!requiresFeedback || r.feedback_sent),
  ).length;
}

/** The certificate feedback rule only applies while feedback itself is on (server: requires_feedback and feedback_enabled). */
export function feedbackRequired(ev: { requires_feedback: boolean; feedback_enabled: boolean }): boolean {
  return ev.requires_feedback && ev.feedback_enabled;
}

/** Manual attendance needs an email when feedback or certificates use it to confirm the student. */
export function emailRequired(ev: { feedback_enabled: boolean; certificates_enabled: boolean }): boolean {
  return ev.feedback_enabled || ev.certificates_enabled;
}

const STATE_LABEL: Record<string, string> = { open: 'Open', full: 'Full (waitlist open)', sold: 'Full (waitlist full)', soon: 'Opens soon', closed: 'Closed', off: 'No online registration' };
export const stateLabel = (state: string): string => STATE_LABEL[state] ?? state;

interface Dated { starts_at: string }

/** Events that have not started yet, soonest first. */
export function upcomingEvents<T extends Dated>(events: T[], now: Date, limit = 5): T[] {
  const t = now.getTime();
  return events.filter((e) => new Date(e.starts_at).getTime() > t).sort((a, b) => new Date(a.starts_at).getTime() - new Date(b.starts_at).getTime()).slice(0, limit);
}

/** Event to open the door check-in for: the earliest one that started less than a day ago or is still ahead. */
export function nextCheckinEvent<T extends Dated>(events: T[], now: Date): T | null {
  const from = now.getTime() - 86400000;
  const ok = events.filter((e) => new Date(e.starts_at).getTime() > from).sort((a, b) => new Date(a.starts_at).getTime() - new Date(b.starts_at).getTime());
  return ok[0] ?? null;
}

/** "Department · Sem" cell; walk-ins have neither. */
export function deptSemester(department: string, semester: number | null | undefined): string {
  return `${department || '-'} · ${semester ?? '-'}`;
}

/** Message for an API error that carries per-field problems: the field messages, once each. */
export function fieldProblems(message: string, fields?: Record<string, string>): string {
  const all = fields ? Object.values(fields) : [];
  return all.length ? Array.from(new Set(all)).join(' ') : message;
}

export function plural(n: number, one: string, many: string = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** Quote for a testimonial: collapse whitespace and cut to the server limit (300) on a word boundary. */
export function testimonialQuote(comment: string, max = 300): string {
  const t = comment.replace(/\s+/g, ' ').trim();
  if (t.length <= max) return t;
  const cut = t.slice(0, max - 1);
  const sp = cut.lastIndexOf(' ');
  return `${(sp > max * 0.6 ? cut.slice(0, sp) : cut).trimEnd()}…`;
}

/** Default values for a brand-new event, as wall-clock strings in the society zone. */
export function newEventTimes(now: Date, timeZone: string): { opens: string; closes: string; starts: string } {
  const day = 86400000;
  return {
    opens: wallTime(now, timeZone),
    closes: wallTime(new Date(now.getTime() + 13 * day), timeZone),
    starts: wallTime(new Date(now.getTime() + 14 * day), timeZone),
  };
}

export { pad };
