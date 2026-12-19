/** Pure helpers for the media, ideas and site-settings tabs. No imports and erasable syntax only, so `node --test` can run them (tests/unit). */

// ------------------------------------------------------------------ focal point (object-position percentages)
export function clampFocus(v: number | string): number {
  const n = typeof v === 'string' ? (v.trim() === '' ? NaN : Number(v)) : v;
  return Number.isFinite(n) ? Math.min(100, Math.max(0, Math.round(n))) : 50;
}

/** Pointer position inside a rectangle as whole percentages (a zero-size rectangle gives the centre). */
export function focusFromPoint(clientX: number, clientY: number, r: { left: number; top: number; width: number; height: number }): { x: number; y: number } {
  if (r.width <= 0 || r.height <= 0) return { x: 50, y: 50 };
  return { x: clampFocus(((clientX - r.left) / r.width) * 100), y: clampFocus(((clientY - r.top) / r.height) * 100) };
}

/** Arrow-key handling for the picker: 1 point per press, 10 with Shift. Null for any other key. */
export function stepFocus(x: number, y: number, key: string, shift = false): { x: number; y: number } | null {
  const d = shift ? 10 : 1;
  if (key === 'ArrowLeft') return { x: clampFocus(x - d), y };
  if (key === 'ArrowRight') return { x: clampFocus(x + d), y };
  if (key === 'ArrowUp') return { x, y: clampFocus(y - d) };
  if (key === 'ArrowDown') return { x, y: clampFocus(y + d) };
  if (key === 'Home') return { x: 50, y: 50 };
  return null;
}

export const objectPosition = (x: number, y: number): string => `${clampFocus(x)}% ${clampFocus(y)}%`;

// ------------------------------------------------------------------ links (same rules as the server's /site/ contacts)
/** '' when the value is fine (empty is fine: it hides the entry), otherwise the message to show. */
export function validateEmail(v: string): string {
  const s = v.trim();
  return !s || /^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]{2,}$/.test(s) ? '' : 'Enter an email address like name@example.com.';
}
export function validateInstagram(v: string): string {
  const s = v.trim();
  return !s || /^@[A-Za-z0-9._]{1,30}$/.test(s) || /^https:\/\/(www\.)?instagram\.com\/\S+$/i.test(s)
    ? '' : 'Use @name or a link that starts with https://instagram.com/.';
}
export function validateLinkedin(v: string): string {
  const s = v.trim();
  return !s || /^https:\/\/([a-z]{2,3}\.)?(www\.)?linkedin\.com\/\S+$/i.test(s) ? '' : 'Use a link that starts with https://linkedin.com/.';
}
export function validateHttpsUrl(v: string): string {
  const s = v.trim();
  return !s || /^https:\/\/[^\s/$.?#][^\s]*$/i.test(s) ? '' : 'Use a link that starts with https://.';
}

/** A value that is empty or still a [bracketed] placeholder is hidden on the public site. */
export const isPlaceholder = (v: string): boolean => {
  const s = v.trim();
  return s === '' || /^\[.*\]$/.test(s);
};

export interface ContactPreview { label: string; href?: string }
export type ContactKind = 'email' | 'instagram' | 'linkedin' | 'place';

/** What the public footer will show for a value: null when it is hidden (empty, placeholder or invalid). */
export function contactPreview(kind: ContactKind, value: string): ContactPreview | null {
  const s = value.trim();
  if (isPlaceholder(s)) return null;
  if (kind === 'place') return { label: s };
  if (kind === 'email') return validateEmail(s) ? null : { label: s, href: `mailto:${s}` };
  if (kind === 'instagram') {
    if (validateInstagram(s)) return null;
    return s.startsWith('@') ? { label: s, href: `https://www.instagram.com/${s.slice(1)}/` } : { label: 'Instagram', href: s };
  }
  return validateLinkedin(s) ? null : { label: 'LinkedIn', href: s };
}

// ------------------------------------------------------------------ ideas
export const IDEA_STATUSES = ['new', 'review', 'planned', 'archived'] as const;
export type IdeaStatus = (typeof IDEA_STATUSES)[number];
const IDEA_LABEL: Record<IdeaStatus, string> = { new: 'New', review: 'Under Review', planned: 'Planned', archived: 'Archived' };
export const ideaStatusLabel = (s: string): string => (s in IDEA_LABEL ? IDEA_LABEL[s as IdeaStatus] : s);
