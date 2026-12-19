/** Admin > Site Settings (first part): homepage panel media and the footer contacts / social links.
 *  Panels: GET / PUT /api/v1/site/staff/. Contacts: the content API (/api/v1/content/, keys contact_email, contact_instagram, contact_linkedin, contact_place). */
import { api } from '../../api/client';
import { btn, clear, errBox, h, input, toast } from '../dom';
import { contactPreview, validateEmail, validateInstagram, validateLinkedin, type ContactKind } from '../pure';
import type { TabModule } from '../types';
import { forbidden, loadSite, mayTry, problem, slotCard, statusLine } from '../ui2';

interface Item { key: string; label: string; kind: string; limit: number; default: string; value: string }
interface Listing { sections: { fields: Item[] }[] }

const PANELS: { key: 'panel_past' | 'panel_team' | 'panel_memories'; title: string; help: string }[] = [
  { key: 'panel_past', title: 'What you missed', help: 'Background for the "What you missed" panel on the homepage.' },
  { key: 'panel_team', title: 'Meet the team', help: 'The group photograph for the "Meet the team" panel: one group photo of the elected and selected members only.' },
  { key: 'panel_memories', title: 'Behind the scenes', help: 'Background for the "Behind the scenes" panel, which leads to the Memories page.' },
];

const CONTACTS: { key: string; kind: ContactKind; label: string; example: string; check: (v: string) => string }[] = [
  { key: 'contact_email', kind: 'email', label: 'Contact email', example: 'name@example.com', check: validateEmail },
  { key: 'contact_instagram', kind: 'instagram', label: 'Instagram', example: '@name or https://instagram.com/name', check: validateInstagram },
  { key: 'contact_linkedin', kind: 'linkedin', label: 'LinkedIn', example: 'https://linkedin.com/company/name', check: validateLinkedin },
  { key: 'contact_place', kind: 'place', label: 'Office or place', example: 'Room and building, as visitors should read it', check: () => '' },
];

function contactsCard(fields: Map<string, Item>, canEdit: boolean): HTMLElement {
  const status = statusLine();
  const controls = new Map<string, HTMLInputElement>();
  const errors = new Map<string, HTMLElement>();
  const preview = h('ul', { class: 'ax-links', 'aria-label': 'How the footer links will appear' });
  const rows: HTMLElement[] = [];

  function drawPreview(): void {
    clear(preview);
    for (const c of CONTACTS) {
      const p = c.check(controls.get(c.key)?.value ?? '') ? null : contactPreview(c.kind, controls.get(c.key)?.value ?? '');
      preview.append(h('li', {}, p
        ? (p.href ? h('a', { href: p.href, target: '_blank', rel: 'noopener noreferrer', text: p.label }) : h('span', { text: p.label }))
        : h('span', { class: 'ax-hidden-entry', text: `${c.label}: hidden` })));
    }
  }

  for (const c of CONTACTS) {
    const f = fields.get(c.key);
    if (!f) continue;
    const el = input({ type: 'text', maxlength: f.limit, autocomplete: 'off', placeholder: c.example, value: f.value });
    el.disabled = !canEdit;
    const err = h('div', { class: 'ax-field-err', role: 'alert' });
    el.addEventListener('input', () => { err.textContent = c.check(el.value); el.setAttribute('aria-invalid', String(!!err.textContent)); drawPreview(); });
    controls.set(c.key, el);
    errors.set(c.key, err);
    rows.push(h('div', {}, h('label', {}, c.label, el), err));
  }

  const save = btn('Save contacts', 'btn btn-red btn-sm ax-tap');
  save.addEventListener('click', () => {
    const values: Record<string, string> = {};
    const invalid: HTMLInputElement[] = [];
    for (const c of CONTACTS) {
      const el = controls.get(c.key);
      const f = fields.get(c.key);
      if (!el || !f) continue;
      const bad = c.check(el.value);
      const err = errors.get(c.key);
      if (err) err.textContent = bad;
      el.setAttribute('aria-invalid', String(!!bad));
      if (bad) invalid.push(el);
      if (el.value.trim() !== f.value.trim()) values[c.key] = el.value.trim();
    }
    if (invalid[0]) { invalid[0].focus(); return status.say('Fix the highlighted links first.', 'err'); }
    if (!Object.keys(values).length) return status.say('Nothing changed.');
    save.disabled = true;
    api<Listing>('PATCH', 'content/', { values }).then(
      (data) => {
        for (const s of data.sections) for (const f of s.fields) if (fields.has(f.key)) fields.set(f.key, f);
        status.say('Saved. Reload the public page to see it.', 'ok');
        toast('Saved.');
      },
      (e: unknown) => status.say(problem(e), 'err'),
    ).finally(() => { save.disabled = false; });
  });

  drawPreview();
  return h('section', { class: 'panel ax-card' },
    h('p', { class: 'note', text: 'These show in the site footer. A box left empty, or still showing its [placeholder], is hidden on the public site, so nothing broken is ever shown.' }),
    h('div', { class: 'er' }, rows),
    h('p', { class: 'ax-cap', text: 'How it will appear in the footer' }), preview,
    canEdit ? h('div', { class: 'rowline' }, save) : h('p', { class: 'note', text: 'Your role can look at these but not change them.' }),
    status.el);
}

export const siteSettings: TabModule = async (body, ctx, alive) => {
  const panels = h('div');
  const contacts = h('div');
  const canEdit = mayTry(ctx, 'manage_content');
  body.append(
    h('h3', { style: 'margin:18px 0 0', text: 'Homepage panels' }),
    h('p', { class: 'note', text: 'Replace the background of each feature panel with real TVCS media. Upload a photo, or an MP4 or WebM clip of at most 5 seconds and 8 MB. Clips are muted and loop inline. The five-second limit applies only to these panel backgrounds.' }),
    panels,
    h('h3', { style: 'margin:28px 0 0', text: 'Footer contacts and social links' }),
    contacts);

  async function loadPanels(): Promise<void> {
    try {
      const items = await loadSite();
      if (!alive()) return;
      for (const p of PANELS) panels.append(slotCard({ ...p, video: true, item: items[p.key] ?? null, canEdit }));
    } catch (e) {
      if (alive()) panels.append(errBox(forbidden(e, 'change the homepage panels')));
    }
  }
  async function loadContacts(): Promise<void> {
    try {
      const data = await api<Listing>('GET', 'content/');
      if (!alive()) return;
      const fields = new Map<string, Item>();
      for (const s of data.sections) for (const f of s.fields) fields.set(f.key, f);
      contacts.append(contactsCard(fields, canEdit));
    } catch (e) {
      if (alive()) contacts.append(errBox(forbidden(e, 'edit the footer contacts')));
    }
  }
  await Promise.all([loadPanels(), loadContacts()]);
};
