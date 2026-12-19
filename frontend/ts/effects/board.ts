/**
 * Circuit board background: a board seen in perspective, with traces and buses receding into the distance,
 * chips with pin rows, gold plating and light running along the copper. The cursor (or a wandering light on
 * touch screens and when the mouse is idle) lights up nearby traces and speeds up the flow, always along the
 * circuit paths. Colours follow the light and dark theme.
 *
 * Ported from the approved prototype with the same drawing code and the same seeded layout. The random
 * number calls in `build` must stay in the same order or the board changes.
 */
import type { EffectOptions } from './codecard';

type Vec3 = [number, number, number];
type Pt = [number, number];
interface Palette {
  col: string[]; trace: string; chip: string; chipLine: string; add: boolean; core: string;
  glowA: readonly [string, number]; glowB: readonly [string, number]; k: number;
}
interface Path { p: Pt[]; k: number[]; cum: number[]; len: number; col: number }
interface PtK { x: number; y: number; k: number }
interface Sample { x1: number; y1: number; x2: number; y2: number; mx: number; my: number; pi: number; d: number; k: number }
interface Pulse { pi: number; d: number; v: number; len: number; dir: 1 | -1; tmp: boolean }
interface Node { x: number; y: number; c: string; ph: number; sp: number; r: number }
interface Chip { x: number; z: number; w: number; h: number; lab: string }
interface Cursor { x: number; y: number; tx: number; ty: number; sp: number; t: number; touch: boolean; init: boolean }

export interface Board {
  /** Rebuild after a theme change (and redraw once if motion is off). */
  rebuild(): void;
  /** Start or stop the animation to match `isPaused()`; draws one still frame when paused. */
  syncPause(): void;
  destroy(): void;
}

/** Flow colours are r,g,b: gold three times out of five, then green and blue. Edit MBPAL to recolour the board. */
const MBPAL: Record<'dark' | 'light', Palette> = {
  dark: { col: ['216,174,72', '216,174,72', '216,174,72', '76,195,138', '120,175,230'], trace: '70,140,160', chip: '7,10,12', chipLine: '120,165,175', add: true, core: '255,255,255', glowA: ['18,86,98', 0.34], glowB: ['216,174,72', 0.1], k: 1 },
  light: { col: ['150,104,16', '150,104,16', '150,104,16', '16,120,92', '40,100,170'], trace: '70,80,86', chip: '255,255,255', chipLine: '70,80,86', add: false, core: '30,24,10', glowA: ['150,104,16', 0.1], glowB: ['16,120,92', 0.07], k: 0.75 },
};
const MBDX = [1, 0, -1, 0], MBDZ = [0, 1, 0, -1], MBCELL = 90, MBG = 26, MBZ0 = 500;
const FADE: readonly (readonly [number, number])[] = [[1, 0.16], [0.55, 0.26], [0.25, 0.42]];

