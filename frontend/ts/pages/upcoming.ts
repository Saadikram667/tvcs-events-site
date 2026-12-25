/** Home: upcoming-events carousel, filters, live status chips, hero line, marquee, typed "next event" line. */
import { $, $$, html, pad, raw, setC, setHtml, setT, motion } from '../lib/dom';
import { artBg } from '../lib/evtheme';
import { dur, durMin, fday } from '../lib/format';
import { getEv, now, onFirstLoad, onLayout, onTick, openSeats, st, status, upcoming } from '../lib/state';
import type { Ev } from '../lib/state';
import { initIdeas } from './ideas';
import { initPanels } from './panels';

const SOC = 'Tech Visionary Computer Science Society';
let evFilter = 'all';
let track: HTMLElement, cur: HTMLElement;

const cards = (): HTMLElement[] => $$('.ev', track);
const stepW = (): number => { const c = cards()[0]; return c ? c.getBoundingClientRect().width + 24 : 300; };
export function updateCur(): void {
  setT(cur, pad(Math.min(Math.max(1, cards().length), Math.round(track.scrollLeft / stepW()) + 1)));
  const fits = track.scrollWidth <= track.clientWidth + 1; // every card is already visible: the arrows have nowhere to go
  $<HTMLButtonElement>('#prev').disabled = fits || track.scrollLeft <= 1;
  $<HTMLButtonElement>('#next').disabled = fits || track.scrollLeft >= track.scrollWidth - track.clientWidth - 1;
}

export function optLabel(e: Ev): string {
  const s = st(e), n = now();
  return e.name + ' (' + (s.k === 'soon' ? 'opens in ' + durMin(e.o - n) : s.k === 'closed' ? 'closed' : s.k === 'full' ? 'full, waitlist' : s.k === 'sold' ? 'full' : 'open') + ')';
}

function renderUpcoming(): void {
  const list = upcoming().filter((e) => evFilter === 'all' || st(e).k === evFilter);
  if (list.length) {
    setHtml(track, html`${list.map((e) => html`<article class="ev"><div class="art" style="background:${artBg(e)}"><span class="st" data-s="${e.id}"></span><div class="n">${pad(new Date(e.date).getDate())}<span>${new Date(e.date).toLocaleString([], { month: 'short' })}</span></div></div><div class="evb"><h3>${e.name}</h3><p>${fday(e.date)} · ${e.cat}<br>${e.venue}${e.regOn ? html`<br>Registration: ${fday(e.o)} to ${fday(Math.min(e.c, e.date))}` : ''}<br><span data-seats="${e.id}"></span></p><div class="sbar" aria-hidden="true"><i data-bar="${e.id}"></i></div><div class="evact">${e.regOn ? html`<button class="btn" type="button" data-reg="${e.id}"></button>` : ''}<a class="btn btn-ghost" href="#event-${e.id}">${e.regOn ? 'Event page' : 'View details'}</a></div></div></article>`)}`);
  } else {
    const msg = !status.loaded ? (status.failed ? 'Events could not be loaded. We will try again in a moment.' : 'Loading events.')
      : evFilter === 'all' ? 'No upcoming events yet. Check back soon.' : 'No events match this filter right now.';
    setHtml(track, html`<p style="color:var(--muted)">${msg}</p>`);
  }
  setT($('#tot'), pad(Math.max(1, list.length)));
  const evn = upcoming().map((e) => html`<b>${e.name}</b>`), socn = html`<b class="soc">${SOC}</b>`;
  const all = [socn, ...evn, socn, ...evn];
  const one = html`${all.map((x) => html`${x}${raw('<i></i>')}`)}`;
  setHtml($('#mq'), html`<span>${one}</span><span>${one}</span>`);
  updateCur();
}

function fillRegSelect(): void {
  const sel = $<HTMLSelectElement>('#rg-ev'), keep = sel.value;
  const list = upcoming().filter((e) => e.regOn); // events without online registration are not offered here
  const k = list.map((e) => e.id + ':' + optLabel(e)).join('|');
  if (sel.dataset['k'] === k) return; // unchanged: replacing the options would close a dropdown the visitor has open
  sel.dataset['k'] = k;
  setHtml(sel, html`<option value="">Choose an event</option>${list.map((e) => html`<option value="${e.id}" data-o="${e.id}">${optLabel(e)}</option>`)}`);
  if (keep && getEv(keep)?.regOn) sel.value = keep;
}

