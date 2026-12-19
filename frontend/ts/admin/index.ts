/**
 * Admin overlay (organisers). Markup lives in templates/partials/admin.html.
 * Sign-in is the Django staff login: on open we ask GET /api/v1/staff/me/ and show either the gate panel
 * ("Organisers only") or the ten sections. The server enforces every action; `can()` only hides what a role cannot do.
 * Layout: sidebar at >= 900px, a compact "current section + menu" bar below that (see styles/admin.css).
 */
import '../../styles/admin.css';
import { ApiError, get } from '../api/client';
import { btn, clear, errBox, errText, h } from './dom';
import type { Ctx, Me, StaffEvent, TabId, TabModule } from './types';
import { overview } from './tabs/overview';
import { events } from './tabs/events';
import { pastMedia } from './tabs/pastmedia';
import { registrations } from './tabs/registrations';
import { team } from './tabs/team';
import { memories } from './tabs/memories';
import { ideas } from './tabs/ideas';
import { feedback } from './tabs/feedback';
import { certificates } from './tabs/certificates';
import { siteSettings } from './tabs/sitesettings';
import { content } from './tabs/content';
import { settings } from './tabs/settings';

export interface AdminOptions {
  /** Defaults to #adm. */
  root?: HTMLElement;
}

export interface OpenDetail {
  /** 'cn' is the old Content tab, now inside Site Settings. */
  tab?: TabId | 'cn';
  eventId?: number;
}

/** Runs a tab module into its own container; a failure becomes an error box instead of breaking the page. */
const run = (render: TabModule, body: HTMLElement, ctx: Ctx, alive: () => boolean): Promise<void> =>
  Promise.resolve(render(body, ctx, alive)).catch((e: unknown) => { body.append(errBox(errText(e))); });

/** An expandable group; the module inside only loads the first time it is opened. */
function group(title: string, hint: string, render: TabModule): TabModule {
  return (body, ctx, alive) => {
    const box = h('div');
    const d = h('details', { class: 'panel adm-more' }, h('summary', {}, h('b', { text: title }), ' ', h('small', { class: 'note', text: hint })), box);
    let loaded = false;
    d.addEventListener('toggle', () => {
      if (d.open && !loaded) { loaded = true; void run(render, box, ctx, alive); }
    });
    body.append(d);
  };
}

/** Site Settings: homepage media, group photo and footer contacts first, then the older text and account tools. */
const siteSection: TabModule = (body, ctx, alive) => {
  const top = h('div');
  body.append(top);
  group('Page wording', 'Text on the public pages: Society page, team intros, contact details, FAQ, privacy, departments.', content)(body, ctx, alive);
  group('Account, security and audit log', 'Sign out, two-step verification, activity history.', settings)(body, ctx, alive);
  return run(siteSettings, top, ctx, alive);
};

interface Section { id: TabId; label: string; /** Permission needed to see the section; none means every organiser (the server still checks). */ perm?: string; render: TabModule }

const SECTIONS: Section[] = [
  { id: 'ov', label: 'Overview', render: overview },
  { id: 'ev', label: 'Events', perm: 'view_event', render: events },
  { id: 'pm', label: 'Past Events & Media', perm: 'view_event', render: pastMedia },
  { id: 'rg', label: 'Registrations & Attendance', perm: 'view_event', render: registrations },
  { id: 'tm', label: 'Our Team', render: team },
  { id: 'mm', label: 'Team Memories', render: memories },
  { id: 'id', label: 'Event Ideas', perm: 'review_ideas', render: ideas },
  { id: 'fb', label: 'Feedback', perm: 'view_feedback', render: feedback },
  { id: 'ct', label: 'Certificates', perm: 'view_certificate', render: certificates },
  { id: 'se', label: 'Site Settings', render: siteSection },
];

const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';
const BACKGROUND = '.guide,header,main,footer,.mbar,.skip,.prog';