export function initBoard(opts: EffectOptions): Board {
  const cv = document.querySelector<HTMLCanvasElement>('#net');
  const cx = cv?.getContext('2d') ?? null;
  if (!cv || !cx) return { rebuild() {}, syncPause() {}, destroy() {} };
  const root = document.documentElement;
  const coarse = matchMedia('(pointer: coarse)').matches;
  const isSuspended = opts.isSuspended ?? (() => false);

  let pal: Palette = MBPAL.dark;
  const base = document.createElement('canvas');
  let hub: HTMLCanvasElement | null = null;
  let veil: CanvasGradient | null = null, top: CanvasGradient | null = null, left: CanvasGradient | null = null;
  let nodes: Node[] = [];
  let W = 0, H = 0, D = 1, hy = 0;
  let paths: Path[] = [], all: Path[] = [], samp: Sample[] = [], grid: Record<string, number[]> = {}, pul: Pulse[] = [];
  let raf = 0, spawn = 0, rzTimer = 0, touchTimer = 0, seed = 11, scrollY = window.scrollY || 0;
  const t0 = performance.now();
  let last = t0;
  const cur: Cursor = { x: 0, y: 0, tx: 0, ty: 0, sp: 0, t: -1e9, touch: false, init: false };
  const pt0: PtK = { x: 0, y: 0, k: 1 }, pt1: PtK = { x: 0, y: 0, k: 1 };
  const near: number[] = []; // reused every frame

  function mr(): number { seed = (seed * 16807) % 2147483647; return seed / 2147483647; }
  /* the board lies flat: x goes sideways, z goes away from us. This turns a spot on the board into a spot on the screen, and says how big things look there (k = 1 at the bottom edge, smaller further away) */
  function proj(x: number, z: number, o: Vec3): Vec3 { if (z < -MBZ0 * 0.3) z = -MBZ0 * 0.3; const k = 1 / (1 + z / MBZ0); o[0] = W / 2 + x * k; o[1] = hy + (H - hy) * k; o[2] = k; return o; }
  /* a random walk on the board grid: straight runs that turn left or right */
  function walk(x: number, z: number, d: number): Pt[] {
    const pts: Pt[] = [[x, z]], n = 3 + Math.floor(mr() * 5);
    for (let i = 0; i < n; i++) { const len = (2 + Math.floor(mr() * 7)) * MBG; x += MBDX[d]! * len; z += MBDZ[d]! * len; pts.push([x, z]); d = (d + (mr() < 0.5 ? 1 : 3)) % 4; }
    return pts;
  }
  /* a parallel copy of a right-angled line, shifted sideways by o units (used to make buses) */
  function lane(pts: Pt[], o: number): Pt[] {
    const n = pts.length, nx: number[] = [], ny: number[] = [], out: Pt[] = [];
    for (let i = 0; i < n - 1; i++) { const dx = pts[i + 1]![0] - pts[i]![0], dy = pts[i + 1]![1] - pts[i]![1], l = Math.hypot(dx, dy) || 1; nx.push(-dy / l); ny.push(dx / l); }
    for (let i = 0; i < n; i++) {
      const ax = (i > 0 ? nx[i - 1]! : 0) + (i < n - 1 ? nx[i]! : 0), ay = (i > 0 ? ny[i - 1]! : 0) + (i < n - 1 ? ny[i]! : 0);
      out.push([pts[i]![0] + ax * o, pts[i]![1] + ay * o]);
    }
    return out;
  }
  /* cut every corner at 45 degrees, like a real board layout */
  function bevel(pts: Pt[], r: number): Pt[] {
    const out: Pt[] = [pts[0]!];
    for (let i = 1; i < pts.length - 1; i++) {
      const a = pts[i - 1]!, b = pts[i]!, c = pts[i + 1]!;
      const l1 = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, l2 = Math.hypot(c[0] - b[0], c[1] - b[1]) || 1, k = Math.min(r, l1 * 0.45, l2 * 0.45);
      out.push([b[0] + (a[0] - b[0]) / l1 * k, b[1] + (a[1] - b[1]) / l1 * k], [b[0] + (c[0] - b[0]) / l2 * k, b[1] + (c[1] - b[1]) / l2 * k]);
    }
    out.push(pts[pts.length - 1]!);
    return out;
  }
  /* the point d pixels along a path, written into o */
  function ptAt(p: Path, d: number, o: PtK): PtK {
    const c = p.cum, n = c.length - 1;
    if (d <= 0) { o.x = p.p[0]![0]; o.y = p.p[0]![1]; o.k = p.k[0]!; return o; }
    if (d >= p.len) { o.x = p.p[n]![0]; o.y = p.p[n]![1]; o.k = p.k[n]!; return o; }
    let i = 1;
    while (i < n && c[i]! < d) i++;
    const t = (d - c[i - 1]!) / ((c[i]! - c[i - 1]!) || 1), a = p.p[i - 1]!, b = p.p[i]!;
    o.x = a[0] + (b[0] - a[0]) * t; o.y = a[1] + (b[1] - a[1]) * t; o.k = p.k[i - 1]! + (p.k[i]! - p.k[i - 1]!) * t; return o;
  }
  function stroke(p: Path, d0: number, d1: number): void {
    const lo = Math.max(0, Math.min(d0, d1)), hi = Math.min(p.len, Math.max(d0, d1));
    if (hi <= lo) return;
    ptAt(p, lo, pt0); cx!.beginPath(); cx!.moveTo(pt0.x, pt0.y);
    for (let i = 1; i < p.cum.length; i++) if (p.cum[i]! > lo && p.cum[i]! < hi) cx!.lineTo(p.p[i]![0], p.p[i]![1]);
    ptAt(p, hi, pt1); cx!.lineTo(pt1.x, pt1.y); cx!.stroke();
  }
  /* a path is given on the board (x, z). It is turned into screen points; lines wholly off screen are dropped */
  function addPath(P: Pt[], col: number): void {
    const S: Pt[] = [], K: number[] = [], q: Vec3 = [0, 0, 0], cum = [0], A: PtK = { x: 0, y: 0, k: 1 }, B: PtK = { x: 0, y: 0, k: 1 };
    let len = 0, x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9, d0 = 0;
    for (const s of P) {
      proj(s[0], s[1], q); S.push([q[0], q[1]]); K.push(q[2]);
      x0 = Math.min(x0, q[0]); x1 = Math.max(x1, q[0]); y0 = Math.min(y0, q[1]); y1 = Math.max(y1, q[1]);
    }
    if (x1 < -30 || x0 > W + 30 || y1 < -30 || y0 > H + 30) return;
    for (let i = 1; i < S.length; i++) { len += Math.hypot(S[i]![0] - S[i - 1]![0], S[i]![1] - S[i - 1]![1]); cum.push(len); }
    const path: Path = { p: S, k: K, cum, len, col }; all.push(path);
    if (len < 50) return;
    paths.push(path); const pi = paths.length - 1;
    /* short pieces of the trace, indexed by screen cell, so the cursor can find the traces near it quickly */
    for (let d = 20; ; d += 20) {
      const d1 = Math.min(d, len); ptAt(path, d0, A); ptAt(path, d1, B);
      const mx = (A.x + B.x) / 2, my = (A.y + B.y) / 2, key = Math.floor(mx / MBCELL) + ',' + Math.floor(my / MBCELL);
      (grid[key] || (grid[key] = [])).push(samp.length);
      samp.push({ x1: A.x, y1: A.y, x2: B.x, y2: B.y, mx, my, pi, d: (d0 + d1) / 2, k: (A.k + B.k) / 2 });
      d0 = d1; if (d1 >= len) break;
    }
  }

  function build(): void {
    const PA = pal = MBPAL[root.dataset.theme === 'light' ? 'light' : 'dark'], MC = PA.col;
    D = Math.min(coarse ? 1.5 : 2, window.devicePixelRatio || 1);
    W = innerWidth; H = innerHeight; seed = 11; hy = -0.34 * H;
    cv!.width = base.width = Math.max(1, Math.round(W * D)); cv!.height = base.height = Math.max(1, Math.round(H * D));
    cx!.setTransform(D, 0, 0, D, 0, 0);
    const b = base.getContext('2d')!; b.setTransform(D, 0, 0, D, 0, 0); b.clearRect(0, 0, W, H);
    paths = []; all = []; samp = []; grid = {}; pul = []; nodes = [];
    const ktop = -hy / (H - hy), zmax = MBZ0 * (1 / ktop - 1) * 1.04, zmin = -MBZ0 * 0.2, G = MBG, chips: Chip[] = [];
    let tries = 0;
    const half = (z: number): number => W * 0.58 * (1 + z / MBZ0);
    /* a random spot on the board, denser where it is far away, so the screen looks evenly filled */
    function pick(): Pt { let z: number, t = 0; do { z = zmin + mr() * (zmax - zmin); } while (mr() > (1 + z / MBZ0) / (1 + zmax / MBZ0) && ++t < 40); return [Math.round((mr() * 2 - 1) * half(z) / G) * G, Math.round(z / G) * G]; }
    const nChip = W < 700 ? 6 : 12;
    while (chips.length < nChip && tries++ < 200) {
      const q = pick(), w = (3 + Math.floor(mr() * 3)) * G, h = (3 + Math.floor(mr() * 3)) * G, pad = G * 4;
      if (chips.some((c) => q[0] < c.x + c.w + pad && q[0] + w + pad > c.x && q[1] < c.z + c.h + pad && q[1] + h + pad > c.z)) continue;
      chips.push({ x: q[0], z: q[1], w, h, lab: 'U' + (chips.length + 1) });
    }
    /* buses leave each chip on most sides */
    chips.forEach((c) => {
      for (let side = 0; side < 4; side++) {
        if (mr() < 0.2) continue;
        const lanes = 2 + Math.floor(mr() * 4), col = Math.floor(mr() * MC.length);
        const sx = side === 0 ? c.x + c.w : side === 2 ? c.x : c.x + Math.round(c.w / 2 / G) * G;
        const sz = side === 1 ? c.z + c.h : side === 3 ? c.z : c.z + Math.round(c.h / 2 / G) * G;
        const pts = walk(sx, sz, side);
        for (let l = 0; l < lanes; l++) addPath(bevel(lane(pts, (l - (lanes - 1) / 2) * 6), 9), col);
      }
    });
    /* extra single traces and small buses across the board */
    const nFree = Math.min(260, Math.round(W * 0.16));
    for (let i = 0; i < nFree; i++) {
      const p2 = pick(), pts2 = walk(p2[0], p2[1], Math.floor(mr() * 4)), ln2 = mr() < 0.35 ? 2 + Math.floor(mr() * 3) : 1, col2 = Math.floor(mr() * MC.length);
      for (let k = 0; k < ln2; k++) addPath(bevel(lane(pts2, (k - (ln2 - 1) / 2) * 6), 9), col2);
    }
    /* the still layer, drawn once per resize or theme change. Things far away are small, dim and fine, things close are bright and thick */
    const glow = (x: number, y: number, r: number, g: readonly [string, number]): void => { const gr = b.createRadialGradient(x, y, 0, x, y, r); gr.addColorStop(0, 'rgba(' + g[0] + ',' + g[1] + ')'); gr.addColorStop(1, 'rgba(' + g[0] + ',0)'); b.fillStyle = gr; b.fillRect(0, 0, W, H); };
    glow(W * 0.15, H * 0.05, Math.max(W, H) * 0.7, PA.glowA); glow(W * 0.9, H * 0.95, Math.max(W, H) * 0.6, PA.glowB);
    b.lineJoin = 'round'; b.lineCap = 'round';
    const P = (x: number, z: number): Vec3 => proj(x, z, [0, 0, 0]);
    /* the board surface: a fine grid of lines and via dots in perspective, so the traces sit on something instead of floating on black */
    {
      b.lineWidth = 0.6;
      for (let gz = zmin; gz < zmax; gz += G * 4) {
        const q = P(0, gz), kk = q[2]; b.strokeStyle = 'rgba(' + PA.trace + ',' + (0.16 * (0.3 + 0.7 * kk) * PA.k).toFixed(3) + ')';
        b.beginPath(); b.moveTo(0, q[1]); b.lineTo(W, q[1]); b.stroke();
      }
      for (let gx = -W * 1.2; gx <= W * 1.2; gx += G * 4) {
        const q = P(gx, zmin), e = P(gx, zmax); b.strokeStyle = 'rgba(' + PA.trace + ',' + (0.14 * PA.k).toFixed(3) + ')';
        b.beginPath(); b.moveTo(q[0], q[1]); b.lineTo(e[0], e[1]); b.stroke();
      }
      b.fillStyle = 'rgba(' + MC[0] + ',' + (0.4 * PA.k).toFixed(3) + ')';
      for (let gz = zmin; gz < zmax; gz += G * 4) for (let gx = -W * 1.2; gx <= W * 1.2; gx += G * 4) {
        const q = P(gx, gz); if (q[0] < 0 || q[0] > W || q[1] < 0 || q[1] > H) continue;
        b.beginPath(); b.arc(q[0], q[1], Math.max(0.5, 1.2 * q[2]), 0, 7); b.fill();
      }
    }
    const poly = (a: Vec3[]): void => { b.beginPath(); b.moveTo(a[0]![0], a[0]![1]); for (let m = 1; m < a.length; m++) b.lineTo(a[m]![0], a[m]![1]); b.closePath(); };
    const seg = (a: ArrayLike<number>, c: ArrayLike<number>): void => { b.beginPath(); b.moveTo(a[0]!, a[1]!); b.lineTo(c[0]!, c[1]!); b.stroke(); };
    all.forEach((p) => {
      const c = MC[p.col]!;
      for (let j = 0; j < p.p.length - 1; j++) {
        const kk = (p.k[j]! + p.k[j + 1]!) / 2, a = (0.25 + 0.75 * Math.pow(kk, 0.8)) * PA.k, s0 = p.p[j]!, s1 = p.p[j + 1]!;
        b.shadowBlur = 0; b.lineWidth = Math.max(0.5, 1.6 * kk); b.strokeStyle = 'rgba(' + PA.trace + ',' + (0.3 * a).toFixed(3) + ')'; seg(s0, s1);
        b.shadowColor = 'rgba(' + c + ',.8)'; b.shadowBlur = kk > 0.4 ? 9 * kk : 0; b.lineWidth = Math.max(0.5, 1.9 * kk); b.strokeStyle = 'rgba(' + c + ',' + (0.8 * a).toFixed(3) + ')'; seg(s0, s1);
      }
    });
    b.shadowBlur = 0;
    /* chips, far ones first. Each has a top face, a front edge, a fine grid on the die and rows of pins */
    chips.sort((a, c) => c.z - a.z);
    chips.forEach((c) => {
      const x0 = c.x, z0 = c.z, x1 = c.x + c.w, z1 = c.z + c.h, A = P(x0, z0), B = P(x1, z0), C = P(x1, z1), Dd = P(x0, z1), kk = A[2], th = 9 * kk, ins = 14;
      if (Math.max(A[0], B[0], C[0], Dd[0]) < -60 || Math.min(A[0], B[0], C[0], Dd[0]) > W + 60 || Math.max(A[1], B[1], C[1], Dd[1]) < -60 || Math.min(A[1], B[1], C[1], Dd[1]) > H + 60) return;
      const fa = 0.35 + 0.65 * Math.pow(kk, 0.8);
      b.shadowBlur = 0; b.fillStyle = 'rgba(' + PA.chip + ',' + (0.92 * fa).toFixed(2) + ')'; b.strokeStyle = 'rgba(' + PA.chipLine + ',' + (0.5 * fa).toFixed(2) + ')'; b.lineWidth = 1;
      poly([A, B, [B[0], B[1] + th, 0], [A[0], A[1] + th, 0]]); b.fill(); b.stroke();
      b.fillStyle = 'rgba(0,0,0,.28)'; b.fill();
      b.fillStyle = 'rgba(' + PA.chip + ',' + (0.92 * fa).toFixed(2) + ')'; poly([A, B, C, Dd]); b.fill(); b.stroke();
      b.strokeStyle = 'rgba(' + PA.chipLine + ',' + (0.24 * fa).toFixed(2) + ')';
      for (let n = 1; n < 4; n++) { let s = ins + n * (c.h - 2 * ins) / 4; seg(P(x0 + ins, z0 + s), P(x1 - ins, z0 + s)); s = ins + n * (c.w - 2 * ins) / 4; seg(P(x0 + s, z0 + ins), P(x0 + s, z1 - ins)); }
      b.shadowColor = 'rgba(' + MC[0] + ',.9)'; b.shadowBlur = 5 * kk; b.strokeStyle = 'rgba(' + MC[0] + ',' + (0.85 * fa).toFixed(2) + ')'; b.lineWidth = Math.max(0.8, 3 * kk);
      for (let s = 10; s < c.w - 6; s += 16) { seg(P(x0 + s, z0), P(x0 + s, z0 - 8)); seg(P(x0 + s, z1), P(x0 + s, z1 + 8)); }
      for (let s = 10; s < c.h - 6; s += 16) { seg(P(x0, z0 + s), P(x0 - 8, z0 + s)); seg(P(x1, z0 + s), P(x1 + 8, z0 + s)); }
      b.shadowBlur = 0;
      /* silkscreen: a part number and a pin-1 dot on the die, drawn small and flat like printed ink */
      if (kk > 0.3) {
        const fs = Math.max(7, 12 * kk), p1 = P(x0 + ins + 6, z0 + ins + 6);
        b.font = fs.toFixed(1) + 'px "Geist Mono", ui-monospace, monospace'; b.fillStyle = 'rgba(' + MC[0] + ',' + (0.55 * fa).toFixed(2) + ')';
        const tc = P((x0 + x1) / 2, (z0 + z1) / 2); b.textAlign = 'center'; b.textBaseline = 'middle'; b.fillText(c.lab, tc[0], tc[1]);
        b.beginPath(); b.arc(p1[0], p1[1], Math.max(1.2, 2.4 * kk), 0, 7); b.fill();
      }
    });
    /* bright solder nodes at line ends and some corners. Some of them twinkle */
    all.forEach((p) => {
      for (let j = 0; j < p.p.length; j++) {
        const end = j === 0 || j === p.p.length - 1, q2 = p.p[j]!, kk = p.k[j]!, cc = MC[p.col]!;
        if (!end && mr() > 0.1) continue;
        if (q2[0] < 4 || q2[1] < 4 || q2[0] > W - 4 || q2[1] > H - 4) continue;
        b.shadowColor = 'rgba(' + cc + ',.95)'; b.shadowBlur = 12 * kk;
        b.strokeStyle = 'rgba(' + cc + ',' + (0.8 * PA.k * (0.3 + 0.7 * kk)).toFixed(2) + ')'; b.lineWidth = Math.max(0.6, 1.2 * kk); b.beginPath(); b.arc(q2[0], q2[1], 1.6 + 2.6 * kk, 0, 7); b.stroke();
        b.fillStyle = 'rgba(' + cc + ',' + Math.min(1, 0.4 + 0.9 * kk).toFixed(2) + ')'; b.beginPath(); b.arc(q2[0], q2[1], 0.7 + 1.5 * kk, 0, 7); b.fill();
        if (nodes.length < 80 && mr() < 0.5) nodes.push({ x: q2[0], y: q2[1], c: cc, ph: mr() * 6.28, sp: 0.8 + mr() * 1.6, r: 4 + kk * 9 });
      }
    });
    b.shadowBlur = 0;
    /* out-of-focus light: big soft orbs near the viewer, tiny bright specks in the distance */
    const orb = (x: number, y: number, r: number, c: string, a: number): void => { const gr = b.createRadialGradient(x, y, 0, x, y, r); gr.addColorStop(0, 'rgba(' + c + ',' + a.toFixed(3) + ')'); gr.addColorStop(1, 'rgba(' + c + ',0)'); b.fillStyle = gr; b.beginPath(); b.arc(x, y, r, 0, 7); b.fill(); };
    for (let i = 0; i < 9; i++) orb(mr() * W, H * (0.6 + mr() * 0.5), 24 + mr() * 60, i % 3 ? MC[0]! : MC[3]!, 0.16 * PA.k);
    for (let i = 0; i < 26; i++) { const sx2 = mr() * W, sy2 = mr() * H * 0.7, sr = 1.4 + mr() * 2.2; orb(sx2, sy2, sr * 4, MC[0]!, 0.5 * PA.k); }
    /* a soft dark centre keeps text readable while the edges stay lively, and the far end fades into haze */
    veil = cx!.createRadialGradient(W / 2, H / 2, Math.min(W, H) * 0.12, W / 2, H / 2, Math.max(W, H) * 0.78);
    veil.addColorStop(0, 'rgba(0,0,0,.8)'); veil.addColorStop(0.55, 'rgba(0,0,0,.52)'); veil.addColorStop(1, 'rgba(0,0,0,0)');
    top = cx!.createLinearGradient(0, 0, 0, H * 0.45); top.addColorStop(0, 'rgba(0,0,0,.55)'); top.addColorStop(1, 'rgba(0,0,0,0)');
    left = cx!.createLinearGradient(0, 0, W * 0.62, 0); left.addColorStop(0, 'rgba(0,0,0,.6)'); left.addColorStop(1, 'rgba(0,0,0,0)');
    /* a glow under the hero chip. It lives on its own layer so it can scroll away with the chip */
    hub = null;
    const sc = document.querySelector<HTMLElement>('#scene'), sr = sc && sc.getBoundingClientRect();
    if (sr && W >= 900 && sr.width > 200) {
      hub = document.createElement('canvas'); hub.width = base.width; hub.height = base.height;
      const h2 = hub.getContext('2d')!, hx = sr.left + sr.width / 2, hyy = sr.top + (window.scrollY || 0) + sr.height * 0.54, rx = sr.width * 0.34;
      h2.setTransform(D, 0, 0, D, 0, 0); h2.lineCap = 'round'; h2.lineJoin = 'round';
      const hg = h2.createRadialGradient(hx, hyy, 0, hx, hyy, rx * 1.6); hg.addColorStop(0, 'rgba(' + MC[0] + ',' + (0.22 * PA.k).toFixed(3) + ')'); hg.addColorStop(1, 'rgba(' + MC[0] + ',0)');
      h2.save(); h2.translate(hx, hyy); h2.scale(1, 0.55); h2.translate(-hx, -hyy); h2.fillStyle = hg; h2.beginPath(); h2.arc(hx, hyy, rx * 1.6, 0, 7); h2.fill(); h2.restore();
    }
    const n0 = Math.min(120, Math.round(paths.length * 0.7));
    for (let i = 0; i < n0 && paths.length; i++) {
      const pi = Math.floor(Math.random() * paths.length);
      pul.push({ pi, d: Math.random() * paths[pi]!.len, v: 55 + Math.random() * 95, len: 60 + Math.random() * 80, dir: Math.random() < 0.5 ? 1 : -1, tmp: false });
    }
  }

  function draw(now: number, dt: number, animate: boolean): void {
    const MC = pal.col, PK = pal.k;
    cx!.setTransform(D, 0, 0, D, 0, 0);
    cx!.globalCompositeOperation = 'source-over'; cx!.clearRect(0, 0, W, H); cx!.drawImage(base, 0, 0, W, H);
    if (animate && paths.length) {
      const virt = coarse ? !cur.touch : (now - cur.t > 3500);
      let tx: number, ty: number;
      if (virt) { const s = now - t0; tx = W * (0.5 + 0.4 * Math.sin(s * 0.00021)); ty = H * (0.5 + 0.36 * Math.sin(s * 0.00033 + 1.1)); cur.sp = 0.55; }
      else { tx = cur.tx; ty = cur.ty; cur.sp = Math.max(0, cur.sp - dt * 2.2); }
      if (!cur.init) { cur.x = tx; cur.y = ty; cur.init = true; }
      const kf = 1 - Math.exp(-dt * (virt ? 3 : 14));
      cur.x += (tx - cur.x) * kf; cur.y += (ty - cur.y) * kf;
      const R = W < 700 ? 120 : 170;
      near.length = 0;
      cx!.globalCompositeOperation = pal.add ? 'lighter' : 'source-over'; cx!.lineCap = 'round'; cx!.lineJoin = 'round';
      /* traces near the cursor glow, brightest closest to it */
      for (let gx = Math.floor((cur.x - R) / MBCELL); gx <= Math.floor((cur.x + R) / MBCELL); gx++) for (let gy = Math.floor((cur.y - R) / MBCELL); gy <= Math.floor((cur.y + R) / MBCELL); gy++) {
        const cell = grid[gx + ',' + gy]; if (!cell) continue;
        for (let j = 0; j < cell.length; j++) {
          const sm = samp[cell[j]!]!, dd = Math.hypot(sm.mx - cur.x, sm.my - cur.y); if (dd >= R) continue;
          const kk = 1 - dd / R; near.push(cell[j]!);
          cx!.strokeStyle = 'rgba(' + MC[paths[sm.pi]!.col] + ',' + (kk * kk * 0.75 * PK * (0.5 + cur.sp * 0.5)).toFixed(3) + ')';
          cx!.lineWidth = (1.2 + kk * 2.4) * (0.45 + 0.75 * sm.k); cx!.beginPath(); cx!.moveTo(sm.x1, sm.y1); cx!.lineTo(sm.x2, sm.y2); cx!.stroke();
        }
      }
      /* new bright pulses start on the traces under the cursor */
      spawn -= dt;
      if (spawn <= 0 && near.length && pul.length < 170) {
        spawn = virt ? 0.28 : 0.05 + (1 - cur.sp) * 0.25;
        const sm = samp[near[Math.floor(Math.random() * near.length)]!]!;
        pul.push({ pi: sm.pi, d: sm.d, v: 240 + Math.random() * 120, len: 90, dir: Math.random() < 0.5 ? 1 : -1, tmp: true });
      }
      for (let i = pul.length - 1; i >= 0; i--) {
        const u = pul[i]!, p = paths[u.pi]!; ptAt(p, u.d, pt0);
        let boost = 1, hk = 0; const kh = pt0.k;
        const ddx = pt0.x - cur.x, ddy = pt0.y - cur.y, d2 = ddx * ddx + ddy * ddy;
        if (d2 < R * R) { hk = 1 - Math.sqrt(d2) / R; boost = 1 + hk * 2.2; }
        u.d += u.dir * u.v * boost * (0.35 + 0.65 * kh) * dt;
        if (u.dir > 0 ? u.d - u.len > p.len : u.d + u.len < 0) {
          if (u.tmp) { pul.splice(i, 1); continue; }
          u.pi = Math.floor(Math.random() * paths.length); u.dir = Math.random() < 0.5 ? 1 : -1; u.d = u.dir > 0 ? 0 : paths[u.pi]!.len; continue;
        }
        const col = MC[p.col], a = (u.tmp ? 1 : 0.8) * (0.55 + hk * 0.45) * PK;
        cx!.lineWidth = (1.7 + hk * 1.2) * (0.45 + 0.75 * kh);
        const tl = u.len * (0.35 + 0.65 * kh);
        for (let f = 0; f < FADE.length; f++) { cx!.strokeStyle = 'rgba(' + col + ',' + (FADE[f]![1] * a).toFixed(3) + ')'; stroke(p, u.d - u.dir * tl * FADE[f]![0], u.d); }
        ptAt(p, u.d, pt0);
        cx!.fillStyle = 'rgba(' + col + ',' + ((0.14 + hk * 0.2) * PK).toFixed(3) + ')'; cx!.beginPath(); cx!.arc(pt0.x, pt0.y, (5 + hk * 5) * (0.4 + 0.8 * kh), 0, 7); cx!.fill();
        cx!.fillStyle = 'rgba(' + pal.core + ',' + (0.7 * a).toFixed(3) + ')'; cx!.beginPath(); cx!.arc(pt0.x, pt0.y, (1.6 + hk * 1.4) * (0.5 + 0.7 * kh), 0, 7); cx!.fill();
      }
      /* bright nodes twinkle */
      for (let i = 0; i < nodes.length; i++) {
        const u = nodes[i]!, a = 0.5 + 0.5 * Math.sin(now * 0.001 * u.sp + u.ph);
        cx!.fillStyle = 'rgba(' + u.c + ',' + ((0.05 + a * 0.13) * PK).toFixed(3) + ')'; cx!.beginPath(); cx!.arc(u.x, u.y, u.r, 0, 7); cx!.fill();
        cx!.fillStyle = 'rgba(' + pal.core + ',' + ((0.25 + a * 0.45) * PK).toFixed(3) + ')'; cx!.beginPath(); cx!.arc(u.x, u.y, 1.6, 0, 7); cx!.fill();
      }
    }
    cx!.globalCompositeOperation = 'destination-out'; cx!.fillStyle = veil!; cx!.fillRect(0, 0, W, H); cx!.fillStyle = top!; cx!.fillRect(0, 0, W, H * 0.45); if (W >= 900) { cx!.fillStyle = left!; cx!.fillRect(0, 0, W * 0.62, H); } cx!.globalCompositeOperation = 'source-over';
    /* the glow goes on after the veil so the dark centre doesn't wash it out; it rides up with the hero chip as the page scrolls */
    if (hub) { const sy = scrollY, fa2 = Math.max(0, 1 - sy / (H * 0.8)); if (fa2 > 0) { cx!.globalAlpha = fa2 * (0.85 + 0.15 * Math.sin(now * 0.0016)); cx!.drawImage(hub, 0, -sy, W, H); cx!.globalAlpha = 1; } }
  }

  function loop(now: number): void {
    raf = requestAnimationFrame(loop);
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    if (document.hidden || isSuspended()) return;
    draw(now, dt, true);
  }
  function stop(): void { cancelAnimationFrame(raf); raf = 0; }
  function start(): void { stop(); if (document.hidden) return; last = performance.now(); raf = requestAnimationFrame(loop); }
  function syncPause(): void { stop(); if (opts.isPaused()) draw(performance.now(), 0, false); else start(); }
  function rebuild(): void { build(); if (opts.isPaused()) draw(performance.now(), 0, false); }

  function onPointer(e: PointerEvent): void {
    if (e.pointerType === 'touch') { cur.touch = true; clearTimeout(touchTimer); touchTimer = window.setTimeout(() => { cur.touch = false; }, 1500); }
    cur.tx = e.clientX; cur.ty = e.clientY; cur.t = performance.now(); cur.sp = 1;
  }
  function onResize(): void {
    clearTimeout(rzTimer);
    rzTimer = window.setTimeout(() => { if (innerWidth !== W || Math.abs(innerHeight - H) > 150) rebuild(); }, 150);
  }
  /* no animation work while the tab is hidden; picks up again, with a fresh clock, when it is shown */
  function onVisibility(): void { if (document.hidden) stop(); else if (!opts.isPaused()) start(); }
  function onScroll(): void { scrollY = window.scrollY || 0; }

  addEventListener('pointermove', onPointer, { passive: true });
  addEventListener('pointerdown', onPointer, { passive: true });
  addEventListener('resize', onResize);
  addEventListener('scroll', onScroll, { passive: true });
  document.addEventListener('visibilitychange', onVisibility);
  build();
  /* the hero scene has no size yet when the board is first built, so the glow under the chip is built again once it does */
  let ro: ResizeObserver | null = null, roTimer = 0;
  const sc = document.querySelector<HTMLElement>('#scene');
  if (sc && 'ResizeObserver' in window) {
    let w0 = 0;
    ro = new ResizeObserver(() => { const w = sc.clientWidth; if (w === w0) return; w0 = w; clearTimeout(roTimer); roTimer = window.setTimeout(rebuild, 200); });
    ro.observe(sc);
  }

  return {
    rebuild, syncPause,
    destroy() {
      stop(); ro?.disconnect(); clearTimeout(rzTimer); clearTimeout(touchTimer); clearTimeout(roTimer);
      removeEventListener('pointermove', onPointer); removeEventListener('pointerdown', onPointer);
      removeEventListener('resize', onResize); removeEventListener('scroll', onScroll);
      document.removeEventListener('visibilitychange', onVisibility);
    },
  };
}
