/** Page-wide behaviour from the approved prototype: reveal, count-up, progress bar and rail, parallax, spotlight, menu, theme, footer. */
import { initEffects } from '../effects/index';
import { $, $$, frameOnce, motion } from './dom';
import { afterRoute } from './router';

const root = document.documentElement;

export function initReveal(): void {
  const els = $$('[data-reveal]');
  if (!motion.paused && 'IntersectionObserver' in window) {
    root.classList.add('anim');
    const io = new IntersectionObserver((es) => {
      es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } });
    }, { threshold: 0.1, rootMargin: '0px 0px -6% 0px' });
    els.forEach((el) => io.observe(el));
    setTimeout(() => { els.forEach((el) => { if (el.getBoundingClientRect().top < innerHeight && el.offsetParent !== null) el.classList.add('in'); }); }, 1200);
  }
}

export function initCountUp(): void {
  const fmt = (n: unknown): string => Number(n).toLocaleString('en-US');
  const els = $$('[data-count]');
  if (!('IntersectionObserver' in window)) { els.forEach((el) => { el.dataset['done'] = '1'; el.textContent = fmt(el.dataset['count']); }); return; }
  const co = new IntersectionObserver((es) => {
    es.forEach((e) => {
      if (!e.isIntersecting) return;
      co.unobserve(e.target);
      const el = e.target as HTMLElement; el.dataset['done'] = '1';
      const to = Number(el.dataset['count']);
      if (motion.paused || !to) { el.textContent = fmt(to); return; }
      const t0 = performance.now();
      (function step(t: number): void {
        const p = Math.min(1, (t - t0) / 1400);
        el.textContent = fmt(Math.round(Number(el.dataset['count']) * (1 - Math.pow(1 - p, 3))));
        if (p < 1) requestAnimationFrame(step);
      })(t0);
    });
  }, { threshold: 0.5 });
  els.forEach((el) => co.observe(el));
}

export function initScroll(): void {
  const bar = $('#bar'), steps = $('#steps'), stepEls = $$('.step'), rail = $('#rail'), railFill = $('i', rail);
  let ticking = false;
  const buildRail = (): void => {
    $$('a', rail).forEach((a) => a.remove());
    const secs = $$('[data-rail]').filter((s) => s.offsetParent !== null);
    secs.forEach((s, i) => {
      const a = document.createElement('a');
      a.href = '#'; a.tabIndex = -1; a.dataset['l'] = s.dataset['rail'] ?? ''; a.setAttribute('aria-label', 'Scroll to ' + (s.dataset['rail'] ?? ''));
      a.style.top = (secs.length > 1 ? i / (secs.length - 1) * 100 : 0) + '%';
      a.addEventListener('click', (ev) => { ev.preventDefault(); s.scrollIntoView({ behavior: motion.paused ? 'auto' : 'smooth' }); });
      (a as unknown as { _t: HTMLElement })._t = s;
      rail.appendChild(a);
    });
    rail.style.visibility = secs.length > 1 ? '' : 'hidden';
  };
  const updateRail = (): void => {
    const h = document.documentElement.scrollHeight - innerHeight, p = h > 0 ? scrollY / h : 0;
    railFill.style.height = Math.min(p * 1.15, 1) * 100 + '%';
    rail.classList.toggle('off', $('#foot').getBoundingClientRect().top < innerHeight * 0.85);
    $$('a', rail).forEach((a) => a.classList.toggle('on', (a as unknown as { _t: HTMLElement })._t.getBoundingClientRect().top < innerHeight * 0.5));
  };
  const onScroll = (): void => {
    const h = document.documentElement.scrollHeight - innerHeight;
    bar.style.transform = 'scaleX(' + (h > 0 ? Math.min(1, scrollY / h) : 0) + ')';
    const r = steps.getBoundingClientRect();
    const p = Math.max(0, Math.min(1, (innerHeight * 0.8 - r.top) / (r.height + innerHeight * 0.2)));
    steps.style.setProperty('--p', p.toFixed(3));
    stepEls.forEach((s, i) => { s.classList.toggle('on', p > (i + 0.35) / stepEls.length); });
    updateRail();
    ticking = false;
  };
  addEventListener('scroll', () => { if (!ticking) { ticking = true; requestAnimationFrame(onScroll); } }, { passive: true });
  afterRoute(() => { buildRail(); onScroll(); });
}

