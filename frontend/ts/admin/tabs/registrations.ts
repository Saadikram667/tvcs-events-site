import { api } from '../../api/client';
import { btn, clear, errBox, errText, h, input, pager, put, select, table, td, toast, twoStep } from '../dom';
import { deptSemester, emailRequired, fieldProblems, filenameFromDisposition, plural } from '../format';
import type { Ctx, Page, TabModule } from '../types';

interface Reg {
  id: number;
  status: string;
  full_name: string;
  student_id: string;
  department: string;
  /** Null for walk-ins recorded by staff. */
  semester: number | null;
  /** 'online' or 'manual' (added by staff). */
  source?: string;
  checked_in_at: string | null;
  feedback_sent: boolean;
  email?: string;
  accessibility_needs?: string;
}

export function pickEvent(ctx: Ctx, allLabel?: string): number | null {
  if (ctx.eventId !== null && ctx.events.some((e) => e.id === ctx.eventId)) return ctx.eventId;
  ctx.eventId = allLabel ? null : (ctx.events[0]?.id ?? null);
  return ctx.eventId;
}

export function eventPicker(ctx: Ctx, id: string, label: string, onChange: () => void, allLabel?: string): HTMLElement {
  const opts: [string, string][] = ctx.events.map((e) => [String(e.id), e.name]);
  if (allLabel) opts.unshift(['', allLabel]);
  const s = select({ id }, opts, ctx.eventId === null ? '' : String(ctx.eventId));
  s.addEventListener('change', () => { ctx.eventId = s.value ? Number(s.value) : null; onChange(); });
  return h('div', { class: 'fld', style: 'max-width:420px' }, h('label', { for: id, text: label }), s);
}

