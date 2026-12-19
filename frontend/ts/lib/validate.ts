/** Client-side input rules. They mirror events/services.py; the server stays the authority. */
// eslint-disable-next-line no-control-regex
const BIDI = /[\u0000-\u001F\u007F\u200B-\u200F\u202A-\u202E\u2060-\u2064\u2066-\u2069\uFEFF]/g;
export function clean(s: unknown, max: number): string {
  return String(s == null ? '' : s).normalize('NFKC').replace(/[\t\n\r]+/g, ' ').replace(BIDI, '').replace(/\s+/g, ' ').trim().slice(0, max);
}
export function normId(s: unknown, max: number): string {
  return String(s == null ? '' : s).normalize('NFKC').replace(BIDI, '').replace(/\s/g, '').replace(/[\u2010-\u2015\u2212]/g, '-').toUpperCase().slice(0, max);
}
export const normSid = (s: unknown): string => normId(s, 64); // dashes are dropped by the server, so the 20-character limit applies after them
export const SID_RE = /^[A-Z0-9]{3,20}$/; // tested on the ID with its dashes removed
export const NAME_RE = /^[\p{L}\p{M}][\p{L}\p{M} .'’-]{1,79}$/u;
// Same rule as MAIL_RE in events/services.py: starts with a letter or digit, a dotted domain, a TLD of 2+ letters.
export const MAIL_RE = /^(?=[^@]{1,64}@)[\p{L}\p{N}][\p{L}\p{N}_.%+'-]*@(?:[\p{L}\p{N}](?:[\p{L}\p{N}_-]*[\p{L}\p{N}])?\.)+\p{L}{2,}$/u;
