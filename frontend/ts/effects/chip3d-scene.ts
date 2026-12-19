/**
 * The 3D hero scene: a microchip on a circuit board (three.js r128). This file is only ever loaded through a
 * dynamic import from chip3d.ts, so three.js and this code stay out of the main bundle.
 *
 * Ported from the approved prototype; the tuning constants in `draw` (turn tx*0.32, tilt ty*0.22, slide 0.12/0.08,
 * swell near*0.025, smoothing dt*5) are unchanged.
 */
import {
  ACESFilmicToneMapping, AdditiveBlending, BoxGeometry, CanvasTexture, Color, CurvePath, DirectionalLight, EdgesGeometry,
  ExtrudeGeometry, Group, HemisphereLight, LineBasicMaterial, LineCurve3, LineSegments, Mesh, MeshBasicMaterial,
  MeshPhysicalMaterial, MeshStandardMaterial, PerspectiveCamera, PlaneGeometry, PointLight, RingGeometry, Scene, Shape,
  Sprite, SpriteMaterial, TubeGeometry, Vector3, WebGLRenderer, sRGBEncoding,
} from 'three';
import { codeAt, snippet, stateKey } from './codecard';
import type { CodeState, EffectOptions } from './codecard';

export interface ChipScene {
  /** Start or stop the loop to match `isPaused()`; draws one still frame when paused. */
  syncPause(): void;
  /** Draw once now if motion is off (after a theme change). */
  redraw(): void;
  destroy(): void;
}

interface Pulse { s: Sprite; path: CurvePath<Vector3>; u: number; v: number; out: boolean }

const MONO = '"Geist Mono", ui-monospace, Menlo, monospace';
const col = (h: number): Color => new Color(h).convertSRGBToLinear();

function rrect(x: CanvasRenderingContext2D, X: number, y: number, w: number, h: number, r: number): void {
  x.beginPath(); x.moveTo(X + r, y); x.arcTo(X + w, y, X + w, y + h, r); x.arcTo(X + w, y + h, X, y + h, r); x.arcTo(X, y + h, X, y, r); x.arcTo(X, y, X + w, y, r); x.closePath();
}
function rshape(w: number, h: number, r: number): Shape {
  const s = new Shape(), x = -w / 2, y = -h / 2;
  s.moveTo(x + r, y); s.lineTo(x + w - r, y); s.quadraticCurveTo(x + w, y, x + w, y + r);
  s.lineTo(x + w, y + h - r); s.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  s.lineTo(x + r, y + h); s.quadraticCurveTo(x, y + h, x, y + h - r);
  s.lineTo(x, y + r); s.quadraticCurveTo(x, y, x + r, y); return s;
}

