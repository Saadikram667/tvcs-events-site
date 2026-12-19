/**
 * The three home feature panels: an admin-chosen photo or short clip behind each one (GET /site/, public).
 * Until media exists, or if it fails to load, the panel keeps its CSS gradient. A clip is muted, looped and inline, plays only
 * while on screen, and under prefers-reduced-motion stays on a still frame (the `#t=0.1` fragment makes the browser show that frame).
 */
import { get } from '../api/client';
import { $$, safeUrl } from '../lib/dom';

interface Media { kind: string; url: string; focus_x: number; focus_y: number }

const still = matchMedia('(prefers-reduced-motion: reduce)');
const pct = (n: unknown): number => (typeof n === 'number' && Number.isFinite(n) ? Math.min(100, Math.max(0, n)) : 50);

export async function initPanels(): Promise<void> {
  let panels: Record<string, Media | null>;
  try { panels = (await get<{ panels?: Record<string, Media | null> }>('site/')).panels ?? {}; } catch { return; } // the gradient stays
  const vids: HTMLVideoElement[] = [];
  const io = new IntersectionObserver((list) => list.forEach((en) => {
    const v = en.target as HTMLVideoElement;
    if (en.isIntersecting && !still.matches) void v.play().catch(() => undefined); else v.pause();
  }), { threshold: 0.1 });
  // a changed motion preference re-runs the observer callback, which plays or pauses accordingly
  still.addEventListener('change', () => vids.forEach((v) => { io.unobserve(v); io.observe(v); }));

  for (const p of $$('[data-panel]')) {
    const m = panels[p.dataset['panel'] ?? ''], url = m ? safeUrl(m.url) : '', bg = p.querySelector('.pbg');
    if (!m || !url || !bg) continue;
    const pos = pct(m.focus_x) + '% ' + pct(m.focus_y) + '%';
    if (m.kind === 'video') {
      const v = document.createElement('video');
      v.muted = true; v.defaultMuted = true; v.loop = true; v.playsInline = true; v.preload = 'metadata'; v.disablePictureInPicture = true;
      v.setAttribute('aria-hidden', 'true'); v.tabIndex = -1; v.style.objectPosition = pos;
      v.addEventListener('loadeddata', () => p.setAttribute('data-media', 'video'), { once: true });
      v.addEventListener('error', () => v.remove(), { once: true });
      v.src = url + '#t=0.1'; bg.append(v); vids.push(v); io.observe(v);
    } else {
      const i = document.createElement('img');
      i.alt = ''; i.decoding = 'async'; i.loading = 'lazy'; i.style.objectPosition = pos;
      i.addEventListener('load', () => p.setAttribute('data-media', 'image'), { once: true });
      i.addEventListener('error', () => i.remove(), { once: true });
      i.src = url; bg.append(i);
    }
  }
}
