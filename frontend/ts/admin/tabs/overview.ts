import { get } from '../../api/client';
import { btn, h } from '../dom';
import { nextCheckinEvent, plural, stateLabel, upcomingEvents } from '../format';
import type { Page, StaffEvent, TabId, TabModule } from '../types';

export const overview: TabModule = async (body, ctx) => {
  if (!ctx.can('view_event')) {
    body.append(h('p', { class: 'note', text: 'Your role cannot see the event overview.' }));
    return;
  }
  const evs = ctx.events;
  const now = new Date();
  const open = evs.filter((e) => e.state === 'open' || e.state === 'full').length;
  const registrations = evs.reduce((n, e) => n + e.seats_taken + e.waitlist_count, 0);
  const checked = evs.reduce((n, e) => n + e.checked_in_count, 0);
  const total = async (path: string): Promise<string> => {
    try { return String((await get<Page<unknown>>(path)).total); } catch { return '-'; }
  };
  const newIdeas = async (): Promise<string> => {
    try { return String((await get<{ counts: { new: number } }>('staff/ideas/?status=new')).counts.new); } catch { return '-'; }
  };
  const [fb, certs, ideaCount] = await Promise.all([
    ctx.can('view_feedback') ? total('staff/feedback/?page_size=1') : Promise.resolve('-'),
    ctx.can('view_certificate') ? total('staff/certificates/?page_size=1') : Promise.resolve('-'),
    ctx.can('review_ideas') ? newIdeas() : Promise.resolve(null),
  ]);

  // Quick actions: the things organisers do most, one tap from the dashboard.
  const next = nextCheckinEvent(evs, now);
  const go = (label: string, tab: TabId, eventId?: number, cls = 'btn btn-ghost btn-sm'): HTMLButtonElement => {
    const b = btn(label, cls);
    b.addEventListener('click', () => { if (eventId !== undefined) ctx.eventId = eventId; ctx.goto(tab); });
    return b;
  };
  const actions = h('div', { class: 'rowline', style: 'margin-top:6px' },
    ctx.can('add_event') ? go('New event', 'ev', undefined, 'btn btn-red btn-sm') : null,
    ctx.can('check_in_registration') && next ? h('a', { class: 'btn btn-ghost btn-sm', href: `/staff/checkin/${next.id}/`, text: `Open check-in: ${next.name}` }) : null,
    ctx.can('check_in_registration') && next ? go('Record attendance', 'rg', next.id) : null,
    go('Add memory', 'mm'),
    ctx.can('review_ideas') ? go(ideaCount && ideaCount !== '0' && ideaCount !== '-' ? `Review ideas (${ideaCount} new)` : 'Review ideas', 'id') : null,
  );

  const kp: [string | number, string][] = [
    [evs.length, 'Events'], [open, 'Open for registration'], [registrations, 'Registrations'],
    [checked, 'Checked in'], [fb, 'Feedback'], [certs, 'Certificates issued'],
  ];
  if (ideaCount !== null) kp.push([ideaCount, 'New ideas']);

  const upcoming = upcomingEvents(evs, now);
  const when = (e: StaffEvent): string => new Date(e.starts_at).toLocaleString(undefined, { timeZone: ctx.tz, dateStyle: 'medium', timeStyle: 'short' });
  const rows = upcoming.map((e) => {
    const seats = e.registration_enabled
      ? `${e.seats_taken} of ${e.capacity} seats · ${e.waitlist_count} waitlisted · ${e.checked_in_count} checked in`
      : `${plural(e.checked_in_count, 'person', 'people')} recorded as attended`;
    return h('div', { class: 'mmrow' },
      h('span', { class: 'mmcap' }, h('b', { text: e.name }), ' ', h('span', { class: 'adm-badge', text: stateLabel(e.state) }), e.published ? null : h('span', { class: 'adm-badge', text: 'Hidden' }),
        h('br'), h('small', { class: 'note', text: `${when(e)} · ${seats}` })),
      ctx.can('view_event') ? go('Registrations', 'rg', e.id) : null);
  });

  body.append(
    h('div', { class: 'kpis' }, kp.map(([n, l]) => h('div', { class: 'kpi' }, h('b', { text: n }), h('span', { text: l })))),
    h('h3', { class: 'adm-h', text: 'Quick actions' }), actions,
    h('h3', { class: 'adm-h', text: 'Upcoming events' }),
    rows.length ? h('div', {}, rows) : h('p', { class: 'note', text: 'No upcoming events. Use New event to add one.' }),
    h('p', { class: 'note', text: 'Opening and closing times are saved with each event and checked on the server clock. Registrations count confirmed and waitlisted students.' }),
  );
};
