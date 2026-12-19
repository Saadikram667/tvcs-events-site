/** Admin > Team: add, edit, hide and remove the cards on the Our Team page, and add, rename, reorder and delete its groups. Data: /api/v1/team/ (society.manage_team).
 *  A profile photo is uploaded straight to storage first (category `prof`), then attached by id when the card is saved. */
import { api, ApiError } from '../../api/client';
import { classifyFile, uploadFiles } from '../../media/upload';
import { btn, clear, errBox, errText, h, input, select, toast, twoStep } from '../dom';
import type { TabModule } from '../types';
import { forbidden, loadSite, mayTry, slotCard } from '../ui2';

interface Member {
  id: number; group: string; name: string; role: string; bio: string;
  position: number; published: boolean; photo_id: number | null; photo_url: string;
  /** '' = none (initials), or one of the two illustrated fallbacks. An uploaded photo always wins. */
  avatar: '' | 'male' | 'female';
}
interface Group { id: string; pk: number; label: string; intro: string; builtin: boolean; count: number }
interface Listing { items: Member[]; groups: Group[] }

const IMAGES = 'image/jpeg,image/png,image/webp,image/gif,image/avif';
const BLANK: Member = { id: 0, group: 'chair', name: '', role: '', bio: '', position: 0, published: true, photo_id: null, photo_url: '', avatar: '' };
const AVATARS: [string, string][] = [['', 'None (initials)'], ['male', 'Male (illustrated)'], ['female', 'Female (illustrated)']];
const avatarSrc = (a: string): string => `/static/img/avatar-${a}.svg`;

/** Small round preview: the photo if there is one, else the chosen avatar, else initials. A missing avatar image shows a neutral circle. */
function portraitPreview(photoUrl: string, avatar: string, name: string): HTMLElement {
  const box = h('span', { class: 'ax-av' });
  const url = photoUrl || (avatar ? avatarSrc(avatar) : '');
  if (url) {
    const img = h('img', { src: url, alt: '' });
    img.addEventListener('error', () => img.remove()); // avatar art not there yet: leave the neutral circle
    box.append(img);
  } else box.append((name.trim()[0] ?? '?').toUpperCase());
  return box;
}

const problem = (e: unknown): string => {
  const f = (e as { fields?: Record<string, string> }).fields;
  return errText(e) + (f ? ` ${Object.entries(f).map(([k, v]) => `${k}: ${v}`).join(' ')}` : '');
};

function photoProblem(file: File): string {
  const c = classifyFile(file);
  if (!c.ok) return c.reason === 'size' ? 'That photo is larger than 10 MB.' : 'Use a JPG, PNG, WebP, GIF or AVIF photo.';
  return c.kind === 'image' ? '' : 'Choose a photo, not a video.';
}

