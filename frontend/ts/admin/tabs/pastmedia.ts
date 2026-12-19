/** Admin > Past Events & Media: pick an event, then manage its cover picture (with focal point), recap and photos and videos.
 *  Data: GET/PATCH /api/v1/staff/events/ (cover_id, cover_focus_x/y, about, video_url) and /api/v1/media/. */
import { api } from '../../api/client';
import { classifyFile } from '../../media/upload';
import { btn, clear, h, input, select, toast, twoStep } from '../dom';
import { objectPosition, validateHttpsUrl } from '../pure';
import type { Ctx, StaffEvent, TabModule } from '../types';
import { noAccess } from '../types';
import { changed, focusEditor, mayTry, mediaManager, problem, statusLine, uploadOne, type FocusEditor } from '../ui2';

/** The staff events API sends more than StaffEvent declares. */
type Ev = StaffEvent & { cover?: { url: string; focus_x: number; focus_y: number } | null; video_url?: string };

const FRAMES: [string, string, string][] = [['Event card', '4:3', 'ax-r43'], ['Latest recap', '16:9', 'ax-wide'], ['Detail banner', '21:9', 'ax-r219']];

function when(ev: Ev, tz: string): string {
  try { return new Date(ev.starts_at).toLocaleDateString('en-GB', { timeZone: tz, day: 'numeric', month: 'short', year: 'numeric' }); }
  catch { return new Date(ev.starts_at).toLocaleDateString('en-GB'); }
}

function coverSection(ev: Ev, canEdit: boolean): HTMLElement {
  let pending: { file: File; url: string } | null = null;
  let fx = ev.cover?.focus_x ?? 50;
  let fy = ev.cover?.focus_y ?? 50;
  let editor: FocusEditor | null = null;
  const status = statusLine();
  const pickerHost = h('div');
  const framesHost = h('div', { class: 'ax-frames' });
  const file = input({ type: 'file', accept: 'image/jpeg,image/png,image/webp,image/gif,image/avif' });
  const upload = btn(ev.cover ? 'Upload and replace cover' : 'Upload and use as cover', 'btn btn-red btn-sm ax-tap', { disabled: true });
  const save = btn('Save cover position', 'btn btn-red btn-sm ax-tap');
  const remove = btn('Remove cover', 'btn btn-ghost btn-sm ax-tap');
  const src = (): string | null => pending?.url ?? ev.cover?.url ?? null;

  function render(): void {
    clear(pickerHost);
    clear(framesHost);
    editor = null;
    save.hidden = !(ev.cover && !pending);
    remove.hidden = !(ev.cover && !pending);
    upload.disabled = !pending;
    const url = src();
    if (!url) {
      pickerHost.append(h('p', { class: 'note', text: 'No cover picture yet. The event card and banner use the event colour theme until you add one.' }));
      return;
    }
    const imgs: HTMLElement[] = [];
    for (const [name, ratio, cls] of FRAMES) {
      const img = h('img', { class: 'ax-cover', src: url, alt: '' });
      img.style.objectPosition = objectPosition(fx, fy);
      imgs.push(img);
      framesHost.append(h('figure', {}, h('div', { class: `ax-frame ${cls}` }, img), h('figcaption', { text: `${name} (${ratio})` })));
    }
    editor = focusEditor({
      kind: 'image', url, x: fx, y: fy, label: 'Cover picture',
      onChange: (f) => { fx = f.x; fy = f.y; for (const i of imgs) i.style.objectPosition = objectPosition(f.x, f.y); },
    });
    pickerHost.append(editor.el);
  }

  file.addEventListener('change', () => {
    if (pending) { URL.revokeObjectURL(pending.url); pending = null; }
    const f = file.files?.[0];
    if (f) {
      const c = classifyFile(f, 'cover');
      if (!c.ok) {
        file.value = '';
        status.say(c.reason === 'size' ? 'That photo is larger than 10 MB.' : 'Use a JPG, PNG, WebP, GIF or AVIF photo. A cover cannot be a video.', 'err');
        return render();
      }
      pending = { file: f, url: URL.createObjectURL(f) };
      fx = 50; fy = 50;
      status.say('Looks good. Drag the focal point over the faces, then press the upload button.', 'ok');
    }
    render();
  });

  const patch = (body: Record<string, unknown>): Promise<void> =>
    api<{ event: Ev }>('PATCH', `staff/events/${ev.id}/`, body).then((r) => { Object.assign(ev, r.event); });
  const busy = (on: boolean): void => { upload.disabled = on || !pending; save.disabled = on; remove.disabled = on; file.disabled = on; };

  upload.addEventListener('click', () => {
    const p = pending;
    if (!p) return;
    busy(true);
    status.say('Uploading... 0%');
    void (async () => {
      let id: number;
      try { id = (await uploadOne(p.file, { category: 'cover', eventId: ev.id, altText: `Cover picture for ${ev.name}` }, (n) => status.say(`Uploading... ${n}%`))).id; }
      catch (e) { busy(false); return status.say(e instanceof Error ? e.message : 'The upload failed.', 'err'); }
      try {
        await patch({ cover_id: id, cover_focus_x: fx, cover_focus_y: fy });
        URL.revokeObjectURL(p.url);
        pending = null;
        file.value = '';
        upload.textContent = 'Upload and replace cover';
        status.say('Cover saved. Reload the public page to see it.', 'ok');
        toast('Cover saved.');
        changed();
      } catch (e) {
        void api('DELETE', `media/${id}/`).catch(() => undefined); // do not leave the new picture orphaned
        status.say(problem(e), 'err');
      }
      busy(false);
      render();
    })();
  });

  save.addEventListener('click', () => {
    busy(true);
    patch({ cover_focus_x: fx, cover_focus_y: fy }).then(
      () => { status.say('Cover position saved.', 'ok'); toast('Saved.'); },
      (e: unknown) => status.say(problem(e), 'err'),
    ).finally(() => { busy(false); render(); });
  });

  remove.addEventListener('click', () => {
    if (!twoStep(remove)) return;
    remove.textContent = 'Remove cover';
    busy(true);
    patch({ cover_id: null }).then(
      () => { fx = 50; fy = 50; upload.textContent = 'Upload and use as cover'; status.say('Cover removed.', 'ok'); toast('Cover removed.'); changed(); },
      (e: unknown) => status.say(problem(e), 'err'),
    ).finally(() => { busy(false); render(); });
  });

  render();
  return h('section', { class: 'panel ax-card' },
    h('h3', { text: 'Cover picture' }),
    h('p', { class: 'note', text: 'One picture for the event card, the Latest recap and the detail banner. It is separate from the photo gallery below. Pictures are cropped, never stretched, so choose the part that must stay in view.' }),
    pickerHost,
    h('p', { class: 'ax-cap', text: 'Preview in the three places it appears' }), framesHost,
    canEdit
      ? h('div', {},
        h('label', { class: 'ax-file' }, 'Choose a cover photo (JPG, PNG, WebP, GIF or AVIF, up to 10 MB; wide photos work best)', file),
        h('div', { class: 'rowline' }, upload, save, remove))
      : h('p', { class: 'note', text: 'Your role can look at the cover but not change it.' }),
    status.el);
}

