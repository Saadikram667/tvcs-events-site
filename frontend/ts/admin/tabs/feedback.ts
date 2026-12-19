import { api } from '../../api/client';
import { btn, clear, errBox, errText, h, input, pager, put, toast, twoStep } from '../dom';
import { plural, testimonialQuote } from '../format';
import type { Ctx, Page, TabModule } from '../types';
import { eventPicker } from './registrations';

interface Fb {
  id: number;
  rating: number;
  /** "How useful was it?" 1 to 5; null on older responses. */
  usefulness: number | null;
  comment: string;
  student_name: string;
  student_id: string;
  event_name: string;
  created_at: string;
}
interface Testimonial { id: number; quote: string; attribution: string; rating: number | null; approved: boolean }

const stars = (n: number): string => '★'.repeat(n) + '☆'.repeat(5 - n);
const day = (iso: string): string => new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });

function approveForm(f: Fb, done: () => void): HTMLElement {
  const quote = h('textarea', { id: `tq-${f.id}`, maxlength: 300, rows: 3 });
  quote.value = testimonialQuote(f.comment);
  const who = input({ id: `ta-${f.id}`, maxlength: 60, value: 'A student', autocomplete: 'off' });
  const msg = h('div');
  const go = btn('Publish on the home page', 'btn btn-red btn-sm', { type: 'submit' });
  const form = h('form', { class: 'er', novalidate: true },
    h('div', { style: 'grid-column:1/-1' }, h('label', {}, 'Quote shown to the public (up to 300 characters)', quote)),
    h('div', {}, h('label', {}, 'Shown as (never use a full name without asking)', who)),
    h('div', { style: 'align-self:end' }, go), msg);
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    clear(msg);
    go.disabled = true;
    api('POST', 'staff/testimonials/', { quote: quote.value, attribution: who.value, rating: f.rating, approved: true }).then(
      () => { toast('Published as a public testimonial.'); done(); },
      (err: unknown) => { go.disabled = false; msg.append(errBox(errText(err))); },
    );
  });
  return form;
}

export const feedback: TabModule = async (body, ctx, alive) => {
  if (!ctx.can('view_feedback')) return void body.append(h('p', { class: 'note', text: 'Your role cannot read feedback.' }));
  let page = 1;
  const list = h('div');
  const tlist = h('div');

  async function load(): Promise<void> {
    let data: Page<Fb> & { average_rating: number | null; average_usefulness?: number | null };
    try {
      data = await api('GET', `staff/feedback/?page=${page}&page_size=25${ctx.eventId !== null ? `&event=${ctx.eventId}` : ''}`);
    } catch (e) {
      if (alive()) { clear(list); list.append(errBox(errText(e))); }
      return;
    }
    if (!alive()) return;
    clear(list);
    list.append(h('p', { class: 'note', style: 'margin:6px 0 14px', text: `${plural(data.total, 'response')} · average rating ${data.average_rating ?? '-'} / 5 · average usefulness ${data.average_usefulness ?? '-'} / 5. Names and Student IDs are shown here, for organisers only. Feedback is never public unless you approve a quote.` }));
    if (!data.results.length) list.append(h('p', { text: 'No feedback yet.' }));
    for (const f of data.results) {
      const del = btn('Delete');
      del.addEventListener('click', () => {
        if (!twoStep(del)) return;
        api('DELETE', `staff/feedback/${f.id}/`).then(() => { toast('Feedback deleted.'); void load(); }, (e: unknown) => toast(errText(e)));
      });
      const slot = h('div');
      const approve = btn('Approve as public testimonial');
      approve.addEventListener('click', () => {
        approve.hidden = true;
        slot.append(approveForm(f, () => { clear(slot); approve.hidden = false; void loadTestimonials(); }));
      });
      list.append(h('div', { class: 'rev' },
        h('div', { class: 's', 'aria-label': `${f.rating} out of 5 stars`, text: stars(f.rating) }),
        f.usefulness === null || f.usefulness === undefined ? null : h('small', { text: `Usefulness: ${f.usefulness} / 5` }),
        h('p', { text: f.comment || '(no comment)' }),
        h('small', { text: `${f.student_name} · ${f.student_id} · ${f.event_name} · ${day(f.created_at)}` }),
        h('div', { class: 'rowline', style: 'margin-top:10px' },
          ctx.can('change_testimonial') && f.comment ? approve : null, ctx.can('delete_feedback') ? del : null),
        slot));
    }
    if (data.pages > 1) list.append(pager(data.page, data.pages, (p) => { page = p; void load(); }));
  }

  async function loadTestimonials(): Promise<void> {
    if (!ctx.can('view_testimonial')) return;
    try {
      const t = await api<Page<Testimonial>>('GET', 'staff/testimonials/?page_size=50');
      if (!alive()) return;
      clear(tlist);
      const live = t.results.filter((x) => x.approved);
      tlist.append(h('h3', { style: 'margin-top:28px;font-size:18px', text: 'Public testimonials (shown on the home page)' }));
      if (!live.length) tlist.append(h('p', { class: 'note', text: 'None yet. The "What members say" strip stays hidden until one is approved.' }));
      for (const x of live) {
        const rm = btn('Remove from site');
        rm.addEventListener('click', () => {
          if (!twoStep(rm)) return;
          api('PATCH', `staff/testimonials/${x.id}/`, { approved: false }).then(() => { toast('Removed from the public site.'); void loadTestimonials(); }, (e: unknown) => toast(errText(e)));
        });
        tlist.append(h('div', { class: 'mmrow' }, h('span', { class: 'mmcap', text: `“${x.quote}” · ${x.attribution}` }), ctx.can('change_testimonial') ? rm : null));
      }
    } catch { /* optional section */ }
  }

  const picked = ctx.events.find((e) => e.id === ctx.eventId);
  put(body, eventPicker(ctx as Ctx, 'adm-fbsel', 'Show feedback for', () => ctx.goto('fb'), 'All events'),
    picked && !picked.feedback_enabled ? h('p', { class: 'note', text: 'Feedback is turned off for this event: students cannot send more, and certificates do not wait for it. Earlier responses are kept below.' }) : null,
    list, tlist);
  await Promise.all([load(), loadTestimonials()]);
};