function editor(m: Member, groups: Group[], done: () => void): HTMLElement {
  const isNew = m.id === 0;
  const f = {
    group: select({}, groups.map((g): [string, string] => [g.id, g.label]), m.group),
    name: input({ type: 'text', value: m.name, maxlength: 80, autocomplete: 'off' }),
    role: input({ type: 'text', value: m.role, maxlength: 80, autocomplete: 'off' }),
    bio: h('textarea', { maxlength: 300, rows: 3 }),
    pos: input({ type: 'number', min: 0, max: 9999, value: isNew ? '' : m.position }),
    pub: input({ type: 'checkbox', checked: m.published }),
    file: input({ type: 'file', accept: IMAGES }),
    drop: input({ type: 'checkbox' }),
    avatar: select({}, AVATARS, m.avatar),
  };
  f.bio.value = m.bio;
  // Preview next to the portrait upload: a chosen file beats the saved photo, which beats the avatar.
  const prevHost = h('div', { class: 'ax-avprev' });
  let blob = '';
  const drawPreview = (): void => {
    clear(prevHost);
    const chosen = f.file.files?.[0];
    if (blob) { URL.revokeObjectURL(blob); blob = ''; }
    if (chosen && !photoProblem(chosen)) blob = URL.createObjectURL(chosen);
    const photo = blob || (f.drop.checked ? '' : m.photo_url);
    prevHost.append(portraitPreview(photo, f.avatar.value, f.name.value),
      h('small', { class: 'note', style: 'margin:0', text: photo ? 'The photo is used; the avatar is only the fallback.' : f.avatar.value ? 'No photo, so this avatar shows.' : 'No photo or avatar: the card shows initials.' }));
  };
  for (const el of [f.file, f.avatar, f.drop, f.name]) el.addEventListener('change', drawPreview);
  drawPreview();
  const note = h('small', { class: 'note', 'aria-live': 'polite' });
  const msg = h('div');
  const lab = (t: string, el: HTMLElement): HTMLElement => h('div', {}, h('label', {}, t, el));
  const check = (t: string, el: HTMLElement): HTMLElement => h('div', {}, h('label', { style: 'display:flex;gap:8px;align-items:center' }, el, t));
  const save = btn(isNew ? 'Add to the team page' : 'Save changes', 'btn btn-red btn-sm');

  async function submit(): Promise<void> {
    clear(msg);
    const name = f.name.value.trim();
    if (!name) { msg.append(errBox('Enter a name.')); f.name.focus(); return; }
    const file = f.file.files?.[0];
    const bad = file ? photoProblem(file) : '';
    if (bad) { msg.append(errBox(bad)); return; }
    save.disabled = true;
    let photoId: number | null | undefined; // undefined: leave the photo as it is
    if (file) {
      note.textContent = 'Uploading photo...';
      const [r] = await uploadFiles([file], { category: 'prof', altText: name }, {
        onFileProgress: (_i, fr) => { note.textContent = `Uploading photo... ${Math.round(fr * 100)}%`; },
      });
      if (!r?.ok) {
        save.disabled = false;
        note.textContent = '';
        msg.append(errBox(r && !r.ok ? r.error.message : 'The photo upload failed.'));
        return;
      }
      photoId = r.item.id;
    } else if (f.drop.checked) {
      photoId = null;
    }
    const body: Record<string, unknown> = { group: f.group.value, name, role: f.role.value.trim(), bio: f.bio.value.trim(), published: f.pub.checked, avatar: f.avatar.value };
    if (f.pos.value !== '') body['position'] = Number(f.pos.value);
    if (photoId !== undefined) body['photo_id'] = photoId;
    try {
      await api<Member>(isNew ? 'POST' : 'PATCH', isNew ? 'team/' : `team/${m.id}/`, body);
    } catch (e) {
      save.disabled = false;
      note.textContent = '';
      msg.append(errBox(problem(e)));
      if (typeof photoId === 'number') void api('DELETE', `media/${photoId}/`).catch(() => undefined); // do not leave the new photo orphaned
      return;
    }
    toast(isNew ? 'Added. It shows on the Our Team page now.' : 'Saved.');
    done();
  }
  save.addEventListener('click', () => void submit());

  const del = btn('Remove from team page');
  del.addEventListener('click', () => {
    if (!twoStep(del)) return;
    api('DELETE', `team/${m.id}/`).then(
      () => { toast('Removed.'); done(); },
      (e: unknown) => msg.append(errBox(errText(e))),
    );
  });

  return h('div', { class: 'er' },
    lab('Group', f.group), lab('Full name', f.name), lab('Post or role (the small tag, optional)', f.role),
    lab('Short description (up to 300 characters, optional)', f.bio),
    lab(m.photo_url ? 'Replace the photo (square 1:1 fits best; JPG, PNG, WebP, GIF or AVIF, up to 10 MB)' : 'Photo (square 1:1 fits best; JPG, PNG, WebP, GIF or AVIF, up to 10 MB)', f.file),
    m.photo_url ? check('Remove the current photo', f.drop) : null,
    h('div', {}, h('label', {}, 'Illustrated avatar (used only when there is no photo)', f.avatar), prevHost,
      h('small', { class: 'note', text: 'An uploaded photo always wins. The avatar is the fallback; "None" shows the member\'s initials.' })),
    lab('Order in its group (0 comes first; blank adds to the end)', f.pos),
    check('Show on the public Our Team page', f.pub),
    h('div', { style: 'grid-column:1/-1' }, h('div', { class: 'rowline', style: 'margin:0' }, save, isNew ? null : del), note, msg));
}

