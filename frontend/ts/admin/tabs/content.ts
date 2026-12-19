/** Admin > Content: the wording on the public pages (Society page, team intros, contact details, FAQ, privacy, departments).
 *  Data: /api/v1/content/ (society.manage_content). A field left empty shows its [placeholder] on the site. */
import { api, ApiError } from '../../api/client';
import { btn, clear, errBox, errText, h, toast } from '../dom';
import type { TabModule } from '../types';

interface Item { key: string; label: string; kind: 'line' | 'text' | 'list'; limit: number; default: string; value: string }
interface Section { id: string; title: string; where: string; fields: Item[] }
interface Listing { sections: Section[] }

const problem = (e: unknown): string => {
  const f = (e as { fields?: Record<string, string> }).fields;
  return errText(e) + (f ? ` ${Object.entries(f).map(([k, v]) => `${k}: ${v}`).join(' ')}` : '');
};

function sectionBox(s: Section, saved: (data: Listing) => void): HTMLElement {
  const controls = new Map<string, HTMLInputElement | HTMLTextAreaElement>();
  const rows = s.fields.map((f) => {
    const common = { maxlength: f.limit, placeholder: f.default || 'Empty' };
    const el = f.kind === 'line' ? h('input', { type: 'text', autocomplete: 'off', ...common })
      : h('textarea', { rows: f.kind === 'list' ? 6 : 3, ...common });
    el.value = f.value;
    controls.set(f.key, el);
    return h('div', {}, h('label', {}, f.label, f.kind === 'list' ? h('small', { class: 'note', text: ' One per line. Students pick from this list when they register.' }) : null, el));
  });
  const filled = s.fields.filter((f) => f.value).length;
  const msg = h('div');
  const save = btn('Save this section', 'btn btn-red btn-sm');
  save.addEventListener('click', () => {
    clear(msg);
    const values: Record<string, string> = {};
    for (const f of s.fields) {
      const now = controls.get(f.key)?.value ?? '';
      if (now.trim() !== f.value.trim()) values[f.key] = now;
    }
    if (!Object.keys(values).length) { toast('Nothing changed.'); return; }
    save.disabled = true;
    api<Listing>('PATCH', 'content/', { values }).then(
      (data) => { toast('Saved. Reload the public page to see it.'); saved(data); },
      (e: unknown) => { save.disabled = false; msg.append(errBox(problem(e))); },
    );
  });
  return h('details', { class: 'panel', style: 'margin-top:12px' },
    h('summary', { style: 'cursor:pointer' }, h('b', { text: s.title }), ' ', h('small', { class: 'note', text: `${filled} of ${s.fields.length} filled in` })),
    h('p', { class: 'note', text: `Shown on: ${s.where}. Leave a box empty to show its [placeholder] text.` }),
    h('div', { class: 'er' }, rows, h('div', { style: 'grid-column:1/-1' }, h('div', { class: 'rowline', style: 'margin:0' }, save), msg)));
}

export const content: TabModule = async (body, _ctx, alive) => {
  const host = h('div');
  body.append(
    h('p', { class: 'note', text: 'Fill in the text that shows on the public pages. The people on the Our Team page are in the Our Team section, and events are in the Events section. Changes appear when the page is reloaded.' }),
    host);

  const draw = (data: Listing): void => {
    const open = new Set(Array.from(host.querySelectorAll('details[open]')).map((d) => d.querySelector('b')?.textContent ?? ''));
    clear(host);
    for (const s of data.sections) {
      const box = sectionBox(s, draw);
      if (open.has(s.title)) box.setAttribute('open', '');
      host.append(box);
    }
  };

  try {
    const data = await api<Listing>('GET', 'content/');
    if (alive()) draw(data);
  } catch (e) {
    if (alive()) host.append(errBox(e instanceof ApiError && e.status === 403 ? 'Your role may not edit the page wording.' : errText(e)));
  }
};
