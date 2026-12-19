/** Shared pieces for the media, team, ideas and site-settings tabs: status line, focal-point picker, gallery manager and the site-media card. */
import '../../styles/admin-extra.css';
import { api, ApiError } from '../api/client';
import {
  ACCEPT_ATTR, CATEGORY_LABEL, checkSiteFile, precheckFiles, uploadedMessage, uploadFiles, videoLimitMb,
  type MediaCategory, type MediaItem, type MediaKind, type UploadMeta,
} from '../media/upload';
import { btn, clear, errBox, errText, h, input, select, toast, twoStep } from './dom';
import { formatBytes } from './format';
import { clampFocus, focusFromPoint, objectPosition, stepFocus } from './pure';
import type { Ctx } from './types';

export const changed = (): void => void window.dispatchEvent(new CustomEvent('tvcs:media-changed'));

/** /staff/me/ only lists the events.* permissions, so a media/team/content permission is "unknown" there: let the server decide. */
export const mayTry = (ctx: Ctx, perm: string): boolean => ctx.can(perm) || !(perm in ctx.me.permissions);

/** Error text plus the server's per-field notes. */
export function problem(e: unknown): string {
  const f = e instanceof ApiError ? e.fields : undefined;
  return errText(e) + (f ? ` ${Object.values(f).join(' ')}` : '');
}

export const forbidden = (e: unknown, what: string): string => (e instanceof ApiError && e.status === 403 ? `Your role may not ${what}.` : problem(e));

// ------------------------------------------------------------------ live status line
export interface Status { el: HTMLElement; say(message: string, kind?: 'ok' | 'err' | ''): void }
export function statusLine(): Status {
  const el = h('p', { class: 'ax-status', role: 'status', 'aria-live': 'polite' });
  return { el, say(message, kind = '') { el.textContent = message; el.className = `ax-status${kind ? ` ax-${kind}` : ''}`; } };
}

// ------------------------------------------------------------------ media elements
const reduced = (): boolean => typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;

/** A muted, looping inline clip; stays on its first frame when the visitor prefers reduced motion. */
export function bgVideo(url: string): HTMLVideoElement {
  const v = h('video', { src: url, loop: true, playsinline: true, preload: 'metadata', 'aria-hidden': 'true', tabindex: -1 });
  v.muted = true;
  v.defaultMuted = true;
  if (!reduced()) { v.autoplay = true; void v.play().catch(() => undefined); }
  return v;
}

/** A picture or clip that fills its box without stretching (object-fit: cover) around the focal point. */
export function coverMedia(kind: MediaKind, url: string, x: number, y: number): HTMLElement {
  const el = kind === 'video' ? bgVideo(url) : h('img', { src: url, alt: '', loading: 'lazy', draggable: 'false' });
  el.className = 'ax-cover';
  el.style.objectPosition = objectPosition(x, y);
  return el;
}

// ------------------------------------------------------------------ focal point picker
export interface Focus { x: number; y: number }
export interface FocusEditor { el: HTMLElement; get(): Focus; set(x: number, y: number): void }

