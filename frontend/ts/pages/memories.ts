/** Team memories page, the gallery on an event's page and the photo lightbox. Data: GET /api/v1/media/ (public, ready assets). */
import { get } from '../api/client';
import { $, $$, bgEls, html, motion, safeUrl, setHtml } from '../lib/dom';
import type { Safe } from '../lib/dom';
import { isStaff, onStaff } from '../lib/staff';
import { CATEGORY_LABEL } from '../media/upload';
import type { MediaItem } from '../media/upload';
import { beforeRoute } from '../lib/router';

type Load = 'loading' | 'ok' | 'error';
let team: MediaItem[] = [], teamState: Load = 'loading', teamAt = 0;
let gal: MediaItem[] = [], galState: Load = 'loading', galFor = 0, galAt = 0;
let mmFilter = 'all', opener: HTMLElement | null = null;

const items = (r: unknown): MediaItem[] => {
  const l = (r as { items?: unknown })?.items;
  return Array.isArray(l) ? (l as MediaItem[]).filter((it) => it && safeUrl(it.url)) : [];
};

// A photo with a video link stands in for a video hosted elsewhere (the free storage plan cannot hold videos).
const linkOf = (it: MediaItem): string => (it.kind === 'image' && it.link_url ? safeUrl(it.link_url) : '');
const isVideo = (it: MediaItem): boolean => it.kind === 'video' || !!linkOf(it);

function card(it: MediaItem, tag: string): Safe {
  const url = safeUrl(it.url), cap = it.caption || '', lab = it.alt_text || cap || (it.event_id ? 'Event photo' : 'Team photo'), link = linkOf(it);
  // Video: the real player (contain, never stretched) over a muted, blurred copy of the same footage that fills the unused space.
  const media = link
    ? html`<a class="mmb mml" href="${link}" target="_blank" rel="noopener noreferrer" aria-label="Watch the video${cap ? ': ' + cap : ''} (opens in a new tab)"><img class="mmm" src="${url}" alt="${lab}" loading="lazy"><span class="mmplay" aria-hidden="true"></span></a>`
    : it.kind === 'video'
    ? html`<div class="mmv">${motion.paused ? '' : html`<video class="mmbg" muted loop playsinline preload="metadata" aria-hidden="true" tabindex="-1" disablepictureinpicture src="${url}"></video>`}<video class="mmm" controls preload="metadata" playsinline src="${url}" aria-label="${cap || 'Video'}"></video></div>`
    : html`<button class="mmb" type="button" data-lb="${it.id}" aria-label="Open photo${it.alt_text || cap ? ': ' + (it.alt_text || cap) : ''}"><img class="mmm" src="${url}" alt="${lab}" loading="lazy"></button>`;
  const desc = it.kind === 'image' && it.alt_text && it.alt_text !== cap ? it.alt_text : ''; // the "description" typed in Admin, shown under the title
  return html`<figure class="mm">${media}<figcaption><span class="tag">${tag}</span>${cap ? html`<strong class="mmtitle">${cap}</strong>` : ''}${desc ? html`<span class="mmdesc">${desc}</span>` : ''}</figcaption></figure>`;
}

