/** Small DOM helpers. Server data only ever enters through textContent / attributes (never innerHTML). */
import { ApiError } from '../api/client';

type Child = Node | string | number | null | undefined | false;
type Attrs = Record<string, string | number | boolean | null | undefined>;

export function h<K extends keyof HTMLElementTagNameMap>(tag: K, attrs: Attrs = {}, ...kids: (Child | Child[])[]): HTMLElementTagNameMap[K] {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'text') el.textContent = String(v);
    else if (v === true) el.setAttribute(k, '');
    else el.setAttribute(k, String(v));
  }
  for (const c of kids.flat()) if (c !== null && c !== undefined && c !== false) el.append(typeof c === 'object' ? c : String(c));
  return el;
}

export const clear = (el: Element): void => el.replaceChildren();

export function csrfCookie(): string {
  const m = /(?:^|; )csrftoken=([^;]*)/.exec(document.cookie);
  return m?.[1] ? decodeURIComponent(m[1]) : '';
}

/** Same behaviour as the prototype: the page's #toast live region, 3.2 s. */
let toastTimer = 0;
export function toast(message: string): void {
  let t = document.getElementById('toast');
  if (!t) {
    t = h('div', { id: 'toast', role: 'status', 'aria-live': 'polite' });
    document.body.append(t);
  }
  t.textContent = message;
  t.className = 's';
  clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => { t.className = ''; }, 3200);
}

/** Two presses to confirm a destructive action (4 s window); each button keeps its own timer. Returns true on the confirming press. */
export function twoStep(b: HTMLButtonElement): boolean {
  if (b.dataset['armed'] === '1') {
    clearTimeout(Number(b.dataset['tid']));
    b.dataset['armed'] = '';
    return true;
  }
  b.dataset['armed'] = '1';
  b.dataset['label'] = b.textContent ?? '';
  b.textContent = 'Press again to confirm';
  b.dataset['tid'] = String(window.setTimeout(() => {
    if (b.isConnected) { b.dataset['armed'] = ''; b.textContent = b.dataset['label'] ?? ''; }
  }, 4000));
  return false;
}

export function errText(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 401) return 'Your session ended. Sign in again.';
    return e.message;
  }
  return 'Something went wrong. Try again.';
}

/** A `.err` alert box (the same class the forms use). */
export function errBox(message: string): HTMLElement {
  return h('div', { class: 'err', role: 'alert' }, h('span', { text: message }));
}

export function field(label: string, input: HTMLElement, extra: Attrs = {}): HTMLElement {
  return h('div', extra, h('label', {}, label, input));
}

export function input(attrs: Attrs): HTMLInputElement {
  return h('input', attrs);
}

export function select(attrs: Attrs, options: [string, string][], value = ''): HTMLSelectElement {
  const s = h('select', attrs);
  for (const [v, l] of options) s.append(h('option', { value: v, text: l, selected: v === value }));
  return s;
}

export function btn(label: string, cls = 'btn btn-ghost btn-sm', attrs: Attrs = {}): HTMLButtonElement {
  return h('button', { type: 'button', class: cls, text: label, ...attrs });
}

/** Prev / next pager for `{page, pages}` lists. */
export function pager(page: number, pages: number, go: (p: number) => void): HTMLElement {
  const prev = btn('Previous', 'btn btn-ghost btn-sm', { disabled: page <= 1 });
  const next = btn('Next', 'btn btn-ghost btn-sm', { disabled: page >= pages });
  prev.addEventListener('click', () => go(page - 1));
  next.addEventListener('click', () => go(page + 1));
  return h('div', { style: 'display:flex;gap:12px;align-items:center;margin-top:14px' }, prev, h('span', { class: 'note', style: 'margin:0', text: `Page ${page} of ${pages}` }), next);
}

export function table(caption: string, heads: (string | { sr: string })[], rows: HTMLTableRowElement[]): HTMLElement {
  const thead = h('tr', {}, heads.map((x) => (typeof x === 'string' ? h('th', { scope: 'col', text: x }) : h('th', { scope: 'col' }, h('span', { class: 'sr', text: x.sr })))));
  return h('div', { class: 'tw', tabindex: 0, role: 'region', 'aria-label': caption },
    h('table', {}, h('thead', {}, thead), h('tbody', {}, rows)));
}

export const td = (...kids: (Child | Child[])[]): HTMLTableCellElement => h('td', {}, ...kids);

/** append() that skips null / false children. */
export function put(el: Element, ...kids: Child[]): void {
  for (const k of kids) if (k !== null && k !== undefined && k !== false) el.append(typeof k === 'object' ? k : String(k));
}