export function initPointerEffects(): void {
  const hero = $('#hero'), pz = $$('.pz');
  const setPz = (mx: number | string, my: number | string): void => pz.forEach((el) => { el.style.setProperty('--mx', String(mx)); el.style.setProperty('--my', String(my)); });
  const pzMove = frameOnce((e: { clientX: number; clientY: number }) => { const r = hero.getBoundingClientRect(); setPz(((e.clientX - r.left) / r.width - 0.5).toFixed(3), ((e.clientY - r.top) / r.height - 0.5).toFixed(3)); });
  hero.addEventListener('pointermove', (e) => { if (!motion.paused) pzMove({ clientX: e.clientX, clientY: e.clientY }); });
  hero.addEventListener('pointerleave', () => setPz(0, 0));
  // card spotlight: a soft amber glow follows the pointer inside cards
  const SPOT = '.panel,.step,.stat,.rev,.rc,.win';
  const spotMove = frameOnce((e: { target: EventTarget | null; x: number; y: number }) => {
    const s = (e.target as Element | null)?.closest?.<HTMLElement>(SPOT); if (!s) return;
    const r = s.getBoundingClientRect(); s.style.setProperty('--mx', (e.x - r.left) + 'px'); s.style.setProperty('--my', (e.y - r.top) + 'px');
  });
  document.addEventListener('pointermove', (e) => { if (e.pointerType === 'mouse') spotMove({ target: e.target, x: e.clientX, y: e.clientY }); });
}

export function initMenu(): void {
  const burger = $('#burger'), mainNav = $('#mainnav'), scrim = $('#scrim');
  const menu = (on: boolean): void => {
    mainNav.classList.toggle('open', on); scrim.classList.toggle('on', on);
    burger.setAttribute('aria-expanded', String(on)); burger.setAttribute('aria-label', on ? 'Close menu' : 'Open menu');
    document.body.classList.toggle('menu-open', on);
  };
  burger.addEventListener('click', () => menu(!mainNav.classList.contains('open')));
  scrim.addEventListener('click', () => { menu(false); burger.focus(); });
  mainNav.addEventListener('click', (e) => { if ((e.target as Element).closest('a,button')) { const was = mainNav.classList.contains('open'); menu(false); if (was && matchMedia('(max-width:1240px)').matches) burger.focus(); } });
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && mainNav.classList.contains('open')) { menu(false); burger.focus(); } });
  addEventListener('resize', () => { if (innerWidth > 1240) menu(false); });
  afterRoute(() => menu(false)); // the browser's back/forward buttons must not leave the menu open
}

export function initFooter(): void {
  const img = document.querySelector<HTMLImageElement>('.brand img'), fl = $<HTMLImageElement>('#ft-logo');
  if (img && fl) fl.src = img.src;
  if (img) $<HTMLImageElement>('#soc-logo').src = img.src;
}