/** Returns null when WebGL cannot start, so the flat hero stays in place. */
export function createChipScene(opts: EffectOptions): ChipScene | null {
  const holder = document.querySelector<HTMLElement>('#scene');
  if (!holder) return null;
  let renderer: WebGLRenderer;
  try { renderer = new WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'low-power' }); } catch { return null; }
  const root = document.documentElement;
  const isSuspended = opts.isSuspended ?? (() => false);
  const owned: { dispose(): void }[] = []; // everything with GPU memory, released in destroy()
  const own = <T extends { dispose(): void }>(x: T): T => { owned.push(x); return x; };

  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, innerWidth < 700 ? 1.5 : 2));
  renderer.setClearColor(0x000000, 0);
  renderer.outputEncoding = sRGBEncoding; renderer.toneMapping = ACESFilmicToneMapping; renderer.toneMappingExposure = 1.1;
  const canvas = renderer.domElement;
  canvas.setAttribute('aria-hidden', 'true');
  canvas.style.cssText = 'position:absolute;left:0;top:0;width:100%;height:100%';
  holder.appendChild(canvas);

  const sc = new Scene(), cam = new PerspectiveCamera(35, 1, 0.1, 100);
  sc.add(new HemisphereLight(col(0xf0e6d0), col(0x1a1a22), 0.75));
  const key = new DirectionalLight(col(0xffffff), 0.85); key.position.set(3, 6, 9); sc.add(key);
  const rim = new DirectionalLight(col(0xffe2a8), 0.6); rim.position.set(-5, 2, -4); sc.add(rim);
  const core = new PointLight(col(0xd8ae48), 1.6, 12); core.position.set(0, 0, 2.2);
  const g = new Group(); sc.add(g);
  /* the circuit board lies back like a desk seen from above, turned a little */
  const board = new Group(); board.rotation.set(-0.82, 0, 0.6); board.scale.setScalar(0.9); g.add(board); board.add(core);

  function tex(w: number, h: number, paint: (x: CanvasRenderingContext2D, w: number, h: number) => void): CanvasTexture {
    const c = document.createElement('canvas'); c.width = w; c.height = h; paint(c.getContext('2d')!, w, h);
    const t = own(new CanvasTexture(c)); t.encoding = sRGBEncoding; t.anisotropy = 8; return t;
  }
  /* board: a dot grid that fades out, so it has no hard edge */
  const boardTex = tex(1024, 1024, (x, w) => {
    const fade = x.createRadialGradient(w / 2, w / 2, 0, w / 2, w / 2, w / 2);
    fade.addColorStop(0, 'rgba(40,40,46,.95)'); fade.addColorStop(0.55, 'rgba(26,26,30,.6)'); fade.addColorStop(1, 'rgba(11,15,20,0)');
    x.fillStyle = fade; x.fillRect(0, 0, w, w);
    for (let i = 16; i < w; i += 32) for (let j = 16; j < w; j += 32) {
      const d = Math.hypot(i - w / 2, j - w / 2) / (w / 2); if (d > 1) continue;
      x.fillStyle = 'rgba(180,184,192,' + (0.35 * (1 - d)).toFixed(3) + ')'; x.fillRect(i - 1.5, j - 1.5, 3, 3);
    }
  });
  const plate = new Mesh(own(new PlaneGeometry(7.4, 7.4)), own(new MeshBasicMaterial({ map: boardTex, transparent: true, depthWrite: false, toneMapped: false })));
  board.add(plate);
  /* chip body, gold pins and a glowing die on top */
  const chip = new Mesh(
    own(new ExtrudeGeometry(rshape(2, 2, 0.16), { depth: 0.3, bevelEnabled: true, bevelThickness: 0.05, bevelSize: 0.05, bevelSegments: 3, curveSegments: 8 })),
    own(new MeshPhysicalMaterial({ color: col(0x1c1a14), roughness: 0.4, metalness: 0.55, clearcoat: 1, clearcoatRoughness: 0.22 })));
  chip.position.z = 0.1; board.add(chip);
  const dieTex = tex(512, 512, (x, w) => {
    const bg = x.createLinearGradient(0, 0, w, w); bg.addColorStop(0, '#4A3A10'); bg.addColorStop(1, '#121215');
    rrect(x, 8, 8, w - 16, w - 16, 40); x.fillStyle = bg; x.fill();
    x.strokeStyle = 'rgba(216,174,72,.85)'; x.lineWidth = 6; x.stroke();
    x.strokeStyle = 'rgba(210,214,220,.22)'; x.lineWidth = 2;
    for (let i = 72; i < w - 60; i += 46) { x.beginPath(); x.moveTo(i, 48); x.lineTo(i, w - 48); x.stroke(); x.beginPath(); x.moveTo(48, i); x.lineTo(w - 48, i); x.stroke(); }
    const cells = [[118, 118], [302, 164], [164, 302], [348, 348], [118, 348], [348, 118]] as const;
    cells.forEach((c, k) => { x.fillStyle = k % 2 ? 'rgba(216,174,72,.35)' : 'rgba(210,214,220,.35)'; x.fillRect(c[0], c[1], 42, 42); });
    const glow = x.createRadialGradient(w / 2, w / 2, 10, w / 2, w / 2, 170); glow.addColorStop(0, 'rgba(216,174,72,.45)'); glow.addColorStop(1, 'rgba(216,174,72,0)');
    x.fillStyle = glow; x.fillRect(0, 0, w, w);
    x.fillStyle = '#EBCB7A'; x.font = '700 120px ' + MONO; x.textAlign = 'center'; x.textBaseline = 'middle'; x.fillText('</>', w / 2, w / 2 + 6);
  });
  const die = new Mesh(own(new PlaneGeometry(1.62, 1.62)), own(new MeshBasicMaterial({ map: dieTex, transparent: true, toneMapped: false })));
  die.position.z = 0.462; board.add(die);
  const pinMat = own(new MeshStandardMaterial({ color: col(0xd8ae48), roughness: 0.3, metalness: 0.7, emissive: col(0x3a2a06) }));
  const pinGeo = own(new BoxGeometry(0.24, 0.08, 0.05)), PIN = [-0.84, -0.6, -0.36, -0.12, 0.12, 0.36, 0.6, 0.84];
  /* traces leave each pin, bend 45 degrees and end in a via, like a real board */
  const traces: CurvePath<Vector3>[] = [], traceMat = own(new MeshBasicMaterial({ color: col(0xa89358), transparent: true, opacity: 0.55, toneMapped: false }));
  const viaGeo = own(new RingGeometry(0.045, 0.085, 20)), viaMat = own(new MeshBasicMaterial({ color: col(0xd8ae48), transparent: true, opacity: 0.8, toneMapped: false }));
  let seed = 7; const rnd = (): number => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  for (let side = 0; side < 4; side++) {
    const ang = side * Math.PI / 2, ca = Math.cos(ang), sa = Math.sin(ang);
    PIN.forEach((o) => {
      const pin = new Mesh(pinGeo, pinMat);
      pin.position.set(1.17 * ca - o * sa, 1.17 * sa + o * ca, 0.04); pin.rotation.z = ang; board.add(pin);
      const sg = Math.abs(o) < 0.2 ? 0 : (o > 0 ? 1 : -1), a = 0.18 + rnd() * 0.45, d = sg ? 0.2 + Math.abs(o) * 0.7 : 0;
      const end = Math.max(1.29 + a + d + 0.25, 2.1 + rnd() * 0.8);
      const raw = [[1.29, o], [1.29 + a, o], [1.29 + a + d, o + sg * d], [end, o + sg * d]] as const;
      const path = new CurvePath<Vector3>();
      let last: Vector3 | null = null;
      for (const p of raw) {
        const v = new Vector3(p[0] * ca - p[1] * sa, p[0] * sa + p[1] * ca, 0.012);
        if (last && last.distanceTo(v) > 0.001) path.add(new LineCurve3(last, v));
        last = v;
      }
      board.add(new Mesh(own(new TubeGeometry(path, 24, 0.014, 4, false)), traceMat));
      const via = new Mesh(viaGeo, viaMat); if (last) via.position.copy(last); board.add(via);
      traces.push(path);
    });
  }
  /* data pulses: small bright dots running out of and into the chip */
  const glowTex = tex(128, 128, (x, w) => { const r = x.createRadialGradient(w / 2, w / 2, 0, w / 2, w / 2, w / 2); r.addColorStop(0, 'rgba(255,255,255,1)'); r.addColorStop(0.25, 'rgba(255,255,255,.55)'); r.addColorStop(1, 'rgba(255,255,255,0)'); x.fillStyle = r; x.fillRect(0, 0, w, w); });
  const pulses: Pulse[] = [];
  for (let k = 0; k < 14; k++) {
    const amber = k % 3 === 0;
    const sp = new Sprite(own(new SpriteMaterial({ map: glowTex, color: col(amber ? 0xebcb7a : 0xeef0f3), transparent: true, depthWrite: false, blending: AdditiveBlending, toneMapped: false })));
    sp.scale.setScalar(amber ? 0.34 : 0.28); board.add(sp);
    pulses.push({ s: sp, path: traces[(k * 5) % traces.length]!, u: rnd(), v: 0.18 + rnd() * 0.22, out: rnd() > 0.35 });
  }
  const halo = new Sprite(own(new SpriteMaterial({ map: glowTex, color: col(0xa8791f), transparent: true, depthWrite: false, blending: AdditiveBlending, opacity: 0.6, toneMapped: false })));
  halo.scale.setScalar(4.6); halo.position.z = 0.02; board.add(halo);
  /* a floating code window that types its own snippets, and a wireframe data block */
  const codeCv = document.createElement('canvas'); codeCv.width = 640; codeCv.height = 400;
  const codeTex = own(new CanvasTexture(codeCv)); codeTex.encoding = sRGBEncoding; codeTex.anisotropy = 8;
  const codeCx = codeCv.getContext('2d')!;
  let codeKey = '';
  if (document.fonts?.load) document.fonts.load('500 29px "Geist Mono"').then(() => { codeKey = ''; }, () => {});
  function paintCode(st: CodeState): void {
    const k = stateKey(st); if (k === codeKey) return; codeKey = k;
    const x = codeCx, w = 640, h = 400, sn = snippet(st.si);
    x.clearRect(0, 0, w, h);
    rrect(x, 4, 4, w - 8, h - 8, 28); x.fillStyle = 'rgba(15,22,30,.95)'; x.fill(); x.strokeStyle = 'rgba(255,255,255,.22)'; x.lineWidth = 3; x.stroke();
    x.fillStyle = 'rgba(255,255,255,.06)'; x.fillRect(6, 6, w - 12, 58);
    ['#D8AE48', '#B9B2A3', '#6B6454'].forEach((c, i) => { x.fillStyle = c; x.beginPath(); x.arc(42 + i * 32, 35, 9, 0, 7); x.fill(); });
    x.textAlign = 'left'; x.font = '500 24px ' + MONO; x.fillStyle = '#A39D90'; x.fillText(sn.file, 160, 43);
    x.font = '500 29px ' + MONO;
    let typed = st.n, curX = 70, curY = 118;
    sn.lines.forEach((ln, i) => {
      if (typed < 0) return;
      const y = 118 + i * 54; let cx = 70, left = typed;
      x.fillStyle = 'rgba(180,184,192,.4)'; x.fillText(String(i + 1), 30, y);
      ln.forEach((t) => { if (left <= 0) return; const part = t[0].slice(0, left); left -= part.length; x.fillStyle = t[1]; x.fillText(part, cx, y); cx += x.measureText(part).width; });
      curX = cx; curY = y; typed -= (sn.lens[i] ?? 0) + 1;
    });
    if (st.cur) { x.fillStyle = '#D8AE48'; x.fillRect(curX + 3, curY - 24, 14, 30); }
    codeTex.needsUpdate = true;
  }
  const code = new Mesh(own(new PlaneGeometry(1.9, 1.19)), own(new MeshBasicMaterial({ map: codeTex, transparent: true, depthWrite: false, toneMapped: false })));
  code.position.set(-1.45, 1.75, 1.1); code.rotation.set(-0.08, 0.32, 0.04); g.add(code);
  const cube = new Group(); cube.position.set(1.95, 1.7, 0.4); g.add(cube);
  cube.add(new LineSegments(own(new EdgesGeometry(new BoxGeometry(0.62, 0.62, 0.62))), own(new LineBasicMaterial({ color: col(0xd8ae48), transparent: true, opacity: 0.9, toneMapped: false }))));
  cube.add(new Mesh(own(new BoxGeometry(0.3, 0.3, 0.3)), own(new MeshPhysicalMaterial({ color: col(0xb9b2a3), emissive: col(0x2a2a30), roughness: 0.2, metalness: 0.8, clearcoat: 0.6 }))));

  let holderW = 0; // cached so the frame loop never reads layout
  function resize(): void {
    const w = holder!.clientWidth, h = holder!.clientHeight; holderW = w; if (!w || !h) return;
    code.visible = w >= 520; g.position.y = w < 520 ? -0.55 : 0;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, w < 700 ? 1.5 : 2)); renderer.setSize(w, h, false); cam.aspect = w / h; cam.position.set(0, 0, w < 420 ? 11 : 9.6); cam.updateProjectionMatrix();
  }
  let tx = 0, ty = 0, last = performance.now(), vis = true, raf = 0, ct = 0, tt = 0, sy = 0, mv = 0, scrollY = window.scrollY || 0;
  /* the chip turns to face the cursor, measured from the chip itself (not the page), leans toward it, and swells a little when the cursor is close */
  let near = 0, baseY = 0, px = 0, py = 0, sc0 = 1;
  function onPointer(e: PointerEvent): void {
    if (opts.isPaused()) return;
    const r = holder!.getBoundingClientRect(), dx = (e.clientX - (r.left + r.width / 2)) / 520, dy = (e.clientY - (r.top + r.height / 2)) / 420;
    tx = Math.max(-1.3, Math.min(1.3, dx)); ty = Math.max(-1.3, Math.min(1.3, dy)); near = Math.max(0, 1 - Math.hypot(dx, dy) / 0.9); mv = performance.now();
  }
  function draw(now: number): void {
    const paused = opts.isPaused();
    const dt = paused ? 0 : Math.min(0.05, (now - last) / 1000); last = now; ct += dt; tt += dt;
    const spin = paused ? 0 : tt, kd = 1 - Math.exp(-dt * 5), idle = now - mv > 4000;
    sy += (scrollY - sy) * (1 - Math.exp(-dt * 6));
    if (idle) near *= 1 - Math.exp(-dt * 3);
    baseY = holderW < 520 ? -0.55 : 0;
    g.rotation.y += (((idle ? Math.sin(tt * 0.35) * 0.3 : tx * 0.32) + sy * 0.0012) - g.rotation.y) * kd;
    g.rotation.x += ((idle ? Math.cos(tt * 0.27) * 0.12 : ty * 0.22) - g.rotation.x) * kd;
    px += ((idle ? 0 : tx * 0.12) - px) * kd; py += ((idle ? 0 : -ty * 0.08) - py) * kd; sc0 += (1 + near * 0.025 - sc0) * kd;
    g.position.x = px; g.position.y = baseY + py; g.scale.setScalar(sc0);
    board.rotation.z = 0.6 + Math.sin(spin * 0.25) * 0.06;
    for (let i = 0; i < pulses.length; i++) {
      const p = pulses[i]!;
      p.u += p.v * dt;
      if (p.u > 1) { p.u = 0; p.path = traces[Math.floor(Math.random() * traces.length)]!; p.out = Math.random() > 0.35; }
      const pt = p.path.getPointAt(Math.min(0.999, Math.max(0.001, p.out ? p.u : 1 - p.u))); if (pt) p.s.position.copy(pt); p.s.position.z = 0.05;
      p.s.material.opacity = Math.min(1, Math.sin(p.u * Math.PI) * 1.6);
    }
    halo.material.opacity = 0.5 + Math.sin(spin * 2) * 0.15; halo.visible = plate.visible = root.getAttribute('data-theme') !== 'light';
    core.intensity = 1.4 + Math.sin(spin * 2) * 0.3;
    code.position.y = 1.75 + Math.sin(spin * 0.9) * 0.08;
    cube.position.y = 1.7 + Math.sin(spin * 1.2 + 1) * 0.1;
    cube.rotation.set(spin * 0.4, spin * 0.6, 0);
    paintCode(codeAt(ct, paused));
    renderer.render(sc, cam);
  }

  /* render only while the scene is on screen and the tab is visible; reduced motion draws single frames */
  function loop(now: number): void { raf = requestAnimationFrame(loop); if (isSuspended()) last = now; else draw(now); }
  function stopLoop(): void { cancelAnimationFrame(raf); raf = 0; }
  function update(): void {
    stopLoop();
    if (opts.isPaused() || !vis || document.hidden) return;
    last = performance.now(); raf = requestAnimationFrame(loop);
  }
  function run(): void { resize(); if (opts.isPaused()) { stopLoop(); last = performance.now(); draw(last); } else update(); }
  function onScroll(): void { scrollY = window.scrollY || 0; }

  let destroyed = false;
  function destroy(): void {
    if (destroyed) return; destroyed = true;
    stopLoop(); io?.disconnect(); ro?.disconnect();
    removeEventListener('pointermove', onPointer); removeEventListener('scroll', onScroll); removeEventListener('resize', onResizeFallback);
    document.removeEventListener('visibilitychange', update);
    canvas.removeEventListener('webglcontextlost', onLost);
    holder!.classList.remove('gl-on');
    owned.forEach((o) => o.dispose());
    renderer.dispose(); renderer.forceContextLoss(); canvas.remove();
  }
  /* if the graphics card drops the 3D scene, fall back to the flat chip drawing instead of an empty box */
  function onLost(ev: Event): void { ev.preventDefault(); destroy(); }
  function onResizeFallback(): void { resize(); if (opts.isPaused()) draw(performance.now()); }
  canvas.addEventListener('webglcontextlost', onLost);
  addEventListener('pointermove', onPointer, { passive: true });
  addEventListener('scroll', onScroll, { passive: true });
  document.addEventListener('visibilitychange', update);
  const ro = 'ResizeObserver' in window ? new ResizeObserver(onResizeFallback) : null;
  if (ro) ro.observe(holder); else addEventListener('resize', onResizeFallback);
  const io = 'IntersectionObserver' in window ? new IntersectionObserver((es) => { const e = es[es.length - 1]; if (e) { vis = e.isIntersecting; update(); } }) : null;
  io?.observe(holder);
  holder.classList.add('gl-on');
  run();

  return {
    syncPause: run,
    redraw() { if (!destroyed && opts.isPaused()) draw(performance.now()); },
    destroy,
  };
}
