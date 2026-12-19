/** DOM helpers. Anything rendered from server data goes through `html` (escapes every interpolation) or textContent. */
export const $ = <T extends HTMLElement = HTMLElement>(s: string, c: ParentNode = document): T => c.querySelector(s) as T;
export const $$ = <T extends HTMLElement = HTMLElement>(s: string, c: ParentNode = document): T[] => Array.from(c.querySelectorAll<T>(s));
export const pad = (n: number): string => String(n).padStart(2, '0');

const ESC: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
export function esc(s: unknown): string {
  return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ESC[c] ?? c);
}

/** Markup that is already safe (built by `html` or a literal in this code base). */
export class Safe { constructor(readonly s: string) {} toString(): string { return this.s; } }
export const raw = (s: string): Safe => new Safe(s);

/** Tagged template: `${value}` is escaped unless it is a Safe (or an array of values, joined). */
export function html(strings: TemplateStringsArray, ...vals: unknown[]): Safe {
  let out = strings[0] ?? '';
  vals.forEach((v, i) => { out += part(v) + (strings[i + 1] ?? ''); });
  return new Safe(out);
}
function part(v: unknown): string {
  if (v instanceof Safe) return v.s;
  if (Array.isArray(v)) return v.map(part).join('');
  if (v === null || v === undefined || v === false) return '';
  return esc(v);
}
export function setHtml(el: Element, s: Safe): void { el.innerHTML = s.s; }

/** Only http(s) URLs may reach href/src attributes. Returns '' for anything else. */
export function safeUrl(u: unknown): string {
  try {
    const x = new URL(String(u), location.origin);
    return x.protocol === 'http:' || x.protocol === 'https:' ? x.href : '';
  } catch { return ''; }
}

let toastT: number | undefined;
export function toast(m: string): void {
  const t = $('#toast'); t.textContent = m; t.className = 's';
  clearTimeout(toastT); toastT = window.setTimeout(() => { t.className = ''; }, 3200);
}

const ERR_ICON = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/></svg>';
export function setErr(box: HTMLElement, msg: string): void {
  setHtml(box, html`${raw(ERR_ICON)}<span>${msg}</span>`);
  box.hidden = false; box.focus();
}
export const setT = (el: HTMLElement, t: string): void => { if (el.textContent !== t) el.textContent = t; };
export const setC = (el: HTMLElement, c: string): void => { if (el.className !== c) el.className = c; };

/** Batches pointer work to one call per animation frame. */
export function frameOnce<A>(fn: (a: A) => void): (a: A) => void {
  let q = false, arg: A;
  return (a) => { arg = a; if (q) return; q = true; requestAnimationFrame(() => { q = false; fn(arg); }); };
}

/** prefers-reduced-motion state shared by every module (there is no pause button). */
export const motion = { paused: !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) };

/** Elements behind a modal (lightbox, admin overlay) become inert. */
export const bgEls = (): HTMLElement[] => $$('.guide,header,main,footer,.mbar,.skip,.prog');