/** The whole picture (or clip) with a crosshair: click, drag or use the arrow keys; two number boxes do the same without a pointer. */
export function focusEditor(o: { kind: MediaKind; url: string; x: number; y: number; label: string; onChange?: (f: Focus) => void }): FocusEditor {
  let fx = clampFocus(o.x);
  let fy = clampFocus(o.y);
  const media = o.kind === 'video' ? bgVideo(o.url) : h('img', { src: o.url, alt: '', draggable: 'false' });
  const cross = h('span', { class: 'ax-cross', 'aria-hidden': 'true' });
  const pad = h('div', {
    class: 'ax-fp', role: 'slider', tabindex: 0, 'aria-valuemin': 0, 'aria-valuemax': 100,
    'aria-label': `${o.label}: focal point. Use the arrow keys (Shift for bigger steps), or click or drag on the picture.`,
  }, media, cross);
  const nx = input({ type: 'number', min: 0, max: 100, step: 1, inputmode: 'numeric' });
  const ny = input({ type: 'number', min: 0, max: 100, step: 1, inputmode: 'numeric' });
  nx.setAttribute('aria-label', `${o.label}: horizontal focal point, percent from the left`);
  ny.setAttribute('aria-label', `${o.label}: vertical focal point, percent from the top`);

  const apply = (x: number, y: number, notify = true): void => {
    fx = clampFocus(x);
    fy = clampFocus(y);
    cross.style.left = `${fx}%`;
    cross.style.top = `${fy}%`;
    pad.setAttribute('aria-valuenow', String(fx));
    pad.setAttribute('aria-valuetext', `${fx} percent from the left, ${fy} percent from the top`);
    nx.value = String(fx);
    ny.value = String(fy);
    if (notify) o.onChange?.({ x: fx, y: fy });
  };
  const pick = (e: PointerEvent): void => { const p = focusFromPoint(e.clientX, e.clientY, media.getBoundingClientRect()); apply(p.x, p.y); };
  pad.addEventListener('pointerdown', (e) => { pad.setPointerCapture(e.pointerId); pad.focus(); pick(e); });
  pad.addEventListener('pointermove', (e) => { if (pad.hasPointerCapture(e.pointerId)) pick(e); });
  pad.addEventListener('keydown', (e) => {
    const n = stepFocus(fx, fy, e.key, e.shiftKey);
    if (!n) return;
    e.preventDefault();
    apply(n.x, n.y);
  });
  nx.addEventListener('change', () => apply(Number(nx.value), fy));
  ny.addEventListener('change', () => apply(fx, Number(ny.value)));
  apply(fx, fy, false);
  const el = h('div', { class: 'ax-focus' }, pad,
    h('div', { class: 'ax-nums' },
      h('label', {}, 'Left to right (%)', nx), h('label', {}, 'Top to bottom (%)', ny)),
    h('p', { class: 'note', text: 'Click or drag on the picture to choose the part that must always stay in view, such as faces.' }));
  return { el, get: () => ({ x: fx, y: fy }), set: (x, y) => apply(x, y, false) };
}

// ------------------------------------------------------------------ one upload with progress
export async function uploadOne(file: File, meta: UploadMeta, onPercent?: (n: number) => void): Promise<MediaItem> {
  const [r] = await uploadFiles([file], meta, { onFileProgress: (_i, f) => onPercent?.(Math.round(f * 100)) });
  if (!r || !r.ok) throw new Error(r && !r.ok ? r.error.message : 'The upload failed.');
  return r.item;
}

// ------------------------------------------------------------------ gallery manager (an event's photos, or the team gallery)
interface StaffMedia extends MediaItem { status: string; original_name: string; size_bytes: number }
const GROUPS: MediaCategory[] = ['team', 'bts', 'prep'];