async function downloadCsv(eventId: number): Promise<void> {
  const res = await fetch(`/api/v1/staff/events/${eventId}/registrations/export.csv`, { credentials: 'same-origin' });
  if (!res.ok) {
    const data = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
    throw new Error(data.error?.message ?? 'The export failed.');
  }
  const url = URL.createObjectURL(await res.blob());
  const a = h('a', { href: url, download: filenameFromDisposition(res.headers.get('Content-Disposition'), `registrations-${eventId}.csv`) });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export const registrations: TabModule = (body, ctx, alive) => {
  if (!ctx.can('view_event')) return void body.append(h('p', { class: 'note', text: 'Your role cannot see registrations.' }));
  const evId = pickEvent(ctx);
  if (evId === null) return void body.append(h('p', { text: 'No events yet.' }));
  let page = 1;
  let q = '';
  const list = h('div');
  const rerender = (): void => { ctx.goto('rg'); };

  const search = input({ type: 'search', maxlength: 80, autocomplete: 'off', value: q, placeholder: 'Name or Student ID' });
  const show = select({}, [['', 'Everyone'], ['confirmed', 'On the list'], ['waitlisted', 'Waitlist']], '');
  const searchForm = h('form', { class: 'rowline', novalidate: true, style: 'margin-top:14px' },
    h('div', { style: 'flex:1 1 220px' }, h('label', { class: 'hint', style: 'display:block;margin:0 0 4px' }, 'Search this event', search)),
    h('div', {}, h('label', { class: 'hint', style: 'display:block;margin:0 0 4px' }, 'Show', show)),
    btn('Search', 'btn btn-ghost btn-sm', { type: 'submit' }));
  show.addEventListener('change', () => { page = 1; void load(); });
  searchForm.addEventListener('submit', (e) => { e.preventDefault(); q = search.value.trim(); page = 1; void load(); });

  async function load(): Promise<void> {
    list.setAttribute('aria-busy', 'true');
    let data: Page<Reg>;
    try {
      data = await api<Page<Reg>>('GET', `staff/events/${evId}/registrations/?page=${page}&page_size=25${show.value ? `&status=${show.value}` : ''}${q ? `&q=${encodeURIComponent(q)}` : ''}`);
    } catch (e) {
      if (alive()) { clear(list); list.append(errBox(errText(e))); }
      return;
    }
    if (!alive()) return;
    clear(list);
    list.removeAttribute('aria-busy');
    const showEmail = data.results.some((r) => r.email !== undefined);
    const showNotes = data.results.some((r) => r.accessibility_needs !== undefined);
    const heads: (string | { sr: string })[] = ['Name', 'Student ID/ARN', 'Department · Sem'];
    if (showEmail) heads.push('Email');
    if (showNotes) heads.push('Notes');
    heads.push('Checked in', 'Feedback', { sr: 'Actions' });
    const rows = data.results.map((r) => {
      const box = input({ type: 'checkbox', 'aria-label': `Checked in: ${r.full_name}`, checked: !!r.checked_in_at, disabled: !!r.checked_in_at || r.status !== 'confirmed' || !ctx.can('check_in_registration') });
      if (r.checked_in_at) box.title = 'Check-in cannot be undone here.';
      box.addEventListener('change', () => {
        box.disabled = true;
        api<{ already_checked_in: boolean }>('POST', 'staff/check-in/', { event_id: evId, student_id: r.student_id }).then(
          () => { toast(`${r.full_name} checked in.`); void load(); },
          (e: unknown) => { box.checked = false; box.disabled = false; toast(errText(e)); },
        );
      });
      const rm = btn('Remove', 'btn btn-ghost btn-sm');
      rm.addEventListener('click', () => {
        if (!twoStep(rm)) return;
        api('POST', `staff/registrations/${r.id}/cancel/`).then(
          () => { toast('Registration removed.'); void load(); },
          (e: unknown) => toast(errText(e)),
        );
      });
      const up = btn('Move to list', 'btn btn-red btn-sm', { 'aria-label': `Move to list: ${r.full_name}` });
      up.addEventListener('click', () => {
        up.disabled = true;
        api('POST', `staff/registrations/${r.id}/promote/`).then(
          () => { toast(`${r.full_name} has a seat now. We are emailing their ticket.`); void load(); },
          (e: unknown) => { up.disabled = false; toast(errText(e)); },
        );
      });
      const tr = h('tr', {});
      tr.append(
        td(r.full_name, r.status === 'waitlisted' ? h('span', { class: 'tag', style: 'margin:0 0 0 6px', text: 'waitlist' }) : null,
          r.status === 'cancelled' ? h('span', { class: 'tag', style: 'margin:0 0 0 6px', text: 'cancelled' }) : null,
          r.source === 'manual' ? h('span', { class: 'tag', style: 'margin:0 0 0 6px', text: 'Manual' }) : null),
        td(r.student_id), td(deptSemester(r.department, r.semester)),
      );
      if (showEmail) tr.append(td(r.email || '-'));
      if (showNotes) tr.append(td(r.accessibility_needs ? `Access: ${r.accessibility_needs}` : '-'));
      tr.append(td(box), td(r.feedback_sent ? 'Sent' : '-'), td(ctx.can('cancel_registration') && r.status === 'waitlisted' ? up : null, ' ', ctx.can('cancel_registration') && r.status !== 'cancelled' ? rm : null));
      return tr;
    });
    put(list,
      h('p', { class: 'note', text: `${plural(data.total, 'registration')}. Waitlisted students have no seat until you press "Move to list", which needs a free seat. Check-in cannot be undone here.` }),
      table('Registrations for the selected event', heads, rows),
      data.pages > 1 ? pager(data.page, data.pages, (p) => { page = p; void load(); }) : null,
    );
  }

  const idIn = input({ id: 'adm-ciid', maxlength: 20, autocomplete: 'off' });
  const ci = h('form', { class: 'er', style: 'margin-top:14px', novalidate: true },
    h('div', {}, h('label', {}, 'Door check-in by Student ID/ARN number', idIn)),
    h('div', { style: 'align-self:end' }, btn('Check in', 'btn btn-red btn-sm', { type: 'submit' })));
  ci.addEventListener('submit', (e) => {
    e.preventDefault();
    const sid = idIn.value.trim();
    if (!sid) return void toast('Enter a Student ID/ARN number.');
    api<{ already_checked_in: boolean; registration: { full_name: string } }>('POST', 'staff/check-in/', { event_id: evId, student_id: sid }).then(
      (r) => { toast(r.already_checked_in ? `${r.registration.full_name} was already checked in.` : `${r.registration.full_name} checked in.`); idIn.value = ''; void load(); },
      (err: unknown) => toast(errText(err)),
    );
  });

  // Manual attendance: walk-ins, and every student when online registration is off. Works with registration on or off.
  const ev = ctx.events.find((x) => x.id === evId)!;
  const needEmail = emailRequired(ev);
  const maId = input({ id: 'adm-maid', maxlength: 20, autocomplete: 'off' });
  const maName = input({ id: 'adm-maname', maxlength: 80, autocomplete: 'off' });
  const maMail = input({ id: 'adm-mamail', type: 'email', maxlength: 254, autocomplete: 'off', 'aria-describedby': 'adm-mahint', ...(needEmail ? { 'aria-required': 'true' } : {}) });
  const maMsg = h('div', { role: 'status' });
  const maGo = btn('Record attendance', 'btn btn-red btn-sm', { type: 'submit' });
  const manual = h('form', { class: 'er', novalidate: true, style: 'margin-top:10px' },
    h('div', {}, h('label', {}, 'Student ID/ARN number', maId)),
    h('div', {}, h('label', {}, 'Full name', maName)),
    h('div', {}, h('label', {}, needEmail ? 'Email (required)' : 'Email (optional)', maMail),
      h('small', { class: 'hint', id: 'adm-mahint', text: needEmail ? 'Feedback links and certificates are sent here, so it is needed for this event.' : 'Feedback and certificates are off for this event, so an email is not needed.' })),
    h('div', { style: 'align-self:end' }, maGo),
    h('div', { style: 'grid-column:1/-1' }, maMsg));
  manual.addEventListener('submit', (e) => {
    e.preventDefault();
    clear(maMsg);
    const body2 = { student_id: maId.value.trim(), full_name: maName.value.trim(), email: maMail.value.trim() };
    if (!body2.student_id || !body2.full_name) { maMsg.append(errBox('Enter the Student ID/ARN number and the full name.')); return; }
    if (needEmail && !body2.email) { maMsg.append(errBox('Enter the email address: feedback and certificates use it to confirm who the student is.')); return; }
    maGo.disabled = true;
    api<{ created: boolean; already_checked_in: boolean; registration: { full_name: string } }>('POST', `staff/events/${evId}/attendance/`, body2).then(
      (r) => {
        maGo.disabled = false;
        const who = r.registration.full_name;
        const text = r.already_checked_in ? `${who} was already checked in.` : r.created ? `${who} added and checked in.` : `${who} checked in.`;
        toast(text);
        maMsg.append(h('p', { class: 'note', text }));
        maId.value = ''; maName.value = ''; maMail.value = '';
        maId.focus();
        void load();
      },
      (err: unknown) => {
        maGo.disabled = false;
        maMsg.append(errBox(fieldProblems(errText(err), (err as { fields?: Record<string, string> }).fields)));
      },
    );
  });
  const manualBox = h('details', { class: 'adm-more', ...(ev.registration_enabled ? {} : { open: true }) },
    h('summary', {}, h('b', { text: 'Record attendance by hand' }), ' ', h('small', { class: 'note', text: 'Walk-ins and students without a registration.' })),
    manual);

  const csv = btn('Download CSV', 'btn btn-ghost btn-sm');
  csv.addEventListener('click', () => {
    csv.disabled = true;
    downloadCsv(evId).then(() => toast('CSV downloaded.'), (e: unknown) => toast(e instanceof Error ? e.message : 'The export failed.')).finally(() => { csv.disabled = false; });
  });

  const canCheckIn = ctx.can('check_in_registration');
  put(body,
    eventPicker(ctx, 'adm-evsel2', 'Event', rerender),
    ev.registration_enabled ? null : h('div', { class: 'panel adm-off', role: 'note' },
      h('b', { text: 'No online registration for this event.' }), ' ',
      h('span', { text: canCheckIn ? 'Students cannot sign up on the site. Record who attended below, with the email if feedback or certificates are on.' : 'Students cannot sign up on the site.' })),
    // Registration off: the manual form is the main tool, so it comes first and open. Otherwise door check-in leads.
    canCheckIn && !ev.registration_enabled ? manualBox : null,
    canCheckIn ? ci : null,
    canCheckIn && ev.registration_enabled ? manualBox : null,
    searchForm,
    list,
    h('div', { class: 'rowline' },
      ctx.can('export_registrations') ? csv : null,
      ctx.can('check_in_registration') ? h('a', { class: 'btn btn-ghost btn-sm', href: `/staff/checkin/${evId}/`, text: 'Open scanner page' }) : null),
  );
  return load();
};