/** The headings of the Our Team page: add one, rename it, move it up or down, delete it once it is empty. */
function groupManager(groups: Group[], reload: () => void): HTMLElement {
  const msg = h('div');
  const fail = (e: unknown): void => { clear(msg); msg.append(errBox(problem(e))); };
  const move = (i: number, d: number): void => {
    const ids = groups.map((g) => g.pk);
    const [x] = ids.splice(i, 1);
    ids.splice(i + d, 0, x as number);
    api('POST', 'team/groups/order/', { ids }).then(() => { toast('Order saved. The Our Team page follows it now.'); reload(); }, fail);
  };
  const rows = groups.map((g, i) => {
    const up = btn('Up'), down = btn('Down'), edit = btn('Edit');
    up.disabled = i === 0;
    down.disabled = i === groups.length - 1;
    up.addEventListener('click', () => move(i, -1));
    down.addEventListener('click', () => move(i, 1));
    const holder = h('div');
    edit.addEventListener('click', () => {
      if (holder.firstChild) { clear(holder); return; }
      const label = input({ type: 'text', value: g.label, maxlength: 60, autocomplete: 'off' });
      const intro = h('textarea', { maxlength: 200, rows: 2 });
      intro.value = g.intro;
      const save = btn('Save', 'btn btn-red btn-sm');
      save.addEventListener('click', () => {
        const body: Record<string, unknown> = { label: label.value.trim() };
        if (!g.builtin) body['intro'] = intro.value.trim();
        api('PATCH', `team/groups/${g.pk}/`, body).then(() => { toast('Saved.'); reload(); }, fail);
      });
      const del = btn('Delete group');
      del.addEventListener('click', () => {
        if (!twoStep(del)) return;
        api('DELETE', `team/groups/${g.pk}/`).then(() => { toast('Group deleted.'); reload(); }, fail);
      });
      holder.append(h('div', { class: 'er' },
        h('div', {}, h('label', {}, 'Heading on the page', label)),
        g.builtin ? h('small', { class: 'note', text: 'One of the four original groups: the line under its heading is edited in the Content tab, and it cannot be deleted.' })
          : h('div', {}, h('label', {}, 'One line under the heading (optional)', intro)),
        h('div', { class: 'rowline', style: 'margin:0' }, save, g.builtin ? null : del),
        g.builtin || g.count === 0 ? null : h('small', { class: 'note', text: 'To delete this group, first move or remove its people.' })));
    });
    return h('div', {}, h('div', { class: 'mmrow' },
      h('span', { class: 'mmcap' }, `${i + 1}. ${g.label}`, h('br'), h('small', { text: `${g.count} ${g.count === 1 ? 'person' : 'people'}${g.builtin ? '' : ' · added by you; hidden on the page until it has someone'}` })),
      up, down, edit), holder);
  });
  const nl = input({ type: 'text', maxlength: 60, autocomplete: 'off', placeholder: 'e.g. Alumni advisors' });
  const ni = input({ type: 'text', maxlength: 200, autocomplete: 'off', placeholder: 'One line under the heading (optional)' });
  const create = btn('Add group', 'btn btn-red btn-sm');
  create.addEventListener('click', () => {
    if (!nl.value.trim()) { clear(msg); msg.append(errBox('Enter a name for the group.')); nl.focus(); return; }
    api('POST', 'team/groups/', { label: nl.value.trim(), intro: ni.value.trim() }).then(() => { toast('Group added at the end. Move it where you want it, then add people to it.'); reload(); }, fail);
  });
  return h('details', { class: 'adm-more', style: 'margin-bottom:14px' },
    h('summary', { text: 'Groups on the Our Team page: add, rename and change the order' }),
    h('p', { class: 'note', text: 'Each group is a heading with its own cards, like Selected members. The page shows them top to bottom in this order. A group you add appears on the page once it has at least one person.' }),
    ...rows,
    h('div', { class: 'er', style: 'margin-top:12px' }, h('div', {}, h('label', {}, 'New group name', nl)), h('div', {}, h('label', {}, 'Line under the heading', ni)),
      h('div', { style: 'grid-column:1/-1' }, create)),
    msg);
}