/** Upload form plus the list of files with delete. `eventId` null = the team gallery. Only team / bts / prep files are listed. */
export function mediaManager(o: { eventId: number | null; chooseGroup: boolean; alive: () => boolean; empty: string; canUpload?: boolean }): HTMLElement {
  const list = h('div');
  const progress = h('div', { 'aria-live': 'polite' });
  const status = statusLine();
  const host = h('div', { class: 'ax-mm' });
  // Team gallery: one server-filtered call per group, so profile photos, covers and site media (also event-less) never use up the 200 rows.
  const queries = o.eventId === null
    ? GROUPS.map((c) => `media/staff/?event=none&category=${c}&limit=200`)
    : [`media/staff/?event=${o.eventId}&limit=200`];

  async function load(): Promise<void> {
    let items: StaffMedia[];
    try {
      items = (await Promise.all(queries.map((q) => api<{ items: StaffMedia[] }>('GET', q)))).flatMap((r) => r.items)
        .sort((a, b) => b.created_at.localeCompare(a.created_at));
    } catch (e) {
      if (!o.alive()) return;
      clear(list);
      list.append(errBox(forbidden(e, 'manage photos and videos')));
      return;
    }
    if (!o.alive()) return;
    clear(list);
    items = items.filter((it) => GROUPS.includes(it.category));
    if (!items.length) list.append(h('p', { class: 'note', text: o.empty }));
    for (const it of items) {
      const th = it.kind === 'video'
        ? h('video', { class: 'mmt', muted: true, preload: 'metadata', src: it.url, 'aria-hidden': 'true' })
        : h('img', { class: 'mmt', src: it.url, alt: '', loading: 'lazy' });
      const del = btn('Delete', 'btn btn-ghost btn-sm ax-tap'); // no aria-label: twoStep swaps the text to "Press again to confirm"
      del.addEventListener('click', () => {
        if (!twoStep(del)) return;
        api('DELETE', `media/${it.id}/`).then(
          () => { status.say('Deleted.', 'ok'); toast('Deleted.'); changed(); void load(); },
          (e: unknown) => status.say(errText(e) === 'The request could not be completed.' ? 'Could not delete that file.' : errText(e), 'err'),
        );
      });
      const edit = btn('Edit', 'btn btn-ghost btn-sm ax-tap');
      const row = h('div', { class: 'mmrow' }, th,
        h('span', { class: 'mmcap' }, it.caption || it.original_name, h('br'),
          h('small', { text: `${CATEGORY_LABEL[it.category]} · ${it.kind} · ${formatBytes(it.size_bytes)}${it.status === 'ready' ? '' : ' · not finished uploading'}` }),
          it.alt_text ? h('br') : null, it.alt_text ? h('small', { text: `Description: ${it.alt_text}` }) : null,
          it.link_url ? h('br') : null, it.link_url ? h('small', { text: `Video link: ${it.link_url}` }) : null),
        edit, del);
      edit.addEventListener('click', () => {
        const title = input({ maxlength: 120, autocomplete: 'off', value: it.caption });
        const desc = it.kind === 'image' ? input({ maxlength: 150, autocomplete: 'off', value: it.alt_text }) : null;
        const linkIn = it.kind === 'image' ? input({ type: 'url', maxlength: 500, autocomplete: 'off', value: it.link_url ?? '', placeholder: 'https://youtu.be/...' }) : null;
        const group = o.chooseGroup ? select({}, GROUPS.map((k): [string, string] => [k, CATEGORY_LABEL[k]]), it.category) : null;
        const save = btn('Save', 'btn btn-red btn-sm ax-tap', { type: 'submit' });
        const cancel = btn('Cancel', 'btn btn-ghost btn-sm ax-tap');
        const form = h('form', { class: 'er', novalidate: true },
          h('div', {}, h('label', {}, 'Title (optional)', title)),
          desc ? h('div', {}, h('label', {}, 'Description (shown under the photo and read by screen readers)', desc)) : null,
          linkIn ? h('div', {}, h('label', {}, 'Video link (optional; opens when the picture is pressed)', linkIn)) : null,
          group ? h('div', {}, h('label', {}, 'Group', group)) : null,
          h('div', { style: 'align-self:end' }, save, cancel));
        cancel.addEventListener('click', () => void load());
        form.addEventListener('submit', (e) => {
          e.preventDefault();
          save.disabled = true;
          const body: Record<string, string> = { caption: title.value };
          if (desc) body['alt_text'] = desc.value;
          if (linkIn) body['link_url'] = linkIn.value.trim();
          if (group) body['category'] = group.value;
          api('PATCH', `media/${it.id}/`, body).then(
            () => { status.say('Saved.', 'ok'); toast('Saved.'); changed(); void load(); },
            (e2: unknown) => { save.disabled = false; status.say(errText(e2) === 'The request could not be completed.' ? 'Could not save the changes.' : errText(e2), 'err'); },
          );
        });
        row.replaceChildren(form);
        title.focus();
      });
      list.append(row);
    }
  }

  if (o.canUpload !== false) {
    const files = input({ type: 'file', multiple: true, accept: ACCEPT_ATTR });
    const cat = select({}, GROUPS.map((k): [string, string] => [k, CATEGORY_LABEL[k]]));
    const alt = input({ maxlength: 150, autocomplete: 'off' });
    const cap = input({ maxlength: 120, autocomplete: 'off' });
    const link = input({ type: 'url', maxlength: 500, autocomplete: 'off', placeholder: 'https://youtu.be/...' });
    const go = btn('Upload', 'btn btn-red btn-sm ax-tap', { type: 'submit' });
    const form = h('form', { class: 'er', novalidate: true },
      h('div', {}, h('label', {}, 'Photos or videos', files)),
      o.chooseGroup ? h('div', {}, h('label', {}, 'Group', cat)) : null,
      h('div', {}, h('label', {}, 'Description (photos only; shown under the photo and read by screen readers)', alt)),
      h('div', {}, h('label', {}, 'Title (optional; shown above the description)', cap)),
      h('div', {}, h('label', {}, 'Video link (optional; photos only. The picture becomes a play button that opens this address)', link)),
      h('div', { style: 'align-self:end' }, go));
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const chosen = Array.from(files.files ?? []);
      if (!chosen.length) return status.say('Choose at least one photo or video.', 'err');
      const pre = precheckFiles(chosen);
      if (!pre.accepted.length) return status.say(pre.message || 'Nothing to upload.', 'err');
      go.disabled = true;
      clear(progress);
      const bars = pre.accepted.map((f) => {
        const bar = h('progress', { max: 100, value: 0, 'aria-label': `Uploading ${f.name}` });
        const note = h('small', { text: 'Waiting...' });
        progress.append(h('div', { class: 'upl' }, h('span', { text: f.name }), bar, note));
        return { bar, note };
      });
      void uploadFiles(pre.accepted, { category: o.chooseGroup ? (cat.value as MediaCategory) : 'team', eventId: o.eventId, caption: cap.value, altText: alt.value, linkUrl: link.value.trim() }, {
        onFileProgress: (i, fr) => { const b = bars[i]; if (b) { b.bar.value = Math.round(fr * 100); b.note.textContent = `${Math.round(fr * 100)}%`; } },
        onFileDone: (i, r) => { const b = bars[i]; if (b) { b.bar.value = r.ok ? 100 : 0; b.note.textContent = r.ok ? 'Done' : r.error.message; } },
      }).then((results) => {
        const okCount = results.filter((r) => r.ok).length;
        const firstErr = results.find((r) => !r.ok);
        const msg = okCount ? uploadedMessage(okCount, pre.message) : firstErr && !firstErr.ok ? firstErr.error.message : 'The upload failed.';
        status.say(msg, okCount ? 'ok' : 'err');
        toast(msg);
        go.disabled = false;
        if (okCount) { files.value = ''; link.value = ''; changed(); }
        if (o.alive()) void load();
      });
    });
    host.append(form, progress,
      h('p', { class: 'note', text: `Allowed: JPG, PNG, WebP, GIF, AVIF photos up to 10 MB, and MP4 or WebM videos up to ${videoLimitMb()} MB. Files go straight to storage; the server checks size and type before they appear on the site. To save storage, upload a cover photo of the video and paste its YouTube or Drive address in "Video link" instead of uploading the video.` }));
  }
  host.append(status.el, list);
  void load();
  return host;
}

