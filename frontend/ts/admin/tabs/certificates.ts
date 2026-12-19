import { ApiError, api } from '../../api/client';
import { btn, clear, errBox, errText, h, pager, put, table, td, toast } from '../dom';
import { countEligible, feedbackRequired, plural, type RegRow } from '../format';
import type { Page, TabModule } from '../types';
import { eventPicker, pickEvent } from './registrations';

interface Cert {
  id: number;
  public_id: string;
  student_name: string;
  event_name: string;
  issued_at: string;
  revoked_at: string | null;
}

const day = (iso: string): string => new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });

async function eligibleFor(eventId: number, reqCheckin: boolean, reqFeedback: boolean): Promise<number | null> {
  const rows: RegRow[] = [];
  try {
    for (let p = 1; p <= 40; p++) {
      const d = await api<Page<RegRow>>('GET', `staff/events/${eventId}/registrations/?page=${p}&page_size=100`);
      rows.push(...d.results);
      if (p >= d.pages) break;
    }
  } catch {
    return null;
  }
  return countEligible(rows, reqCheckin, reqFeedback);
}

const OFF_MSG = 'Certificates are turned off for this event. Turn them on in the Events section to issue or collect certificates.';
/** 409 certificates_off gets the same clear wording everywhere; other errors keep the server text. */
const certError = (e: unknown): string => (e instanceof ApiError && e.code === 'certificates_off' ? OFF_MSG : errText(e));

export const certificates: TabModule = async (body, ctx, alive) => {
  if (!ctx.can('view_certificate')) return void body.append(h('p', { class: 'note', text: 'Your role cannot see certificates.' }));
  const evId = pickEvent(ctx);
  if (evId === null) return void body.append(h('p', { text: 'No events yet.' }));
  const ev = ctx.events.find((e) => e.id === evId)!;
  let page = 1;
  const head = h('div');
  const list = h('div');

  async function loadHead(): Promise<void> {
    const needFb = feedbackRequired(ev);
    const off = !ev.certificates_enabled;
    const n = off ? 0 : ctx.can('view_registration') || ctx.can('view_event') ? await eligibleFor(evId!, ev.requires_checkin, needFb) : null;
    if (!alive()) return;
    clear(head);
    const label = n === null ? 'Issue all eligible certificates' : `Issue all eligible certificates (${n})`;
    const issue = btn(label, 'btn btn-red btn-sm', { disabled: n === 0 });
    const msg = h('div', { role: 'status' });
    issue.addEventListener('click', () => {
      issue.disabled = true;
      clear(msg);
      api<{ issued: number }>('POST', `staff/events/${evId}/certificates/bulk-issue/`).then(
        (r) => { toast(`${plural(r.issued, 'certificate')} issued.`); void loadHead(); void load(); },
        (e: unknown) => { issue.disabled = false; toast(certError(e)); msg.append(errBox(certError(e))); },
      );
    });
    const rule = `${ev.requires_checkin ? 'checked in' : 'registered'}${needFb ? ' and feedback sent' : ''}`;
    put(head,
      off ? errBox(OFF_MSG) : null,
      ctx.can('issue_certificate') ? issue : null,
      msg,
      h('p', { class: 'note', text: `Policy for this event: ${rule}${ev.requires_feedback && !ev.feedback_enabled ? ' (feedback is off, so it is not required)' : ''}. The server decides who is eligible.` }),
    );
  }

  async function load(): Promise<void> {
    let data: Page<Cert>;
    try {
      data = await api<Page<Cert>>('GET', `staff/certificates/?event=${evId}&page=${page}&page_size=25`);
    } catch (e) {
      if (alive()) { clear(list); list.append(errBox(errText(e))); }
      return;
    }
    if (!alive()) return;
    clear(list);
    const rows = data.results.map((c) => {
      const toggle = btn(c.revoked_at ? 'Restore' : 'Cancel certificate');
      toggle.addEventListener('click', () => {
        toggle.disabled = true;
        api('POST', `staff/certificates/${c.id}/${c.revoked_at ? 'restore' : 'revoke'}/`).then(
          () => { toast(c.revoked_at ? 'Certificate restored.' : 'Certificate cancelled.'); void load(); },
          (e: unknown) => { toggle.disabled = false; toast(certError(e)); },
        );
      });
      const tr = h('tr');
      tr.append(
        td(c.public_id), td(c.student_name), td(c.event_name), td(day(c.issued_at)), td(c.revoked_at ? 'Cancelled' : 'Valid'),
        td(h('a', { class: 'btn btn-ghost btn-sm', href: `/certificates/${encodeURIComponent(c.public_id)}.pdf`, target: '_blank', rel: 'noopener', text: 'PDF' }),
          ctx.can('revoke_certificate') ? toggle : null),
      );
      return tr;
    });
    put(list,
      h('div', { style: 'margin-top:16px' }, table('Certificates', ['Certificate ID', 'Student', 'Event', 'Issued', 'Status', { sr: 'Action' }], rows)),
      rows.length ? null : h('p', { class: 'note', text: 'No certificates for this event yet.' }),
      data.pages > 1 ? pager(data.page, data.pages, (p) => { page = p; void load(); }) : null,
    );
  }

  body.append(eventPicker(ctx, 'adm-ctsel', 'Event', () => ctx.goto('ct')), head, list);
  await Promise.all([loadHead(), load()]);
};