function row(m: Member, groups: Group[], reload: () => void): HTMLElement {
  const holder = h('div');
  const edit = btn('Edit');
  edit.addEventListener('click', () => {
    if (holder.firstChild) { clear(holder); edit.textContent = 'Edit'; return; }
    holder.append(editor(m, groups, reload));
    edit.textContent = 'Close';
  });
  const detail = [m.role, m.published ? '' : 'Hidden', m.photo_url ? '' : m.avatar ? `${m.avatar === 'male' ? 'Male' : 'Female'} avatar` : 'No photo', `Order ${m.position}`].filter(Boolean).join(' · ');
  const thumb = m.photo_url || (m.avatar ? avatarSrc(m.avatar) : '');
  const th = thumb ? h('img', { class: 'mmt', src: thumb, alt: '', loading: 'lazy' }) : null;
  th?.addEventListener('error', () => { th.hidden = true; });
  return h('div', {},
    h('div', { class: 'mmrow' },
      th,
      h('span', { class: 'mmcap' }, m.name, h('br'), h('small', { text: detail })),
      edit),
    holder);
}

export const team: TabModule = async (body, ctx, alive) => {
  const list = h('div');
  const groupsHost = h('div');
  const addHost = h('div');
  const campus = h('div');
  let groups: Group[] = [];

  async function loadCampus(): Promise<void> {
    try {
      const items = await loadSite();
      if (!alive()) return;
      campus.append(slotCard({
        key: 'team_campus', title: 'Campus background', video: false, item: items['team_campus'] ?? null, canEdit: mayTry(ctx, 'manage_content'),
        help: 'One faded photograph of DHA Suffa University\'s DCK Campus, shown inside every member card on the Our Team page. Without one, the cards show only the portrait or avatar.',
      }));
    } catch (e) {
      if (alive()) campus.append(errBox(forbidden(e, 'change the campus background')));
    }
  }

  async function load(): Promise<void> {
    let data: Listing;
    try {
      data = await api<Listing>('GET', 'team/');
    } catch (e) {
      if (!alive()) return;
      clear(list);
      list.append(errBox(e instanceof ApiError && e.status === 403 ? 'Your role may not manage the team page.' : errText(e)));
      return;
    }
    if (!alive()) return;
    groups = data.groups;
    clear(list);
    clear(addHost);
    const wasOpen = groupsHost.querySelector('details')?.open ?? false;
    clear(groupsHost);
    groupsHost.append(groupManager(groups, () => void load()));
    if (wasOpen) groupsHost.querySelector('details')?.setAttribute('open', '');
    for (const g of data.groups) {
      const rows = data.items.filter((m) => m.group === g.id);
      list.append(h('h3', { style: 'margin:22px 0 4px', text: `${g.label} (${rows.length})` }));
      if (!rows.length) list.append(h('p', { class: 'note', text: 'Nobody added yet: the page shows placeholder cards for this group.' }));
      for (const m of rows) list.append(row(m, groups, () => void load()));
    }
  }

  const add = btn('Add a team member', 'btn btn-red btn-sm');
  add.addEventListener('click', () => {
    if (addHost.firstChild) return void clear(addHost);
    addHost.append(editor(BLANK, groups, () => void load()));
    addHost.querySelector<HTMLElement>('input[type=text]')?.focus();
  });
  body.append(
    h('p', { class: 'note', text: 'The Our Team page shows the groups below in this order. An original group with nobody in it keeps its placeholder cards.' }),
    campus, groupsHost, add, addHost, list);
  await Promise.all([loadCampus(), load()]);
};
