import { api } from '../../api/client';
import { btn, clear, errBox, errText, h, input, select, toast, twoStep } from '../dom';
import { EVENT_TIME_ERROR, newEventTimes, plural, validateEventTimes, wallTime } from '../format';
import { THEMES, type Ctx, type StaffEvent, type TabModule } from '../types';

function row(e: StaffEvent, ctx: Ctx): HTMLElement {
  const canEdit = ctx.can('change_event');
  const lock = !canEdit;
  const f = {
    name: input({ type: 'text', value: e.name, maxlength: 100, disabled: lock }),
    category: input({ type: 'text', value: e.category, maxlength: 60, disabled: lock }),
    venue: input({ type: 'text', value: e.venue, maxlength: 100, disabled: lock }),
    starts: input({ type: 'datetime-local', value: wallTime(e.starts_at, ctx.tz), disabled: lock }),
    opens: input({ type: 'datetime-local', value: wallTime(e.registration_opens_at, ctx.tz), disabled: lock }),
    closes: input({ type: 'datetime-local', value: wallTime(e.registration_closes_at, ctx.tz), disabled: lock }),
    cap: input({ type: 'number', min: 1, max: 5000, value: e.capacity, disabled: lock }),
    wcap: input({ type: 'number', min: 0, max: 5000, value: e.waitlist_capacity, disabled: lock }),
    theme: select({ disabled: lock }, [['-1', 'Automatic'], ...THEMES.map((n, i): [string, string] => [String(i), n])], String(e.theme)),
    about: input({ type: 'text', value: e.about, maxlength: 600, disabled: lock }),
    pub: input({ type: 'checkbox', checked: e.published, disabled: lock }),
    reg: input({ type: 'checkbox', checked: e.registration_enabled, disabled: lock, 'aria-describedby': `sw-reg-${e.id}` }),
    fb: input({ type: 'checkbox', checked: e.feedback_enabled, disabled: lock, 'aria-describedby': `sw-fb-${e.id}` }),
    cert: input({ type: 'checkbox', checked: e.certificates_enabled, disabled: lock, 'aria-describedby': `sw-cert-${e.id}` }),
  };
  const initial = { starts: f.starts.value, opens: f.opens.value, closes: f.closes.value };
  const msg = h('div');
  const lab = (t: string, el: HTMLElement): HTMLElement => h('div', {}, h('label', {}, t, el));

  const save = btn('Save changes', 'btn btn-red btn-sm');
  save.addEventListener('click', () => {
    clear(msg);
    const patch: Record<string, unknown> = {};
    if (f.name.value !== e.name) patch['name'] = f.name.value;
    if (f.category.value !== e.category) patch['category'] = f.category.value;
    if (f.venue.value !== e.venue) patch['venue'] = f.venue.value;
    if (f.about.value !== e.about) patch['about'] = f.about.value;
    if (Number(f.cap.value) !== e.capacity) patch['capacity'] = Number(f.cap.value);
    if (Number(f.wcap.value) !== e.waitlist_capacity) patch['waitlist_capacity'] = Number(f.wcap.value);
    if (Number(f.theme.value) !== e.theme) patch['theme'] = Number(f.theme.value);
    if (f.pub.checked !== e.published) patch['published'] = f.pub.checked;
    if (f.reg.checked !== e.registration_enabled) patch['registration_enabled'] = f.reg.checked;
    if (f.fb.checked !== e.feedback_enabled) patch['feedback_enabled'] = f.fb.checked;
    if (f.cert.checked !== e.certificates_enabled) patch['certificates_enabled'] = f.cert.checked;
    const timesChanged = f.starts.value !== initial.starts || f.opens.value !== initial.opens || f.closes.value !== initial.closes;
    if (timesChanged) {
      const bad = validateEventTimes(f.opens.value, f.closes.value, f.starts.value);
      if (bad) { msg.append(errBox(bad)); toast(bad === EVENT_TIME_ERROR ? bad : 'Check the dates.'); return; }
      // Without an offset the server reads these in the society time zone.
      patch['starts_at'] = f.starts.value;
      patch['registration_opens_at'] = f.opens.value;
      patch['registration_closes_at'] = f.closes.value;
    }
    if (!Object.keys(patch).length) return void toast('Nothing to save.');
    save.disabled = true;
    api('PATCH', `staff/events/${e.id}/`, patch).then(
      async () => {
        toast('Saved.');
        await ctx.refreshEvents();
        ctx.goto('ev');
      },
      (err: unknown) => {
        save.disabled = false;
        const fields = (err as { fields?: Record<string, string> }).fields;
        msg.append(errBox(errText(err) + (fields ? ` ${Object.entries(fields).map(([k, v]) => `${k}: ${v}`).join(' ')}` : '')));
      },
    );
  });

  const del = btn('Delete', 'btn btn-ghost btn-sm', { 'data-act': 'delev' });
  del.addEventListener('click', () => {
    if (!twoStep(del)) return;
    api('DELETE', `staff/events/${e.id}/`).then(
      async () => { toast('Event deleted.'); await ctx.refreshEvents(); ctx.goto('ev'); },
      (err: unknown) => msg.append(errBox(errText(err))),
    );
  });

  const status = `${e.published ? 'Public' : 'Hidden'} · ${plural(e.seats_taken, 'confirmed seat')} of ${e.capacity} · ${e.waitlist_count} of ${e.waitlist_capacity} waitlist places · ${e.checked_in_count} checked in`;
  const sw = (box: HTMLInputElement, id: string, label: string, help: string): HTMLElement =>
    h('div', {}, h('label', {}, box, h('b', { text: label })), h('small', { class: 'hint', id, text: help }));
  // Rarely changed settings sit in an expandable group so the common fields stay short.
  const more = h('details', { class: 'adm-more', style: 'grid-column:1/-1' },
    h('summary', {}, h('b', { text: 'Page theme and page text' })),
    h('div', { class: 'er', style: 'margin-top:10px' }, lab('Page theme', f.theme), lab('About this event (shown on its page)', f.about)));
  const badge = (on: boolean, label: string): HTMLElement => h('span', { class: `adm-badge${on ? ' on' : ''}`, text: `${label} ${on ? 'on' : 'off'}` });
  return h('div', { class: 'er' },
    h('div', { style: 'grid-column:1/-1' }, h('b', { text: e.name }), ' ', badge(e.registration_enabled, 'Registration'), badge(e.feedback_enabled, 'Feedback'), badge(e.certificates_enabled, 'Certificates'),
      e.published ? null : h('span', { class: 'adm-badge', text: 'Hidden' })),
    lab('Name', f.name), lab('Category', f.category), lab('Venue', f.venue),
    lab('Event date', f.starts), lab('Registration opens', f.opens), lab('Registration closes', f.closes), lab('Seats', f.cap), lab('Waitlist places (0 = no waitlist)', f.wcap),
    h('div', {}, h('label', { style: 'display:flex;gap:8px;align-items:center' }, f.pub, 'Visible on the public site')),
    h('fieldset', { class: 'adm-sw', style: 'grid-column:1/-1' }, h('legend', { text: 'Event switches (each one works on its own)' }),
      sw(f.reg, `sw-reg-${e.id}`, 'Registration', 'Off: the public form and Register buttons are hidden. The event stays visible and staff record attendance by hand.'),
      sw(f.fb, `sw-fb-${e.id}`, 'Feedback', 'Off: no feedback links, event choice or submissions, and certificates no longer wait for feedback.'),
      sw(f.cert, `sw-cert-${e.id}`, 'Certificates', 'Off: no certificates are offered or collected. Feedback still works if it is on.')),
    more,
    h('div', { style: 'grid-column:1/-1' }, h('p', { class: 'note', style: 'margin:0 0 10px', text: `${status}. Times are in ${ctx.tz}.` }),
      h('div', { class: 'rowline', style: 'margin:0' },
        canEdit ? save : null,
        ctx.can('delete_event') ? del : null,
        ctx.can('check_in_registration') ? h('a', { class: 'btn btn-ghost btn-sm', href: `/staff/checkin/${e.id}/`, text: 'Open check-in page' }) : null),
      msg),
  );
}