// ------------------------------------------------------------------ site media card (homepage panels and the team campus photo)
export interface SiteItem { asset_id: number; kind: MediaKind; url: string; focus_x: number; focus_y: number }
interface SiteListing { items: Record<string, SiteItem | null> }

export interface SlotOptions {
  key: 'panel_past' | 'panel_team' | 'panel_memories' | 'team_campus';
  title: string;
  help: string;
  /** Homepage panels take a photo or a clip of at most 5 seconds; the campus background is a photo. */
  video: boolean;
  item: SiteItem | null;
  canEdit: boolean;
}

export function slotCard(o: SlotOptions): HTMLElement {
  const campus = o.key === 'team_campus';
  let cur = o.item;
  let pending: { file: File; kind: MediaKind; url: string } | null = null;
  let editor: FocusEditor | null = null;
  let fx = cur?.focus_x ?? 50;
  let fy = cur?.focus_y ?? 50;
  const status = statusLine();
  const view = h('div', { class: 'ax-slotview' });
  const accept = o.video ? ACCEPT_ATTR : 'image/jpeg,image/png,image/webp,image/gif,image/avif';
  const file = input({ type: 'file', accept });
  const upload = btn('Upload and use', 'btn btn-red btn-sm ax-tap', { disabled: true });
  const save = btn('Save position', 'btn btn-ghost btn-sm ax-tap');
  const remove = btn('Remove', 'btn btn-ghost btn-sm ax-tap');
  const wrap = h('div', { class: 'rowline' }, upload, save, remove);

  const shown = (): { kind: MediaKind; url: string } | null => pending ?? cur;
  function refresh(): void {
    clear(view);
    editor = null;
    const m = shown();
    save.hidden = !(o.canEdit && cur && !pending && !campus);
    remove.hidden = !(o.canEdit && cur && !pending);
    upload.disabled = !pending;
    if (!m) {
      view.append(h('div', { class: 'ax-fallback' }, h('p', { class: 'note', text: campus
        ? 'No campus photo yet: member cards show only their own portrait or avatar.'
        : 'Nothing uploaded yet: the homepage shows its branded fallback until a photo or clip is added.' })));
      return;
    }
    if (campus) {
      view.append(h('div', { class: 'ax-sample', role: 'img', 'aria-label': 'Preview: the campus photo, faded, behind a sample member card' },
        h('img', { class: 'ax-faded', src: m.url, alt: '' }),
        h('div', { class: 'ax-sample-body' }, h('span', { class: 'ax-sample-av', 'aria-hidden': 'true' }), h('b', { text: 'Sample Member' }), h('small', { text: 'Role on the team' }))));
      return;
    }
    const frame = h('div', { class: 'ax-frame ax-wide' }, coverMedia(m.kind, m.url, fx, fy));
    editor = focusEditor({
      kind: m.kind, url: m.url, x: fx, y: fy, label: o.title,
      onChange: (f) => { fx = f.x; fy = f.y; const c = frame.firstElementChild as HTMLElement | null; if (c) c.style.objectPosition = objectPosition(f.x, f.y); },
    });
    view.append(
      h('div', { class: 'ax-two' },
        h('div', {}, h('p', { class: 'ax-cap', text: 'How it will look on the homepage' }), frame),
        h('div', {}, h('p', { class: 'ax-cap', text: 'Focal point' }), editor.el)));
  }

  file.addEventListener('change', () => {
    const f = file.files?.[0];
    if (pending) { URL.revokeObjectURL(pending.url); pending = null; }
    if (!f) return refresh();
    status.say('Checking the file...');
    void checkSiteFile(f, o.video).then((bad) => {
      if (bad) { file.value = ''; status.say(bad, 'err'); return refresh(); }
      pending = { file: f, kind: f.type.startsWith('video/') ? 'video' : 'image', url: URL.createObjectURL(f) };
      fx = 50; fy = 50;
      status.say('Looks good. Choose the focal point, then press "Upload and use".', 'ok');
      refresh();
    });
  });

  const put = (body: Record<string, unknown>): Promise<SiteListing> => api<SiteListing>('PUT', 'site/staff/', { key: o.key, ...body });
  const busy = (on: boolean): void => { upload.disabled = on || !pending; save.disabled = on; remove.disabled = on; file.disabled = on; };

  upload.addEventListener('click', () => {
    const p = pending;
    if (!p) return;
    busy(true);
    status.say('Uploading... 0%');
    void (async () => {
      let item: MediaItem;
      try {
        item = await uploadOne(p.file, { category: 'site', altText: o.title }, (n) => status.say(`Uploading... ${n}%`));
      } catch (e) { busy(false); return status.say(e instanceof Error ? e.message : 'The upload failed.', 'err'); }
      try {
        const res = await put({ asset_id: item.id, ...(campus ? {} : { focus_x: fx, focus_y: fy }) });
        URL.revokeObjectURL(p.url);
        pending = null;
        file.value = '';
        cur = res.items[o.key] ?? null;
        status.say('Saved. Reload the public page to see it.', 'ok');
        toast('Saved.');
        changed();
      } catch (e) {
        void api('DELETE', `media/${item.id}/`).catch(() => undefined); // do not leave the upload orphaned
        status.say(problem(e), 'err');
      }
      busy(false);
      refresh();
    })();
  });

  save.addEventListener('click', () => {
    if (!cur) return;
    busy(true);
    put({ asset_id: cur.asset_id, focus_x: fx, focus_y: fy }).then(
      (res) => { cur = res.items[o.key] ?? cur; status.say('Position saved.', 'ok'); toast('Saved.'); },
      (e: unknown) => status.say(problem(e), 'err'),
    ).finally(() => { busy(false); refresh(); });
  });

  remove.addEventListener('click', () => {
    if (!twoStep(remove)) return;
    remove.textContent = 'Remove';
    busy(true);
    put({ asset_id: null }).then(
      () => { cur = null; status.say('Removed. The site shows its fallback again.', 'ok'); toast('Removed.'); changed(); },
      (e: unknown) => status.say(problem(e), 'err'),
    ).finally(() => { busy(false); refresh(); });
  });

  refresh();
  return h('section', { class: 'panel ax-card' },
    h('h3', { text: o.title }),
    h('p', { class: 'note', text: o.help }),
    view,
    o.canEdit
      ? h('div', {},
        h('label', { class: 'ax-file' }, o.video ? 'Photo or clip (MP4 or WebM, 5 seconds or less, 8 MB or less)' : 'Photo (JPG, PNG, WebP, GIF or AVIF, up to 10 MB)', file),
        wrap)
      : h('p', { class: 'note', text: 'Your role can look at this but not change it.' }),
    status.el,
    o.video ? h('p', { class: 'note', text: 'Clips play muted and loop inline. Visitors who ask their device for reduced motion see a still picture instead.' }) : null);
}

export async function loadSite(): Promise<Record<string, SiteItem | null>> {
  return (await api<SiteListing>('GET', 'site/staff/')).items;
}
