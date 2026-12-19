import { ApiError, api } from '../../api/client';
import { btn, clear, csrfCookie, errBox, errText, h, pager, put, table, td, toast, twoStep } from '../dom';
import type { Page, TabModule } from '../types';

interface Audit { id: number; actor: string | null; action: string; object: string; detail: unknown; ip: string | null; at: string }

export const settings: TabModule = (body, ctx, alive) => {
  // Django's logout is POST only, so sign-out is a small form carrying the CSRF token.
  const out = h('form', { method: 'post', action: '/staff/logout/', style: 'display:inline' },
    h('input', { type: 'hidden', name: 'csrfmiddlewaretoken', value: csrfCookie() }),
    h('button', { class: 'btn btn-ghost btn-sm', type: 'submit', text: 'Sign out' }));
  body.append(
    h('div', { class: 'er' },
      h('div', {}, h('span', { class: 'hint', text: 'Signed in as' }), h('p', { style: 'margin:4px 0 0;font-weight:600', text: ctx.me.username })),
      h('div', {}, h('span', { class: 'hint', text: 'Role' }), h('p', { style: 'margin:4px 0 0;font-weight:600', text: ctx.me.is_superuser ? 'Superuser' : ctx.me.roles.join(', ') || 'No role assigned' }))),
    h('div', { class: 'rowline' }, out, h('a', { class: 'btn btn-ghost btn-sm', href: '/staff/2fa/setup/', text: 'Two-step verification (authenticator app)' })),
    h('p', { class: 'note', text: 'Organiser access uses your own account, a role and two-step verification. Student details stay visible to organisers only.' }),
  );

  if (ctx.demo) {
    const reset = btn('Reset demo data');
    const msg = h('div');
    reset.addEventListener('click', () => {
      if (!twoStep(reset)) return;
      api('POST', 'staff/demo/reset/').then(
        async () => { toast('Demo data reset.'); await ctx.refreshEvents(); ctx.goto('se'); },
        (e: unknown) => { clear(msg); msg.append(errBox(e instanceof ApiError && e.status === 404 ? 'Demo reset is not available on this server yet.' : errText(e))); },
      );
    });
    body.append(h('div', { class: 'rowline' }, reset), msg, h('p', { class: 'note', text: 'Demo mode is on: this wipes the sample registrations and restores the seed events. It never appears on a live site.' }));
  }

  if (!ctx.can('view_auditlog')) return;
  const list = h('div');
  let page = 1;
  async function load(): Promise<void> {
    let d: Page<Audit>;
    try { d = await api<Page<Audit>>('GET', `staff/audit-log/?page=${page}&page_size=20`); } catch (e) {
      if (alive()) { clear(list); list.append(errBox(errText(e))); }
      return;
    }
    if (!alive()) return;
    clear(list);
    const when = (iso: string): string => new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
    const rows = d.results.map((a) => {
      const tr = h('tr');
      tr.append(td(when(a.at)), td(a.actor ?? '-'), td(a.action), td(a.object), td(a.ip ?? '-'));
      return tr;
    });
    put(list, table('Audit log', ['When', 'Who', 'Action', 'Object', 'IP'], rows), d.pages > 1 ? pager(d.page, d.pages, (p) => { page = p; void load(); }) : null);
  }
  body.append(h('h3', { style: 'margin-top:28px;font-size:18px', text: 'Audit log' }), list);
  return load();
};
