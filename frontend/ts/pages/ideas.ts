/**
 * "What should TVCS host next?": the private idea box (POST /ideas/, never public).
 * Rules mirror submit_idea in events/services.py for quick feedback; the server is the authority.
 */
import { ApiError, post } from '../api/client';
import { $, setErr, setT } from '../lib/dom';
import { clean, MAIL_RE } from '../lib/validate';

/** server field -> input id (the error line is `<id>-e`) */
const ID: Record<string, string> = { title: 'idea-title', description: 'idea-desc', event_type: 'idea-type', name: 'idea-name', email: 'idea-email' };
const ORDER = Object.keys(ID);
const input = (k: string): HTMLInputElement => $<HTMLInputElement>('#' + ID[k]);

function setField(k: string, msg: string): void {
  setT($('#' + ID[k] + '-e'), msg);
  if (msg) input(k).setAttribute('aria-invalid', 'true'); else input(k).removeAttribute('aria-invalid');
}

let busy = false;

async function submit(ev: Event): Promise<void> {
  ev.preventDefault();
  if (busy) return;
  const form = $<HTMLFormElement>('#idea-form'), box = $('#idea-err'), ok = $('#idea-ok'), btn = $<HTMLButtonElement>('#idea-submit');
  const v: Record<string, string> = {
    title: clean(input('title').value, 120), description: input('description').value.trim().slice(0, 1000),
    event_type: clean(input('event_type').value, 60), name: clean(input('name').value, 80),
    email: input('email').value.normalize('NFKC').trim().toLowerCase().slice(0, 254),
  };
  const bad: Record<string, string> = {};
  if (!v['title']) bad['title'] = 'Enter an event title.';
  if (!v['description']) bad['description'] = 'Enter a short description.';
  if (v['email'] && !MAIL_RE.test(v['email'])) bad['email'] = 'Enter a valid email address, or leave it empty.';
  ORDER.forEach((k) => setField(k, bad[k] ?? ''));
  box.hidden = true; ok.hidden = true;
  const first = ORDER.find((k) => bad[k]);
  if (first) { input(first).focus(); return; }
  busy = true; btn.disabled = true; btn.setAttribute('aria-busy', 'true'); setT(btn, 'Sending');
  try {
    const d = await post<{ message?: string }>('ideas/', { ...v, website: $<HTMLInputElement>('#idea-hp').value });
    form.reset(); setT($('#idea-cnt'), '0 / 1000');
    setT(ok, d.message || 'Thank you. Your idea was sent to the organisers.'); ok.hidden = false; ok.focus();
  } catch (x) {
    if (x instanceof ApiError && x.code === 'validation' && x.fields) {
      const f = x.fields;
      ORDER.forEach((k) => setField(k, f[k] ?? ''));
      const k = ORDER.find((n) => f[n]);
      if (k) { input(k).focus(); return; }
    }
    setErr(box, x instanceof ApiError
      ? x.status === 429 ? 'You have sent several ideas in the last hour. Please try again a little later.' : x.message
      : 'Something went wrong. Please try again.');
  } finally { busy = false; btn.disabled = false; btn.removeAttribute('aria-busy'); setT(btn, 'Submit My Idea'); }
}

export function initIdeas(): void {
  $('#idea-form').addEventListener('submit', (e) => { void submit(e); });
  input('description').addEventListener('input', () => setT($('#idea-cnt'), input('description').value.length + ' / 1000'));
}