let lastMin = -1;
function liveText(): void {
  $$('[data-s]').forEach((el) => {
    const e = getEv(el.dataset['s']); const card = el.closest<HTMLElement>('.ev'); if (!e || !card) return;
    const s = st(e), b = card.querySelector<HTMLButtonElement>('[data-reg]');
    setT(el, s.t); setC(el, 'st ' + s.k);
    if (b) {
      b.disabled = s.k !== 'open' && s.k !== 'full';
      setC(b, 'btn ' + (s.k === 'open' ? 'btn-red' : 'btn-ghost'));
      setT(b, s.k === 'open' ? 'Register' : s.k === 'full' ? 'Join waitlist' : s.k === 'sold' ? 'Full' : s.k === 'soon' ? 'Opens soon' : 'Closed');
    }
    const left = openSeats(e), off = s.k === 'off'; // no online registration: seat counts would mislead
    const seats = card.querySelector<HTMLElement>('[data-seats]'); if (seats) setT(seats, off ? '' : left > 0 ? left + ' of ' + e.cap + ' seats left' : 'No seats left');
    const bar = card.querySelector<HTMLElement>('[data-bar]'); if (bar) bar.style.width = off ? '0' : Math.min(100, Math.round(e.taken / e.cap * 100)) + '%';
  });
  const mn = Math.floor(now() / 60000);
  if (mn !== lastMin) { lastMin = mn; $$('#rg-ev option[data-o]').forEach((o) => { const e = getEv(o.dataset['o']); if (e) o.textContent = optLabel(e); }); }
  const up = upcoming();
  const soon = up.filter((e) => st(e).k === 'soon').sort((a, b) => a.o - b.o)[0];
  const open = up.filter((e) => { const k = st(e).k; return k === 'open' || k === 'full'; })[0];
  setT($('#hl'), !status.loaded ? (status.failed ? 'Events could not be loaded' : 'Loading events')
    : soon ? 'Registration for ' + soon.name + ' opens in ' + dur(soon.o - now())
    : open ? 'Registration is open for ' + open.name + '. ' + st(open).t.replace('Open, c', 'C') : 'No registration is open right now');
}

/* typed "next event" line with a blinking cursor */
let typing = false, typedOnce = false;
function nextLine(): string {
  const e = upcoming().filter((x) => st(x).k !== 'closed')[0];
  return e ? e.name + ', ' + fday(e.date) + (e.regOn ? ', ' + openSeats(e) + ' seats left' : '') : 'no events scheduled yet';
}
function typeNext(): void {
  if (typedOnce) return; typedOnce = true;
  const el = $('#typ'), s = nextLine(); let i = 0;
  if (motion.paused) { el.textContent = s; return; }
  typing = true;
  (function t() { el.textContent = s.slice(0, i++); if (i <= s.length) setTimeout(t, 38); else typing = false; })();
}

export function initUpcoming(): void {
  track = $('#track'); cur = $('#cur');
  const go = (d: number): void => track.scrollBy({ left: d * stepW(), behavior: motion.paused ? 'auto' : 'smooth' });
  track.addEventListener('scroll', updateCur, { passive: true });
  addEventListener('resize', updateCur, { passive: true }); // rotating a phone changes whether the cards fit
  $('#prev').addEventListener('click', () => go(-1));
  $('#next').addEventListener('click', () => go(1));
  let down = false, sx = 0, sl = 0, moved = false;
  track.addEventListener('pointerdown', (e) => { moved = false; if (e.pointerType !== 'mouse' || (e.target as Element).closest('button')) return; down = true; sx = e.clientX; sl = track.scrollLeft; });
  addEventListener('pointermove', (e) => {
    if (!down) return;
    const dx = e.clientX - sx;
    if (Math.abs(dx) > 4) { moved = true; track.classList.add('drag'); }
    track.scrollLeft = sl - dx;
  });
  const endDrag = (): void => {
    if (!down) return;
    down = false; track.classList.remove('drag');
    track.scrollTo({ left: Math.round(track.scrollLeft / stepW()) * stepW(), behavior: 'smooth' });
    setTimeout(() => { moved = false; }, 0);
  };
  addEventListener('pointerup', endDrag);
  addEventListener('pointercancel', endDrag);
  track.addEventListener('click', (e) => { if (moved) { e.preventDefault(); e.stopPropagation(); moved = false; } }, true);
  track.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowRight') { go(1); e.preventDefault(); }
    if (e.key === 'ArrowLeft') { go(-1); e.preventDefault(); }
  });
  document.addEventListener('click', (e) => {
    const ef = (e.target as Element).closest<HTMLElement>('[data-ef]');
    if (!ef) return;
    evFilter = ef.dataset['ef'] ?? 'all';
    $$('#evf [data-ef]').forEach((b) => b.setAttribute('aria-pressed', String(b === ef)));
    renderUpcoming(); fillRegSelect(); liveText(); track.scrollLeft = 0; updateCur();
  });
  onLayout(() => { renderUpcoming(); fillRegSelect(); if (typedOnce && !typing) setT($('#typ'), nextLine()); liveText(); });
  onTick(liveText);
  onFirstLoad(typeNext);
  initIdeas(); void initPanels(); // the idea box and the three feature panels live on the same home page
}
