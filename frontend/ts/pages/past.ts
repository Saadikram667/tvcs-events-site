/** Past events: latest recap, category pills, cards. "Watch recap" is a real link when the event has a video URL. */
import { $, $$, html, raw, safeUrl, setHtml, motion } from '../lib/dom';
import type { Safe } from '../lib/dom';
import { artBg, coverImg } from '../lib/evtheme';
import { fday } from '../lib/format';
import { isStaff, onStaff } from '../lib/staff';
import { onLayout, past, status } from '../lib/state';
import type { Ev } from '../lib/state';

let filter = 'All', pop = false;

const PLAY = '<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 5v14l11-7z"/></svg>';
function recap(e: Ev): Safe | '' {
  const u = e.video ? safeUrl(e.videoUrl) : '';
  return u ? html`<a class="play" href="${u}" target="_blank" rel="noopener noreferrer" style="text-decoration:none" aria-label="Watch recap of ${e.name} (opens in a new tab)">${raw(PLAY)}Watch recap</a>` : '';
}

function render(): void {
  const list = past(), cats = ['All'];
  list.forEach((e) => { if (!cats.includes(e.cat)) cats.push(e.cat); });
  let cur = filter; if (!cats.includes(cur)) cur = 'All'; filter = cur;
  const pills = $('#pills'), k = cats.join('|');
  if (pills.dataset['k'] !== k) { pills.dataset['k'] = k; setHtml(pills, html`${cats.map((c) => html`<button class="pill" type="button" data-f="${c}" aria-pressed="false">${c}</button>`)}`); }
  $$('[data-f]', pills).forEach((b) => b.setAttribute('aria-pressed', String(b.dataset['f'] === cur)));
  const shown = list.filter((e) => cur === 'All' || e.cat === cur);
  const empty = !status.loaded ? (status.failed ? 'Events could not be loaded.' : 'Loading.') : 'Nothing here yet.';
  setHtml($('#pgrid'), shown.length ? html`${shown.map((e) => { const cv = coverImg(e, ''); return html`<article class="pe${pop ? ' pop' : ''}"><div class="art${cv ? ' hascov' : ''}" style="background:${artBg(e)}">${cv}${recap(e)}</div><div class="peb"><small>${fday(e.date)}</small><h3>${e.name}</h3><a class="btn btn-ghost btn-sm" style="margin-top:14px" href="#event-${e.id}">Photos and videos</a></div></article>`; })}` : html`<p style="color:var(--muted)">${empty}</p>`);
  pop = false;
  const fe = list[0], fcv = fe ? coverImg(fe, '', true) : '';
  const summary = fe ? fe.about || (isStaff() ? '[A short summary of what happened, who spoke, and what students built or learned.]' : '') : '';
  setHtml($('#pfeat'), fe ? html`<div class="feat"><div class="art${fcv ? ' hascov' : ''}" style="background:${artBg(fe)}">${fcv}${recap(fe)}</div><div class="txt"><div class="eyebrow">Latest recap</div><h3>${fe.name}</h3><p style="margin:0;color:var(--muted)">${fday(fe.date)} · ${fe.venue}</p>${summary ? html`<p style="margin:0">${summary}</p>` : ''}<p style="margin:0;color:var(--muted)">${fe.attended} checked in</p><div style="display:flex;flex-wrap:wrap;gap:12px;margin-top:8px"><a class="btn btn-red btn-sm" href="#event-${fe.id}">Open event page</a><a class="btn btn-ghost btn-sm" href="#events">Register for the next event</a></div></div></div>` : html``);
}

export function initPast(): void {
  document.addEventListener('click', (e) => {
    const f = (e.target as Element).closest<HTMLElement>('[data-f]');
    if (f) { filter = f.dataset['f'] ?? 'All'; pop = !motion.paused; render(); }
  });
  onLayout(render);
  onStaff(render); // staff alone see the "write a summary" placeholder
}
