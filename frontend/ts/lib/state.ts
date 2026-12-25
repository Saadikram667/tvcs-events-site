/**
 * Server data: events (with the server clock offset), meta (departments), polling.
 * Countdowns use `now()` = browser clock corrected by `server_now` from the last response.
 * Nothing here is stored in the browser.
 */
import { get } from '../api/client';

export interface ApiEvent {
  id: number; name: string; category: string; venue: string; starts_at: string;
  registration_opens_at: string; registration_closes_at: string; registration_cutoff: string;
  capacity: number; seats_taken: number; seats_left: number; waitlist_count: number; waitlist_capacity: number; state: string; is_past: boolean;
  theme: number; about: string; video_url: string; has_video: boolean; checked_in_count: number;
  registration_enabled?: boolean; feedback_enabled?: boolean; certificates_enabled?: boolean;
  cover?: { url: string; focus_x: number; focus_y: number } | null;
}
/** Event cover image with its focal point (0-100 each), used as CSS object-position. */
export interface Cover { url: string; fx: number; fy: number }
/** The prototype's event shape (times in ms) so the render code stays the same. */
export interface Ev {
  id: number; name: string; cat: string; date: number; o: number; c: number; cap: number; venue: string;
  video: boolean; videoUrl: string; theme: number; about: string; taken: number; attended: number;
  /** Students on the waitlist, and how many it takes (set per event in Admin; 0: no waitlist). */
  wait: number; wcap: number;
  /** The three per-event switches (default true). regOn=false: attendance is recorded by staff, no public form. */
  regOn: boolean; fbOn: boolean; certOn: boolean;
  cover: Cover | null;
}
/** full: no open seat but the waitlist has room. sold: the waitlist is full too, nobody else can register. */
export type StKind = 'soon' | 'open' | 'full' | 'sold' | 'closed' | 'off';
export interface St { k: StKind; t: string }

let events: Ev[] = [];
let offset = 0;
let version = 0;
let signature = '';
export const status = { loaded: false, failed: false };
let departments: string[] = [];

export const now = (): number => Date.now() + offset;
export const allEvents = (): Ev[] => events;
export const getEv = (id: unknown): Ev | undefined => events.find((e) => e.id === Number(id));
export const upcoming = (): Ev[] => events.filter((e) => e.date > now()).sort((a, b) => a.date - b.date);
export const past = (): Ev[] => events.filter((e) => e.date <= now()).sort((a, b) => b.date - a.date);
export const getDepartments = (): string[] => departments;

import { dur } from './format';
/** Seats a new registration can have: one is held for each waiting student (same rule as open_seats on the server). */
export const openSeats = (e: Ev): number => Math.max(0, e.cap - e.taken - e.wait);
/** Registration closes at the earlier of "closes" and the event start. */
export function st(e: Ev): St {
  const n = now(), cut = Math.min(e.c, e.date);
  if (!e.regOn) return { k: 'off', t: 'No online registration' };
  if (n < e.o) return { k: 'soon', t: 'Opens in ' + dur(e.o - n) };
  if (n > cut) return { k: 'closed', t: 'Registration closed' };
  if (!openSeats(e)) {
    const w = e.wcap - e.wait;
    return w > 0 ? { k: 'full', t: 'Full, waitlist open (' + w + (w === 1 ? ' place' : ' places') + ' left)' } : { k: 'sold', t: 'Full, registration closed' };
  }
  return { k: 'open', t: 'Open, closes in ' + dur(cut - n) };
}

function conv(a: ApiEvent): Ev {
  return {
    id: Number(a.id), name: String(a.name), cat: String(a.category), date: Date.parse(a.starts_at),
    o: Date.parse(a.registration_opens_at), c: Date.parse(a.registration_closes_at),
    cap: Math.max(1, Number(a.capacity) || 1), venue: String(a.venue), video: !!a.has_video, videoUrl: String(a.video_url || ''),
    theme: Number.isInteger(a.theme) ? a.theme : -1, about: String(a.about || ''),
    taken: Number(a.seats_taken) || 0, wait: Number(a.waitlist_count) || 0, wcap: Number(a.waitlist_capacity) || 0, attended: Number(a.checked_in_count) || 0,
    regOn: a.registration_enabled !== false, fbOn: a.feedback_enabled !== false, certOn: a.certificates_enabled !== false,
    cover: a.cover && typeof a.cover.url === 'string' && a.cover.url
      ? { url: a.cover.url, fx: Math.min(100, Math.max(0, Number(a.cover.focus_x) || 50)), fy: Math.min(100, Math.max(0, Number(a.cover.focus_y) || 50)) }
      : null,
  };
}

// ---- listeners
const layoutL: Array<() => void> = [], tickL: Array<() => void> = [];
/** Called when the event list, its seat counts or any event's state kind changed (re-render lists). */
export const onLayout = (fn: () => void): void => { layoutL.push(fn); };
/** Called every second while the tab is visible (countdown text). */
export const onTick = (fn: () => void): void => { tickL.push(fn); };

let lastKey = '';
export function tick(force = false): void {
  if (document.hidden && !force) return;
  const key = version + '|' + events.map((e) => e.id + ':' + (e.date > now() ? 'u' : 'p') + st(e).k).join(',');
  if (key !== lastKey || force) { lastKey = key; layoutL.forEach((f) => f()); }
  tickL.forEach((f) => f());
}

let ctl: AbortController | null = null;
export async function refresh(): Promise<void> {
  ctl?.abort(); ctl = new AbortController();
  let first = false, recovered = false, fetched = false;
  try {
    const d = await get<{ server_now: string; events: ApiEvent[] }>('events/?when=all', { signal: ctl.signal });
    offset = Date.parse(d.server_now) - Date.now();
    const next = d.events.map(conv).filter((e) => Number.isFinite(e.date) && Number.isFinite(e.o) && Number.isFinite(e.c));
    const sig = JSON.stringify(next);
    first = !status.loaded; recovered = status.failed;
    status.loaded = true; status.failed = false;
    if (sig !== signature) { signature = sig; events = next; version++; }
    fetched = true;
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') return;
    status.failed = true;
    if (!status.loaded) tick(true);
  }
  // Outside the try: a render error here must not be reported as a failed load.
  if (!fetched) return;
  if (first) firstL.forEach((f) => f());
  // Re-render only when something changed (the key in tick() includes the data version). Forcing it on every 30 s
  // poll rebuilt the pages under the user: an open dropdown closed, a playing video stopped, focus was lost.
  tick(first || recovered);
}
const firstL: Array<() => void> = [];
/** Called once, after the first successful load (deep links, typed line). */
export const onFirstLoad = (fn: () => void): void => { firstL.push(fn); };

export async function loadMeta(): Promise<void> {
  try {
    const m = await get<{ departments: string[] }>('meta/');
    departments = m.departments.filter((x) => typeof x === 'string');
    const sel = document.getElementById('rg-dept') as HTMLSelectElement | null;
    if (sel && departments.length) {
      const keep = sel.value;
      sel.replaceChildren(new Option('Select department', ''), ...departments.map((d) => new Option(d, d)));
      if (keep && departments.includes(keep)) sel.value = keep;
    }
  } catch { /* the template's department list stays; the server validates it anyway */ }
}

export function initState(): void {
  void loadMeta();
  void refresh();
  window.setInterval(() => tick(), 1000);
  window.setInterval(() => { if (!document.hidden) void refresh(); }, 30000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { void refresh(); tick(); } });
}
