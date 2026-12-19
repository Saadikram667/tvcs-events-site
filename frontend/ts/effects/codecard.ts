/** Typed code card: the snippets and typing clock shared by the flat hero card (HTML) and the 3D chip's texture. */

export type Token = readonly [text: string, color: string];
export interface Snippet { file: string; lines: Token[][]; lens: number[]; n: number }
/** Where the typing is: which snippet, how many characters are shown, cursor on or off. */
export interface CodeState { si: number; n: number; cur: boolean }
export interface EffectOptions {
  isPaused: () => boolean;
  /** True while something covers the page (the admin panel): animation loops skip drawing. */
  isSuspended?: () => boolean;
}

const KW = '#E8DFC8', FN = '#EBCB7A', STR = '#4CC38A', PL = '#ECE8DF', PU = '#8A8373';
const CPS = 24, HOLD = 2.6;

const RAW: { file: string; lines: Token[][] }[] = [
  { file: 'events.py', lines: [
    [['import ', KW], ['tvcs', PL]],
    [['event', PL], [' = tvcs.', PU], ['next_event', FN], ['()', PU]],
    [['if ', KW], ['event.open:', PL]],
    [['    register', FN], ['(you)', PU]],
    [['    ticket = event.', PL], ['qr', FN], ['()', PU]]] },
  { file: 'checkin.py', lines: [
    [['ticket = ', PL], ['scan', FN], ['(door)', PU]],
    [['if ', KW], ['ticket.valid:', PL]],
    [['    check_in', FN], ['(ticket)', PU]],
    [['    ask', FN], ['(you, ', PU], ['"rate it"', STR], [')', PU]],
    [['    certificate.', PL], ['issue', FN], ['()', PU]]] },
  { file: 'workshop.py', lines: [
    [['for ', KW], ['seat ', PL], ['in ', KW], ['range', FN], ['(60):', PU]],
    [['    if ', KW], ['seat.free:', PL]],
    [['        seat.', PL], ['give', FN], ['(you)', PU]],
    [['print', FN], ['(', PU], ['"see you there"', STR], [')', PU]]] },
];

export const CODE_SNIPS: Snippet[] = RAW.map((s) => {
  const lens = s.lines.map((l) => l.reduce((a, t) => a + t[0].length, 0));
  return { file: s.file, lines: s.lines, lens, n: lens.reduce((a, b) => a + b + 1, 0) - 1 };
});

/** Snippet by index; the typing clock always yields a valid one. */
export function snippet(i: number): Snippet { return CODE_SNIPS[i] ?? CODE_SNIPS[0]!; }

const PERIOD = CODE_SNIPS.reduce((a, sn) => a + sn.n / CPS + HOLD, 0);

/** Where the typing is at clock time t. `still` gives the finished first snippet (reduced motion). */
export function codeAt(t: number, still: boolean): CodeState {
  if (still) return { si: 0, n: snippet(0).n, cur: false };
  let tt = t % PERIOD, i = 0;
  for (; i < CODE_SNIPS.length - 1; i++) { const d = snippet(i).n / CPS + HOLD; if (tt < d) break; tt -= d; }
  const sn = snippet(i), n = Math.min(sn.n, Math.floor(tt * CPS));
  return { si: i, n, cur: n < sn.n || Math.floor(t * 2) % 2 === 0 };
}

/** Cheap change key so painters skip identical frames. */
export const stateKey = (st: CodeState): string => st.si + ':' + st.n + ':' + (st.cur ? 1 : 0);

const ESC: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (s: string): string => s.replace(/[&<>"']/g, (c) => ESC[c] ?? c);

export interface CodeCard { destroy(): void }

/** The flat card: plain HTML, shown before the 3D scene loads or when it cannot run. */
export function initCodeCard(opts: EffectOptions): CodeCard {
  const body = document.querySelector<HTMLElement>('#ccb'), file = document.querySelector<HTMLElement>('#ccf');
  const scene = document.querySelector<HTMLElement>('#scene');
  if (!body || !file) return { destroy() {} };
  let clock = 0, last = performance.now(), key = '', sceneVis = true;
  const io = 'IntersectionObserver' in window && scene
    ? new IntersectionObserver((es) => { const e = es[es.length - 1]; if (e) sceneVis = e.isIntersecting; })
    : null;
  if (io && scene) io.observe(scene);

  function paint(st: CodeState): void {
    const k = stateKey(st); if (k === key) return; key = k;
    const sn = snippet(st.si), rows: string[] = [];
    let typed = st.n;
    file!.textContent = sn.file;
    sn.lines.forEach((ln, i) => {
      if (typed < 0) return;
      let left = typed, row = '';
      ln.forEach((t) => { if (left <= 0) return; const part = t[0].slice(0, left); left -= part.length; row += '<span style="color:' + t[1] + '">' + esc(part) + '</span>'; });
      rows.push(row); typed -= (sn.lens[i] ?? 0) + 1;
    });
    if (st.cur && rows.length) rows[rows.length - 1] += '<span class="cur"></span>';
    body!.innerHTML = rows.join('\n');
  }

  const timer = window.setInterval(() => {
    const now = performance.now(), dt = (now - last) / 1000; last = now;
    if (!body.offsetParent || !sceneVis || document.hidden) return; // hidden once the 3D scene takes over
    const still = opts.isPaused();
    if (!still) clock += Math.min(dt, 0.2);
    paint(codeAt(clock, still));
  }, 80);

  return { destroy() { clearInterval(timer); io?.disconnect(); } };
}