export function renderTeam(): void {
  const list = team.filter((it) => mmFilter === 'all' || (mmFilter === 'video' ? isVideo(it) : it.category === mmFilter));
  setHtml($('#mm-grid'), html`${list.map((it) => card(it, (CATEGORY_LABEL[it.category] ?? 'Team') + (isVideo(it) ? ' · video' : '')))}`);
  watchVideos($('#mm-grid'));
  $('#mm-count').textContent = teamState === 'ok' ? list.length + ' of ' + team.length + ' memories shown' : '';
  const empty = $('#mm-empty');
  empty.hidden = list.length > 0 || teamState === 'loading';
  $('h3', empty).textContent = teamState === 'error' ? 'Memories could not be loaded' : team.length ? 'Nothing in this group yet' : 'No memories yet';
  $('p', empty).textContent = teamState === 'error' ? 'Please check your connection and reload the page.' : 'Check back soon for photos and videos from the team.';
  $$('#mm-pills [data-mf]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset['mf'] === mmFilter)));
}

export function renderGallery(eventId: number): void {
  const g = document.getElementById('ev-grid'); if (!g) return;
  const list = galFor === eventId ? gal : [];
  setHtml(g, html`${list.map((it) => card(it, isVideo(it) ? 'Video' : 'Photo'))}`);
  watchVideos(g);
  $('#ev-count').textContent = galState === 'ok' && galFor === eventId ? list.length + (list.length === 1 ? ' photo or video' : ' photos and videos') : '';
  const em = $('#ev-empty');
  em.hidden = list.length > 0 || galState === 'loading';
  $('h3', em).textContent = galState === 'error' ? 'Photos and videos could not be loaded' : 'No photos or videos yet';
  $('p', em).textContent = galState === 'error' ? 'Please check your connection and reload the page.' : 'Check back after the event.';
}

// ---- video fitting: the blurred copy behind a player follows it (play, pause, seek) and rests when hidden or off-screen.
const BOX = 4 / 3; // the .mmv box shape (aspect-ratio in past.css), constant so it also works while the page is hidden
const bgOf =(v: Element): HTMLVideoElement | null => v.closest('.mmv')?.querySelector<HTMLVideoElement>('.mmbg') ?? null;
const seen = typeof IntersectionObserver === 'function'
  ? new IntersectionObserver((rs) => rs.forEach((r) => {
    const v = r.target.querySelector<HTMLVideoElement>('video.mmm'), bg = bgOf(r.target);
    if (!v || !bg) return;
    if (r.isIntersecting && !v.paused && !r.target.classList.contains('fit')) void bg.play().catch(() => undefined); else bg.pause();
  }))
  : null;
function watchVideos(root: HTMLElement): void { if (seen) $$('.mmv', root).forEach((w) => seen.observe(w)); }
function syncVideo(e: Event): void {
  const v = e.target;
  if (!(v instanceof HTMLVideoElement) || !v.classList.contains('mmm')) return;
  const w = v.parentElement as HTMLElement, bg = bgOf(v);
  if (e.type === 'loadedmetadata') {
    // within 3% of the box's shape: plain cover (no bars to fill); otherwise the whole video over the blur
    const r = (v.videoWidth / v.videoHeight) / BOX;
    w.classList.toggle('fit', Number.isFinite(r) && Math.abs(r - 1) <= 0.03);
  }
  if (!bg) return;
  if (w.classList.contains('fit') || e.type === 'pause' || e.type === 'ended') { bg.pause(); return; }
  if (e.type === 'ratechange') bg.playbackRate = v.playbackRate;
  if (e.type === 'seeked' || Math.abs(bg.currentTime - v.currentTime) > 0.3) bg.currentTime = v.currentTime;
  if (e.type === 'play' && !v.paused) void bg.play().catch(() => undefined);
}

/** Fetch (at most every 20 s per view) and render. */
export async function loadTeam(force = false): Promise<void> {
  if (!force && Date.now() - teamAt < 20000 && teamState === 'ok') return;
  teamAt = Date.now();
  try { team = items(await get('media/?event=none&limit=200')); teamState = 'ok'; } catch { teamState = 'error'; }
  renderTeam();
}
export async function loadGallery(eventId: number, force = false): Promise<void> {
  if (galFor !== eventId) { galFor = eventId; gal = []; galState = 'loading'; galAt = 0; }
  if (!force && Date.now() - galAt < 20000 && galState === 'ok') { renderGallery(eventId); return; }
  galAt = Date.now();
  try { gal = items(await get('media/?event=' + eventId + '&limit=200')); galState = 'ok'; } catch { galState = 'error'; }
  if (galFor === eventId) renderGallery(eventId);
}

function lbShow(on: boolean): void {
  $('#lb').hidden = !on; document.body.style.overflow = on ? 'hidden' : ''; bgEls().forEach((el) => { el.inert = on; });
}
function lbOpen(e: Event): void {
  const b = (e.target as Element).closest<HTMLElement>('[data-lb]'); if (!b) return;
  const it = [...team, ...gal].find((x) => String(x.id) === b.dataset['lb']); if (!it) return;
  opener = b;
  const img = $<HTMLImageElement>('#lb-img'); img.src = safeUrl(it.url); img.alt = it.alt_text || it.caption || 'Photo';
  $('#lb').setAttribute('aria-label', 'Photo: ' + (it.alt_text || it.caption || 'photo'));
  $('#lb-cap').textContent = [it.caption, it.alt_text && it.alt_text !== it.caption ? it.alt_text : ''].filter(Boolean).join(' · '); lbShow(true); $('#lb-x').focus();
}
export function lbClose(): void {
  if ($('#lb').hidden) return;
  lbShow(false); $('#lb-img').removeAttribute('src');
  if (opener && opener.isConnected) opener.focus();
  opener = null;
}

export function initMemories(): void {
  $('#mm-pills').addEventListener('click', (e) => { const b = (e.target as Element).closest<HTMLElement>('[data-mf]'); if (b) { mmFilter = b.dataset['mf'] ?? 'all'; renderTeam(); } });
  ['loadedmetadata', 'play', 'pause', 'ended', 'seeked', 'timeupdate', 'ratechange'].forEach((t) => document.addEventListener(t, syncVideo, true));
  onStaff(() => {
    renderTeam(); if (galFor) renderGallery(galFor);
  });
  $('#evbody').addEventListener('click', lbOpen);
  $('#mm-grid').addEventListener('click', lbOpen);
  document.body.appendChild($('#lb')); // outside main, which goes inert while the photo is open
  $('#lb-x').addEventListener('click', lbClose);
  $('#lb').addEventListener('click', (e) => { if ((e.target as HTMLElement).id === 'lb') lbClose(); });
  addEventListener('keydown', (e) => {
    if ($('#lb').hidden) return;
    if (e.key === 'Escape') lbClose(); else if (e.key === 'Tab') { e.preventDefault(); $('#lb-x').focus(); }
  });
  beforeRoute(lbClose);
  renderTeam();
}