function recapSection(ev: Ev, canEdit: boolean): HTMLElement {
  const status = statusLine();
  const link = input({ type: 'url', maxlength: 500, autocomplete: 'off', placeholder: 'https://...', value: ev.video_url ?? '' });
  const about = h('textarea', { maxlength: 600, rows: 4 });
  about.value = ev.about ?? '';
  const linkErr = h('div', { class: 'ax-field-err', role: 'alert' });
  const count = h('small', { class: 'note', 'aria-hidden': 'true' });
  const sync = (): void => { count.textContent = `${about.value.length} / 600`; };
  about.addEventListener('input', sync);
  sync();
  const save = btn('Save recap', 'btn btn-red btn-sm ax-tap');
  link.addEventListener('input', () => { linkErr.textContent = ''; });
  save.addEventListener('click', () => {
    const bad = validateHttpsUrl(link.value);
    linkErr.textContent = bad;
    if (bad) { link.focus(); return status.say(bad, 'err'); }
    save.disabled = true;
    api<{ event: Ev }>('PATCH', `staff/events/${ev.id}/`, { about: about.value.trim(), video_url: link.value.trim() }).then(
      (r) => { Object.assign(ev, r.event); status.say('Recap saved.', 'ok'); toast('Recap saved.'); },
      (e: unknown) => status.say(problem(e), 'err'),
    ).finally(() => { save.disabled = false; });
  });
  link.disabled = about.disabled = !canEdit;
  return h('section', { class: 'panel ax-card' },
    h('h3', { text: 'Recap' }),
    h('p', { class: 'note', text: 'A short write-up and an optional link to a recap video. Both show on the Latest recap and the event page.' }),
    h('div', { class: 'er' },
      h('div', {}, h('label', {}, 'About this event (up to 600 characters)', about), count),
      h('div', {}, h('label', {}, 'Recap video link (https, optional)', link), linkErr)),
    canEdit ? h('div', { class: 'rowline' }, save) : h('p', { class: 'note', text: 'Your role can look at the recap but not change it.' }),
    status.el);
}

export const pastMedia: TabModule = async (body, ctx: Ctx, alive) => {
  if (!ctx.can('view_event')) return void body.append(noAccess('see events'));
  await ctx.refreshEvents().catch(() => undefined);
  if (!alive()) return;
  const events = ctx.events as Ev[];
  if (!events.length) return void body.append(h('p', { class: 'note', text: 'No events yet. Add one in the Events tab, then come back to add its cover and photos.' }));

  const now = Date.now();
  const first = events.find((e) => Date.parse(e.starts_at) <= now) ?? events[0]!;
  const start = events.find((e) => e.id === ctx.eventId) ?? first;
  const picker = select({}, events.map((e): [string, string] => [String(e.id), `${e.name} · ${when(e, ctx.tz)}${Date.parse(e.starts_at) > now ? ' (upcoming)' : ''}`]), String(start.id));
  const host = h('div');
  const canEdit = ctx.can('change_event');
  const canMedia = mayTry(ctx, 'manage_media');

  function draw(): void {
    const ev = events.find((e) => String(e.id) === picker.value) ?? start;
    ctx.eventId = ev.id;
    clear(host);
    host.append(
      coverSection(ev, canEdit && canMedia),
      recapSection(ev, canEdit),
      h('section', { class: 'panel ax-card' },
        h('h3', { text: 'Photos and videos' }),
        h('p', { class: 'note', text: 'The gallery for this event. Add as many photos and clips as you like; they show on the event page.' }),
        mediaManager({ eventId: ev.id, chooseGroup: false, alive, empty: 'No photos or videos for this event yet.', canUpload: canMedia })));
  }
  picker.addEventListener('change', draw);
  body.append(
    h('p', { class: 'note', text: 'Select an event to manage its cover, recap, photos and videos. Cover and recap changes appear on the public page when it is reloaded.' }),
    h('div', { class: 'er' }, h('div', {}, h('label', {}, 'Event', picker))),
    host);
  draw();
};