/** New event: every field a public event needs, including when registration opens and closes. It starts hidden. */
function createForm(ctx: Ctx): HTMLElement {
  const t = newEventTimes(new Date(), ctx.tz);
  const f = {
    name: input({ type: 'text', maxlength: 100, placeholder: 'Event name' }),
    category: input({ type: 'text', maxlength: 60, value: 'Workshops' }),
    venue: input({ type: 'text', maxlength: 100, placeholder: 'Venue' }),
    starts: input({ type: 'datetime-local', value: t.starts }),
    opens: input({ type: 'datetime-local', value: t.opens }),
    closes: input({ type: 'datetime-local', value: t.closes }),
    cap: input({ type: 'number', min: 1, max: 5000, value: 50 }),
    wcap: input({ type: 'number', min: 0, max: 5000, value: 10 }),
  };
  const lab = (text: string, el: HTMLElement): HTMLElement => h('div', {}, h('label', {}, text, el));
  const msg = h('div');
  const create = btn('Create event', 'btn btn-red btn-sm');
  create.addEventListener('click', () => {
    clear(msg);
    if (!f.name.value.trim() || !f.venue.value.trim()) return void msg.append(errBox('Enter the event name and venue.'));
    const bad = validateEventTimes(f.opens.value, f.closes.value, f.starts.value);
    if (bad) return void msg.append(errBox(bad));
    create.disabled = true;
    api<{ event: StaffEvent }>('POST', 'staff/events/', {
      name: f.name.value.trim(), category: f.category.value.trim() || 'Workshops', venue: f.venue.value.trim(), capacity: Number(f.cap.value) || 50, waitlist_capacity: Number(f.wcap.value),
      theme: -1, about: '', published: false, starts_at: f.starts.value, registration_opens_at: f.opens.value, registration_closes_at: f.closes.value,
      registration_enabled: true, feedback_enabled: true, certificates_enabled: true,
    }).then(
      async () => { toast('Event created. It stays hidden until you tick "Visible on the public site".'); await ctx.refreshEvents(); ctx.goto('ev'); },
      (err: unknown) => { create.disabled = false; msg.append(errBox(errText(err))); },
    );
  });
  return h('details', { class: 'adm-more', style: 'margin-bottom:14px' },
    h('summary', {}, h('b', { text: 'Add a new event' })),
    h('div', { class: 'er', style: 'margin-top:10px' },
      lab('Name', f.name), lab('Category', f.category), lab('Venue', f.venue),
      lab('Event date', f.starts), lab('Registration opens', f.opens), lab('Registration closes', f.closes), lab('Seats', f.cap), lab('Waitlist places (0 = no waitlist)', f.wcap),
      h('div', { style: 'grid-column:1/-1' }, create, msg)));
}

export const events: TabModule = (body, ctx) => {
  if (!ctx.can('view_event')) return void body.append(h('p', { class: 'note', text: 'Your role cannot see events.' }));
  if (ctx.can('add_event')) body.append(createForm(ctx));
  if (!ctx.events.length) body.append(h('p', { text: 'No events yet.' }));
  for (const e of ctx.events) body.append(row(e, ctx));
};
