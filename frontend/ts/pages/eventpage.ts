/** An event's own page (#event-<id>) with its colour theme and gallery. */
import { $, html, pad, setHtml, setT } from '../lib/dom';
import type { Safe } from '../lib/dom';
import { coverImg, evMotif, evTheme, rgbOf } from '../lib/evtheme';
import { fday } from '../lib/format';
import { currentEventId, currentPage, onEventRoute } from '../lib/router';
import { isStaff } from '../lib/staff';
import { getEv, now, onLayout, onTick, st, status } from '../lib/state';
import type { Ev } from '../lib/state';
import { loadGallery, renderGallery } from './memories';

function renderEventPage(id: number, e: Ev | undefined): void {
  const body = $('#evbody');
  if (!e) {
    setHtml(body, html`<a class="evback" href="#events">&larr; All upcoming events</a><div class="panel" style="margin-top:28px"><h1 style="font-size:28px">${status.failed ? 'This event could not be loaded' : 'Loading event'}</h1><p style="color:var(--muted)">${status.failed ? 'Please check your connection and reload the page.' : 'One moment.'}</p></div>`);
    return;
  }
  const sec = $('#evpage'), T = evTheme(e), A = rgbOf(T.a), up = e.date > now(), s = st(e), d = new Date(e.date);
  const left = Math.max(0, e.cap - e.taken);
  sec.style.setProperty('--ea', T.a); sec.style.setProperty('--ear', A); sec.style.setProperty('--ebr', rgbOf(T.b)); sec.style.setProperty('--e1', T.c1); sec.style.setProperty('--e2', T.c2);
  const recap = e.video && /^https?:\/\//i.test(e.videoUrl) ? html`<a class="btn btn-ghost" href="${e.videoUrl}" target="_blank" rel="noopener noreferrer">Watch recap video</a>` : '';
  // Each button exists only when its switch is on (no dead links); a past event with every switch off simply has no buttons.
  const acts: Safe[] = [];
  if (!up) {
    if (e.certOn) acts.push(html`<a class="btn btn-red" href="#certificates">Get my certificate</a>`);
    if (e.fbOn) acts.push(html`<a class="btn btn-ghost" href="#feedback">Give feedback</a>`);
    if (recap) acts.push(recap);
  } else if (s.k === 'open' || s.k === 'full') acts.push(html`<button class="btn btn-red" type="button" data-reg="${e.id}">${s.k === 'open' ? 'Register for this event' : 'Join the waitlist'}</button>`);
  else acts.push(html`<span class="chip"><span class="dot"></span><span data-evst>${s.t}</span></span>`); // the countdown text is refreshed every second by the onTick listener in initEventPage
  const row = (k: string, v: string): Safe => html`<div><dt>${k}</dt><dd>${v}</dd></div>`;
  const cv = coverImg(e, 'Cover image for ' + e.name, true);
  const about = e.about || (isStaff() ? '[ABOUT THIS EVENT: what happens, who it is for and what to bring. Organisers write this in Admin, under Events.]' : 'Details for this event will be shared soon.');
  const seats = e.regOn ? (up ? left + ' left of ' + e.cap : e.taken + ' of ' + e.cap) : '';
  setHtml(body, html`<a class="evback" href="#${up ? 'events' : 'past-events'}">&larr; ${up ? 'All upcoming events' : 'All past events'}</a>
<div class="evhero${cv ? ' hascov' : ''}" style="--em:${evMotif(T.m, A)}">${cv}<div class="evday" aria-hidden="true">${pad(d.getDate())}</div>
<h1>${e.name}</h1>
<p class="evmeta"><span>${fday(e.date)}</span><span>${e.venue}</span>${up ? (e.regOn ? html`<span>${left > 0 ? left + ' of ' + e.cap + ' seats left' : 'No seats left'}</span>` : '') : html`<span>${e.attended} checked in</span>`}</p>
${acts.length ? html`<div class="evact" style="margin-top:26px">${acts}</div>` : ''}</div>
<div class="evcols"><div class="panel"><h3 class="sub">About this event</h3><p style="color:var(--muted);margin:12px 0 0">${about}</p></div>
<div class="panel"><h3 class="sub">Event details</h3><dl class="chead" style="margin-top:14px">${row('Date', fday(e.date))}${row('Venue', e.venue)}${up && e.regOn ? row('Registration', fday(e.o) + ' to ' + fday(Math.min(e.c, e.date))) : ''}${row('Category', e.cat)}${seats ? row(up ? 'Seats' : 'Seats taken', seats) : ''}</dl></div></div>
<div style="margin-top:56px"><div class="eyebrow">Gallery</div><h2>Photos and videos</h2></div>
<div class="mmgrid" id="ev-grid"></div><p class="sr" id="ev-count" role="status"></p>
<div class="panel" id="ev-empty" style="margin-top:28px;text-align:center" hidden><h3 class="sub">No photos or videos yet</h3><p style="color:var(--muted);margin:8px auto 0;max-width:520px">Check back after the event.</p></div>`);
  renderGallery(id);
  void loadGallery(id);
}

export function initEventPage(): void {
  onEventRoute(renderEventPage);
  onLayout(() => { if (currentPage() === 'event') renderEventPage(currentEventId(), getEv(currentEventId())); });
  onTick(() => {
    if (currentPage() !== 'event') return;
    const el = document.querySelector<HTMLElement>('[data-evst]'), e = getEv(currentEventId());
    if (el && e) setT(el, st(e).t);
  });
}