export function initAdmin(opts: AdminOptions = {}): void {
  const root = opts.root ?? document.getElementById('adm');
  if (!root || root.dataset['ready'] === '1') return;
  root.dataset['ready'] = '1';
  const gate = root.querySelector<HTMLElement>('#adm-gate');
  const panel = root.querySelector<HTMLElement>('#adm-panel');
  const tabList = root.querySelector<HTMLElement>('#adm-tablist');
  const view = root.querySelector<HTMLElement>('#adm-view');
  const closeBtn = root.querySelector<HTMLButtonElement>('#adm-close');
  const menuBtn = root.querySelector<HTMLButtonElement>('#adm-menu');
  const curName = root.querySelector<HTMLElement>('#adm-cur');
  if (!gate || !panel || !tabList || !view || !closeBtn || !menuBtn || !curName) return;

  const tz = root.dataset['tz'] || 'UTC';
  const demo = root.dataset['demo'] === 'true';
  const narrow = window.matchMedia('(max-width: 899px)');
  let isOpen = false;
  let ctx: Ctx | null = null;
  let current: TabId = 'ov';
  let visible: Section[] = [];
  let generation = 0;
  let opener: HTMLElement | null = null;
  let pendingEventId: number | null = null;

  const bg = (): HTMLElement[] => Array.from(document.querySelectorAll<HTMLElement>(BACKGROUND));
  const menuOpen = (): boolean => menuBtn.getAttribute('aria-expanded') === 'true';

  // ------------------------------------------------------------------ gate
  function showGate(kind: 'loading' | 'signin' | 'twofactor' | 'error', message = ''): void {
    panel!.hidden = true;
    gate!.hidden = false;
    clear(gate!);
    if (kind === 'loading') {
      gate!.append(h('p', { class: 'note', role: 'status', text: 'Checking your sign-in...' }));
      return;
    }
    const twofa = kind === 'twofactor';
    const title = kind === 'error' ? 'Could not check your sign-in' : twofa ? 'Finish two-step sign-in' : 'Organisers only';
    const text =
      kind === 'error'
        ? message
        : twofa
          ? 'Your account is signed in, but the second step is still missing. Enter the code from your authenticator app to continue.'
          : 'Sign in with your organiser account to manage events, registrations and memories. Student details stay private to organisers.';
    // /admin/ sends signed-out visitors to the login page and brings them back here (#admin); a password-only session goes to the code step.
    const link = h('a', { class: 'btn btn-red', href: '/admin/', text: twofa ? 'Enter your code' : 'Sign in', style: 'margin-top:18px;display:inline-flex' });
    const retry = btn('Try again', 'btn btn-ghost btn-sm', { style: 'margin:18px 0 0 10px' });
    retry.addEventListener('click', () => void start());
    gate!.append(
      h('div', { style: 'max-width:520px;margin-top:24px' },
        h('div', { class: 'err', role: 'alert' }, h('span', {}, h('b', { text: title }), h('br'), text)),
        kind === 'error' ? retry : link,
        kind === 'signin' ? h('p', { class: 'hint', text: 'Accounts use two-step verification. You will be asked for a code after your password.' }) : null,
      ),
    );
    (kind === 'error' ? retry : link).focus();
  }

  async function start(): Promise<void> {
    showGate('loading');
    let me: Me;
    try {
      me = await get<Me>('staff/me/');
    } catch (e) {
      if (!isOpen) return;
      if (e instanceof ApiError && e.status === 401) return showGate('signin');
      if (e instanceof ApiError && e.status === 403) return showGate(e.code === 'two_factor_required' ? 'twofactor' : 'signin');
      return showGate('error', errText(e));
    }
    if (!isOpen) return;
    ctx = {
      me,
      can: (p) => me.is_superuser || me.permissions[p] === true,
      tz,
      demo,
      events: [],
      eventId: pendingEventId,
      refreshEvents: async () => {
        if (!ctx || !ctx.can('view_event')) return;
        ctx.events = (await get<{ events: StaffEvent[] }>('staff/events/')).events;
      },
      goto: (t) => selectTab(t),
    };
    try {
      await ctx.refreshEvents();
    } catch (e) {
      if (!isOpen) return;
      return showGate('error', errText(e));
    }
    gate!.hidden = true;
    panel!.hidden = false;
    buildTabs();
    selectTab(current, true);
  }

  // ------------------------------------------------------------------ sections
  function buildTabs(): void {
    visible = SECTIONS.filter((s) => !s.perm || ctx!.can(s.perm));
    clear(tabList!);
    for (const s of visible) {
      tabList!.append(h('button', { type: 'button', role: 'tab', id: `adm-tab-${s.id}`, 'data-tab': s.id, 'aria-controls': 'adm-view', 'aria-selected': 'false', tabindex: '-1', text: s.label }));
    }
  }

  /** Narrow screens: open or close the slide-down list. Opening moves focus to the current section; closing can return it to the menu button. */
  function setMenu(on: boolean, returnFocus: boolean): void {
    panel!.classList.toggle('menu-open', on);
    menuBtn!.setAttribute('aria-expanded', String(on));
    if (on) tabList!.querySelector<HTMLElement>('[aria-selected="true"]')?.focus();
    else if (returnFocus) menuBtn!.focus();
  }

  function selectTab(want: TabId | 'cn', focusTab = false): void {
    const id: TabId = want === 'cn' ? 'se' : want;
    const sec = visible.find((s) => s.id === id) ?? visible[0];
    if (!sec || !ctx) return;
    current = sec.id;
    for (const b of tabList!.querySelectorAll<HTMLButtonElement>('[data-tab]')) {
      const on = b.dataset['tab'] === sec.id;
      b.setAttribute('aria-selected', String(on));
      b.tabIndex = on ? 0 : -1;
      if (on) view!.setAttribute('aria-labelledby', b.id);
    }
    curName!.textContent = sec.label;
    if (focusTab) (narrow.matches ? menuBtn! : tabList!.querySelector<HTMLElement>('[aria-selected="true"]'))?.focus();
    const mine = ++generation;
    clear(view!);
    view!.setAttribute('aria-busy', 'true');
    view!.append(h('p', { class: 'note', text: 'Loading...' }));
    const body = h('div');
    const done = (): void => {
      if (mine !== generation) return;
      clear(view!);
      view!.append(body);
      view!.removeAttribute('aria-busy');
    };
    void run(sec.render, body, ctx, () => mine === generation && isOpen).then(done);
  }

  tabList.addEventListener('click', (e) => {
    const b = (e.target as Element).closest<HTMLElement>('[data-tab]');
    if (!b) return;
    selectTab(b.dataset['tab'] as TabId);
    if (menuOpen()) setMenu(false, true);
  });
  tabList.addEventListener('keydown', (e) => {
    const ids = visible.map((s) => s.id);
    let i = ids.indexOf(current);
    if (e.key === 'ArrowDown' || e.key === 'ArrowRight') i = (i + 1) % ids.length;
    else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') i = (i + ids.length - 1) % ids.length;
    else if (e.key === 'Home') i = 0;
    else if (e.key === 'End') i = ids.length - 1;
    else return;
    e.preventDefault();
    selectTab(ids[i]!);
    tabList.querySelector<HTMLElement>('[aria-selected="true"]')?.focus();
  });
  menuBtn.addEventListener('click', () => setMenu(!menuOpen(), false));
  narrow.addEventListener('change', () => setMenu(false, false));

  // ------------------------------------------------------------------ open / close
  function open(detail: OpenDetail = {}, from?: HTMLElement): void {
    if (typeof detail.eventId === 'number') pendingEventId = detail.eventId;
    if (ctx && typeof detail.eventId === 'number') ctx.eventId = detail.eventId;
    if (isOpen) {
      if (detail.tab && ctx) selectTab(detail.tab, true);
      return;
    }
    opener = from ?? (document.activeElement instanceof HTMLElement ? document.activeElement : null);
    current = detail.tab === 'cn' ? 'se' : (detail.tab ?? 'ov');
    isOpen = true;
    root!.hidden = false;
    document.body.style.overflow = 'hidden';
    document.body.classList.add('adm-open');
    for (const el of bg()) el.inert = true;
    closeBtn!.focus();
    void start();
  }

  function close(): void {
    if (!isOpen) return;
    isOpen = false;
    generation++;
    ctx = null;
    pendingEventId = null;
    setMenu(false, false);
    root!.hidden = true;
    document.body.style.overflow = '';
    document.body.classList.remove('adm-open');
    for (const el of bg()) el.inert = false;
    clear(view!);
    clear(gate!);
    // The sign-in redirect lands on /#admin; leave it behind so a reload does not reopen the overlay (the router shows Home).
    if (location.hash === '#admin') history.replaceState(null, '', `${location.pathname}${location.search}#home`);
    const admb = document.getElementById('admb');
    const target = opener && opener.isConnected && opener.offsetParent ? opener : admb && admb.offsetParent ? admb : document.getElementById('burger');
    opener = null;
    target?.focus();
  }

  closeBtn.addEventListener('click', close);
  root.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      e.stopPropagation();
      if (menuOpen()) setMenu(false, true); // Escape first closes the section menu, then the overlay
      else close();
      return;
    }
    if (e.key !== 'Tab') return;
    const items = Array.from(root.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => el.offsetParent !== null);
    if (!items.length) return;
    const first = items[0]!;
    const last = items[items.length - 1]!;
    const active = document.activeElement;
    if (e.shiftKey && (active === first || !root.contains(active))) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && (active === last || !root.contains(active))) { e.preventDefault(); first.focus(); }
  });
  // Escape also works when focus is outside the overlay (e.g. on <body> after a re-render).
  window.addEventListener('keydown', (e) => { if (e.key === 'Escape' && isOpen && !root.contains(e.target as Node)) close(); });

  // Openers: nav button, Team Memories button, per-event add buttons and the 'tvcs:open-admin' event.
  // Capture phase + stopPropagation so an older bound handler on the same element never also fires.
  document.addEventListener('click', (e) => {
    const t = (e.target as Element | null)?.closest<HTMLElement>('#admb,#mm-manage,[data-evadd]');
    if (!t) return;
    e.preventDefault();
    e.stopPropagation();
    // stopPropagation keeps the mobile menu's own close handler from running, so close that menu here: it would otherwise
    // stay open (with the page scroll locked) behind the overlay.
    if (document.getElementById('mainnav')?.classList.contains('open')) document.getElementById('burger')?.click();
    if (t.id === 'admb') open({}, t);
    else if (t.id === 'mm-manage') open({ tab: 'mm' }, t);
    else {
      const id = Number(t.dataset['evadd']);
      open({ tab: 'pm', ...(Number.isFinite(id) && id > 0 ? { eventId: id } : {}) }, t);
    }
  }, true);
  window.addEventListener('tvcs:open-admin', (e) => open((e as CustomEvent<OpenDetail | null>).detail ?? {}));

  // /admin/ redirects here as /#admin after sign-in (the router treats the unknown hash as Home and leaves it alone).
  // Signed-out visitors get the gate panel with a Sign in link.
  if (location.hash === '#admin') open();
  // Browser Back or a pasted link to another page must not leave the dashboard stuck over it.
  window.addEventListener('hashchange', () => { if (location.hash === '#admin') open(); else if (isOpen) close(); });
}
