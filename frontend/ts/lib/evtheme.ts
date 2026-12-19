/** Event page themes (the prototype's EVT list). Automatic picks one from the event number. */
import { html, safeUrl } from './dom';
import type { Safe } from './dom';
import type { Cover } from './state';
export interface EvTheme { n: string; a: string; b: string; c1: string; c2: string; m: string }
export const EVT: EvTheme[] = [
  { n: 'Terminal Mint', a: '#3DF5B0', b: '#6CB6FF', c1: '#0c2a26', c2: '#0b1218', m: 'grid' },
  { n: 'Synthwave', a: '#FF4FD8', b: '#2CE5F5', c1: '#2a0c2e', c2: '#0d0b1a', m: 'scan' },
  { n: 'Solar Flare', a: '#FFA62B', b: '#FF6B5A', c1: '#2e1a0a', c2: '#140d0a', m: 'rings' },
  { n: 'Deep Ocean', a: '#3AA8FF', b: '#5CF0E0', c1: '#08233d', c2: '#07131f', m: 'waves' },
  { n: 'Crimson Core', a: '#FF5A6E', b: '#FFB36B', c1: '#2e0d14', c2: '#12090c', m: 'diag' },
  { n: 'Violet Pulse', a: '#A78BFF', b: '#FF8AD8', c1: '#1f1340', c2: '#0e0a1c', m: 'dots' },
  { n: 'Lime Compile', a: '#B6F23A', b: '#3DF5B0', c1: '#1b2a0a', c2: '#0c120a', m: 'check' },
  { n: 'Arctic Ice', a: '#A8E6FF', b: '#E4F4FF', c1: '#12303f', c2: '#0b151c', m: 'cross' },
];
export function evTheme(e: { id: number; theme: number }): EvTheme {
  const i = Number.isInteger(e.theme) && e.theme >= 0 && e.theme < EVT.length ? e.theme : Math.abs(e.id) % EVT.length;
  return EVT[i] as EvTheme;
}
export const rgbOf = (h: string): string => parseInt(h.slice(1, 3), 16) + ',' + parseInt(h.slice(3, 5), 16) + ',' + parseInt(h.slice(5, 7), 16);
export function evMotif(k: string, a: string): string {
  const c = 'rgba(' + a + ',';
  const m: Record<string, string> = {
    grid: 'linear-gradient(' + c + '.13) 1px,transparent 1px) 0 0/34px 34px,linear-gradient(90deg,' + c + '.13) 1px,transparent 1px) 0 0/34px 34px',
    dots: 'radial-gradient(' + c + '.38) 1.6px,transparent 1.7px) 0 0/22px 22px',
    diag: 'repeating-linear-gradient(135deg,' + c + '.12) 0 2px,transparent 2px 18px)',
    rings: 'repeating-radial-gradient(circle at 86% 12%,' + c + '.18) 0 1.5px,transparent 1.5px 30px)',
    waves: 'repeating-radial-gradient(circle at 8% 118%,' + c + '.18) 0 1.5px,transparent 1.5px 26px)',
    scan: 'repeating-linear-gradient(0deg,' + c + '.10) 0 1px,transparent 1px 7px)',
    check: 'conic-gradient(' + c + '.09) 25%,transparent 0 50%,' + c + '.09) 0 75%,transparent 0) 0 0/44px 44px',
    cross: 'repeating-linear-gradient(45deg,' + c + '.10) 0 1px,transparent 1px 22px),repeating-linear-gradient(-45deg,' + c + '.10) 0 1px,transparent 1px 22px)',
  };
  return m[k] ?? '';
}
/** The event's cover as a full-bleed <img> (CSS .cov crops it with object-fit: cover around the focal point). '' when there is none. */
export function coverImg(e: { cover: Cover | null }, alt: string, eager = false): Safe | '' {
  const u = e.cover ? safeUrl(e.cover.url) : '';
  return e.cover && u ? html`<img class="cov" src="${u}" alt="${alt}" loading="${eager ? 'eager' : 'lazy'}" decoding="async" style="object-position:${e.cover.fx}% ${e.cover.fy}%">` : '';
}
export function artBg(e: { id: number; theme: number }): string {
  const t = evTheme(e);
  return evMotif(t.m, rgbOf(t.a)) + ',linear-gradient(160deg,' + t.c1 + ',' + t.c2 + ')';
}
