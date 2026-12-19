/** Feedback is private: it goes to the organisers only and is never shown on the site. */
import { ApiError, post } from '../api/client';
import { $, $$, html, setErr, setHtml } from '../lib/dom';
import { getEv, onLayout, past } from '../lib/state';
import type { Ev } from '../lib/state';
import { clean, MAIL_RE, normSid, SID_RE } from '../lib/validate';

/** Fill an event <select> with the events that have started or ended and pass `ok` (their feedback / certificate switch). */
export function fillEventSelect(sel: HTMLSelectElement, ok: (e: Ev) => boolean): void {
  const evs = past().filter(ok);
  const k = evs.map((e) => e.id + ':' + e.name).join('|'); // the list changes when an admin flips a switch, so the key follows it
  if (sel.dataset['k'] === k) return;
  const keep = sel.value; sel.dataset['k'] = k;
  // A blank first option: without it the first event was silently preselected and a form could be sent for the wrong event.
  setHtml(sel, html`<option value="">${evs.length ? 'Choose an event' : 'No event is open for this right now'}</option>${evs.map((e) => html`<option value="${e.id}">${e.name}</option>`)}`);
  sel.value = evs.some((e) => String(e.id) === keep) ? keep : '';
}

export function initFeedback(): void {
  let rate = 0;
  const form = $<HTMLFormElement>('#fb-form'), starsEl = $('#fb-stars'), useEl = $('#fb-use');
  const sel = $<HTMLSelectElement>('#fb-ev'), sidEl = $<HTMLInputElement>('#fb-sid'), mailEl = $<HTMLInputElement>('#fb-mail'), textEl = $<HTMLTextAreaElement>('#fb-text');
  setHtml(starsEl, html`${[1, 2, 3, 4, 5].map((i) => html`<button type="button" role="radio" aria-checked="false" tabindex="-1" data-k="${i}" aria-label="${i} out of 5 stars"><svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z"/></svg></button>`)}`);
  const stars = $$('button', starsEl);
  // Radiogroup behaviour: one tab stop (the chosen star, else the first), arrow keys move and choose.
  const paint = (): void => stars.forEach((x, i) => { x.classList.toggle('on', i < rate); x.setAttribute('aria-checked', String(i + 1 === rate)); x.tabIndex = (rate ? i + 1 === rate : i === 0) ? 0 : -1; });
  paint();
  const pick = (n: number): void => { rate = n; paint(); stars[n - 1]?.focus(); };
  starsEl.addEventListener('click', (e) => {
    const b = (e.target as Element).closest<HTMLElement>('button'); if (!b) return;
    rate = Number(b.dataset['k']); paint();
  });
  starsEl.addEventListener('keydown', (e) => {
    const k = e.key, n = k === 'ArrowRight' || k === 'ArrowUp' ? Math.min(5, rate + 1) : k === 'ArrowLeft' || k === 'ArrowDown' ? Math.max(1, rate - 1) : k === 'Home' ? 1 : k === 'End' ? 5 : 0;
    if (n) { e.preventDefault(); pick(n); }
  });
  const cnt = $('#fb-cnt');
  const count = (): void => { cnt.textContent = textEl.value.length + ' / 600'; };
  textEl.addEventListener('input', count);
  onLayout(() => fillEventSelect(sel, (e) => e.fbOn));

  // Inline errors: one message under each field, aria-invalid on the control, focus on the first one.
  const ctl: Record<string, HTMLElement> = { event: sel, sid: sidEl, email: mailEl, rating: starsEl, usefulness: useEl, comment: textEl };
  const mark = (errs: Record<string, string>): void => {
    for (const [k, el] of Object.entries(ctl)) {
      const m = errs[k] ?? '', fe = $(`[data-fe="${k}"]`, form);
      fe.textContent = m; fe.hidden = !m; el.setAttribute('aria-invalid', String(!!m)); el.classList.toggle('bad', !!m);
    }
    const first = Object.keys(ctl).find((k) => errs[k]);
    if (first) (first === 'rating' ? stars.find((s) => s.tabIndex === 0) : first === 'usefulness' ? $('input', useEl) : ctl[first])?.focus();
  };
  const useVal = (): number => Number(form.querySelector<HTMLInputElement>('input[name="fb-use"]:checked')?.value ?? 0);

  let busy = false;
  form.addEventListener('submit', (ev) => {
    ev.preventDefault();
    if (busy) return;
    const err = $('#fb-err'), ok = $('#fb-ok'); ok.hidden = true; err.hidden = true;
    const e = getEv(sel.value), sid = normSid(sidEl.value), email = clean(mailEl.value, 254).toLowerCase(), text = clean(textEl.value, 600), use = useVal();
    const bad: Record<string, string> = {};
    if (!e || !e.fbOn) bad['event'] = 'Choose the event.';
    if (!SID_RE.test(sid.replace(/-/g, ''))) bad['sid'] = 'Enter your Student ID/ARN number, like CS-12345.';
    if (!MAIL_RE.test(email)) bad['email'] = 'Enter the email address you registered with.';
    if (!rate) bad['rating'] = 'Choose a star rating.';
    if (!use) bad['usefulness'] = 'Choose how useful the event was.';
    if (!text) bad['comment'] = 'Write one thing we should keep or improve.';
    mark(bad);
    if (!e || Object.keys(bad).length) return;
    busy = true;
    const btn = $<HTMLButtonElement>('button[type="submit"]', form); btn.disabled = true;
    void (async () => {
      try {
        const d = await post<{ certificate_available?: boolean }>('feedback/', { event_id: e.id, student_id: sid, email, rating: rate, usefulness: use, comment: text });
        form.reset(); rate = 0; paint(); count(); sel.value = String(e.id);
        setHtml(ok, d.certificate_available !== false && e.certOn
          ? html`<b>Feedback received. Thank you.</b> You can now request your certificate on the <a href="#certificates">Certificates page</a>.`
          : html`<b>Feedback received. Thank you.</b>`);
        ok.hidden = false; ok.focus();
      } catch (x) {
        if (x instanceof ApiError && x.code === 'validation' && x.fields) mark(x.fields);
        // The server's wording is neutral on purpose (a mismatch never says which detail was wrong), so it is shown as it is.
        else setErr(err, x instanceof ApiError ? x.message : 'Something went wrong. Please try again.');
      } finally { busy = false; btn.disabled = false; }
    })();
  });
}