/** Flat chip drawing for the hero, shown until (or instead of) the 3D scene. */
export function buildChipSvg(): void {
  const svg = document.getElementById('chipsvg'); if (!svg) return;
  const P = [-0.84, -0.6, -0.36, -0.12, 0.12, 0.36, 0.6, 0.84];
  let s = 7, k = 0, tr = '', pl = '', pins = '', vias = '';
  const rnd = (): number => { s = (s * 16807) % 2147483647; return s / 2147483647; };
  const pt = (side: number, x: number, y: number): string => { const a = side * Math.PI / 2, c = Math.cos(a), n = Math.sin(a); return (250 + 70 * (x * c - y * n)).toFixed(1) + ' ' + (250 + 70 * (x * n + y * c)).toFixed(1); };
  for (let side = 0; side < 4; side++) P.forEach((o) => {
    const sg = Math.abs(o) < 0.2 ? 0 : (o > 0 ? 1 : -1), a = 0.18 + rnd() * 0.45, d = sg ? 0.2 + Math.abs(o) * 0.7 : 0, end = Math.max(1.29 + a + d + 0.25, 2.1 + rnd() * 0.8);
    const dd = 'M' + pt(side, 1.29, o) + 'L' + pt(side, 1.29 + a, o) + 'L' + pt(side, 1.29 + a + d, o + sg * d) + 'L' + pt(side, end, o + sg * d);
    tr += '<path class="tr" d="' + dd + '"/>';
    if (k++ % 3 === 0) pl += '<path class="pl" pathLength="100" d="' + dd + '" style="animation-delay:' + (-rnd() * 3.2).toFixed(2) + 's"/>';
    const e = pt(side, end, o + sg * d).split(' ');
    vias += '<circle cx="' + e[0] + '" cy="' + e[1] + '" r="4.5"/>';
    const p = pt(side, 1.17, o).split(' '), px = Number(p[0]), py = Number(p[1]);
    pins += '<rect x="' + (px - (side % 2 ? 3 : 8)) + '" y="' + (py - (side % 2 ? 8 : 3)) + '" width="' + (side % 2 ? 6 : 16) + '" height="' + (side % 2 ? 16 : 6) + '" rx="1.5"/>';
  });
  svg.innerHTML = '<defs><linearGradient id="cg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#4A3A10"/><stop offset="1" stop-color="#121215"/></linearGradient></defs>' +
    '<g>' + tr + '</g><g>' + pl + '</g><g fill="none" stroke="#D8AE48" stroke-width="2">' + vias + '</g><g fill="#D8AE48">' + pins + '</g>' +
    '<rect x="180" y="180" width="140" height="140" rx="14" fill="#19222D" stroke="rgba(255,255,255,.16)"/>' +
    '<rect x="194" y="194" width="112" height="112" rx="10" fill="url(#cg)" stroke="#D8AE48" stroke-width="2"/>' +
    '<text x="250" y="262" text-anchor="middle" fill="#EBCB7A" font-family="Geist Mono,monospace" font-weight="700" font-size="34">&lt;/&gt;</text>';
}

/** Visual effects (board, code card, 3D chip), theme toggle and reduced-motion handling. */
export function initThemeAndEffects(): void {
  // The admin overlay (frontend/ts/admin) marks itself with body.adm-open; the effects pause while it is open.
  const effects = initEffects({ isPaused: () => motion.paused, isSuspended: () => document.body.classList.contains('adm-open') });
  const tgl = $('#tgl'), metaTc = document.querySelector('meta[name="theme-color"]');
  const apply = (t: string, save: boolean, noBuild = false): void => {
    root.setAttribute('data-theme', t); root.style.colorScheme = t;
    if (metaTc) metaTc.setAttribute('content', t === 'light' ? '#f7f4ee' : '#0a0a0b');
    tgl.setAttribute('aria-label', t === 'light' ? 'Switch to dark theme' : 'Switch to light theme');
    if (save) { try { localStorage.setItem('tvcs_theme', t); } catch { /* storage blocked */ } }
    if (!noBuild) effects.rebuild();
  };
  tgl.addEventListener('click', () => apply(root.getAttribute('data-theme') === 'light' ? 'dark' : 'light', true));
  apply(root.getAttribute('data-theme') === 'light' ? 'light' : 'dark', false, true);
  const applyPause = (): void => { root.classList.toggle('paused', motion.paused); effects.syncPause(); };
  const mq = matchMedia('(prefers-reduced-motion: reduce)');
  const onMotion = (e: MediaQueryListEvent): void => { motion.paused = e.matches; applyPause(); };
  if (mq.addEventListener) mq.addEventListener('change', onMotion); else mq.addListener(onMotion); // Safari before 14 has only addListener
  applyPause();
}
