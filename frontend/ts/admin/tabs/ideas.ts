/** Admin > Event Ideas: suggestions sent from the public form, newest first. Mark them New, Under Review, Planned or Archived.
 *  Data: GET /api/v1/staff/ideas/?status=&page=, PATCH / DELETE /api/v1/staff/ideas/{id}/ (permission events.review_ideas). */
import { api } from '../../api/client';
import { btn, clear, errBox, errText, h, pager, select, toast, twoStep } from '../dom';
import { IDEA_STATUSES, ideaStatusLabel, type IdeaStatus } from '../pure';
import type { TabModule } from '../types';
import { noAccess } from '../types';
import { statusLine } from '../ui2';

interface Idea { id: number; title: string; description: string; event_type: string; name: string; email: string; status: IdeaStatus; created_at: string }
interface Listing { results: Idea[]; counts: Record<IdeaStatus, number>; page: number; pages: number; total: number }

export const ideas: TabModule = async (body, ctx, alive) => {
  if (!ctx.can('review_ideas')) return void body.append(noAccess('read or sort event ideas'));
  let filter: IdeaStatus | '' = '';
  let page = 1;
  const status = statusLine();
  const chips = h('div', { class: 'ax-chips', role: 'group', 'aria-label': 'Filter ideas by status' });
  const list = h('div');
  const when = (iso: string): string => {
    try { return new Date(iso).toLocaleString('en-GB', { timeZone: ctx.tz, dateStyle: 'medium', timeStyle: 'short' }); } catch { return iso; }
  };

  function drawChips(counts: Record<IdeaStatus, number>): void {
    clear(chips);
    const all = IDEA_STATUSES.reduce((n, s) => n + (counts[s] ?? 0), 0);
    const make = (value: IdeaStatus | '', label: string, n: number): void => {
      const b = h('button', { type: 'button', class: 'btn btn-ghost btn-sm ax-tap', 'aria-pressed': String(filter === value) }, label, h('span', { class: 'ax-badge', text: String(n), 'aria-label': `${n} ideas` }));
      b.addEventListener('click', () => { filter = value; page = 1; void load(); });
      chips.append(b);
    };
    make('', 'All', all);
    for (const s of IDEA_STATUSES) make(s, ideaStatusLabel(s), counts[s] ?? 0);
  }

  function card(it: Idea): HTMLElement {
    const sel = select({}, IDEA_STATUSES.map((s): [string, string] => [s, ideaStatusLabel(s)]), it.status);
    sel.setAttribute('aria-label', `Status of "${it.title}"`);
    sel.addEventListener('change', () => {
      const next = sel.value as IdeaStatus;
      sel.disabled = true;
      status.say('Saving...');
      api('PATCH', `staff/ideas/${it.id}/`, { status: next }).then(
        () => { status.say(`"${it.title}" is now ${ideaStatusLabel(next)}.`, 'ok'); toast(`Marked ${ideaStatusLabel(next)}.`); void load(); },
        (e: unknown) => { sel.value = it.status; sel.disabled = false; status.say(errText(e), 'err'); },
      );
    });
    const del = btn('Delete', 'btn btn-ghost btn-sm ax-tap');
    del.addEventListener('click', () => {
      if (!twoStep(del)) return;
      api('DELETE', `staff/ideas/${it.id}/`).then(
        () => { status.say('Idea deleted.', 'ok'); toast('Deleted.'); void load(); },
        (e: unknown) => status.say(errText(e), 'err'),
      );
    });
    const who = [it.name, it.email].filter(Boolean).join(' · ');
    return h('article', { class: 'ax-idea' },
      h('h4', { text: it.title }),
      h('p', { text: it.description }),
      h('p', { class: 'ax-meta', text: [it.event_type ? `Type: ${it.event_type}` : '', who ? `From: ${who}` : 'Sent without a name', when(it.created_at)].filter(Boolean).join(' · ') }),
      h('div', { class: 'rowline' }, h('label', {}, 'Status', sel), del));
  }

  async function load(): Promise<void> {
    let data: Listing;
    try {
      data = await api<Listing>('GET', `staff/ideas/?${filter ? `status=${filter}&` : ''}page=${page}`);
    } catch (e) {
      if (!alive()) return;
      clear(list);
      list.append(errBox(errText(e)));
      return;
    }
    if (!alive()) return;
    if (!data.results.length && page > 1) { page = Math.max(1, data.pages); return void load(); } // the last row of a page was moved or deleted
    drawChips(data.counts);
    clear(list);
    if (!data.results.length) list.append(h('p', { class: 'note', text: filter ? `No ideas are marked ${ideaStatusLabel(filter)}.` : 'No ideas yet. Suggestions sent from the public form will appear here.' }));
    for (const it of data.results) list.append(card(it));
    if (data.pages > 1) list.append(pager(data.page, data.pages, (p) => { page = p; void load(); }));
  }

  body.append(
    h('p', { class: 'note', text: 'Ideas visitors suggest for future events, newest first. Names and emails are private to organisers and are removed automatically after the retention period.' }),
    chips, status.el, list);
  await load();
};
