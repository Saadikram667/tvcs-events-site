/**
 * Hash router: each address (#events, #register, #event-3 ...) shows only its own page.
 * Titles, aria-current, focus-to-heading and scroll reset are as in the approved prototype.
 * Fragments that carry a secret (#recover=<token>, #verify=<id>) are handed to their page and removed from the URL.
 */
import { $, $$, motion } from './dom';
import { getEv, now, status } from './state';
import type { Ev } from './state';

const TITLE = 'Tech Visionary Computer Science Society';
const PAGES: Record<string, string> = { home: 'Home', events: 'Events', register: 'Register for an Event', society: 'Our Team', memories: 'Team memories', 'past-events': 'Past events', feedback: 'Feedback', certificates: 'Certificates', privacy: 'Privacy' };
const FRAGMENTS: Record<string, { page: string; fn?: (value: string) => void }> = { recover: { page: 'register' }, verify: { page: 'certificates' }, certificate: { page: 'certificates' } };

export interface RouteInfo { page: string; h: string; changed: boolean }
let curPage = '', evPageId = 0, firstRoute = true;
const before: Array<() => void> = [], after: Array<(i: RouteInfo) => void> = [];
let eventHook: (id: number, ev: Ev | undefined) => void = () => undefined;

export const beforeRoute = (fn: () => void): void => { before.push(fn); };
export const afterRoute = (fn: (i: RouteInfo) => void): void => { after.push(fn); };
export const onEventRoute = (fn: (id: number, ev: Ev | undefined) => void): void => { eventHook = fn; };
export const onFragment = (name: 'recover' | 'verify' | 'certificate', fn: (value: string) => void): void => { const f = FRAGMENTS[name]; if (f) f.fn = fn; };
export const currentPage = (): string => curPage;
export const currentEventId = (): number => evPageId;

function toEvents(smooth: boolean): void {
  const el = document.getElementById('events');
  if (el) window.scrollTo({ top: el.getBoundingClientRect().top + scrollY - 70, behavior: smooth && !motion.paused ? 'smooth' : 'instant' });
}

export function route(): void {
  before.forEach((f) => f());
  let h = '';
  try { h = decodeURIComponent(location.hash.replace('#', '')); } catch { h = ''; }
  let fragment: { name: string; value: string } | null = null;
  const fm = /^(recover|verify|certificate)=(.*)$/.exec(h);
  if (fm) {
    fragment = { name: fm[1] as string, value: fm[2] as string };
    h = FRAGMENTS[fragment.name]?.page ?? 'home';
    history.replaceState(null, '', '#' + h); // the token never stays in the address bar or history
  }
  const em = /^event-([0-9]{1,16})$/.exec(h);
  const evx = em ? getEv(em[1]) : undefined;
  const pendingEvent = !!em && !evx && !status.loaded; // deep link before the first load: wait, do not fall back to Home
  if (evx || pendingEvent) h = 'event'; else if (!Object.prototype.hasOwnProperty.call(PAGES, h)) h = 'home';
  const secH = evx ? (evx.date > now() ? 'events' : 'past-events') : h;
  const v = h === 'events' ? 'home' : h;
  const wantId = evx ? evx.id : pendingEvent ? Number(em?.[1]) : 0;
  const changed = v !== curPage || (h === 'event' && wantId !== evPageId);
  if (h === 'event') { evPageId = wantId; eventHook(wantId, evx); }
  $$('[data-view]').forEach((el) => el.classList.toggle('on', el.dataset['view'] === v));
  document.body.dataset['page'] = v;
  document.title = (h === 'home' ? '' : (evx ? evx.name : h === 'event' ? 'Event' : PAGES[h]) + ' | ') + TITLE;
  $$('nav.menu a').forEach((a) => {
    const on = a.dataset['sec'] === secH; a.classList.toggle('cur', on);
    if (on) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  if (changed) {
    const top0 = (): void => { document.documentElement.style.scrollBehavior = 'auto'; window.scrollTo(0, 0); };
    top0(); requestAnimationFrame(top0);
    setTimeout(() => { top0(); document.documentElement.style.scrollBehavior = ''; if (h === 'events') toEvents(false); }, 60);
    curPage = v;
    dispatchEvent(new Event('resize'));
  } else if (h === 'events') toEvents(true);
  else if (h === 'home') window.scrollTo({ top: 0, behavior: motion.paused ? 'auto' : 'smooth' });
  if (changed && !firstRoute && h !== 'events') {
    const pg = document.querySelector(`[data-view="${v}"]`), hd = pg && pg.querySelector<HTMLElement>('h1,h2');
    if (hd) { hd.setAttribute('tabindex', '-1'); hd.focus({ preventScroll: true }); }
  }
  firstRoute = false;
  after.forEach((f) => f({ page: v, h, changed }));
  if (fragment) FRAGMENTS[fragment.name]?.fn?.(fragment.value);
}

export function initRouter(): void {
  addEventListener('hashchange', route);
  $('.skip').addEventListener('click', (e) => { e.preventDefault(); $('#top').focus(); });
}
