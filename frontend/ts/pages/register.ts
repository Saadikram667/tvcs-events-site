/**
 * Registration, the ticket (flips to the real QR returned by the API) and ticket recovery.
 * Rules are mirrored from events/services.py for quick feedback; the server is the authority.
 * Every submit carries an Idempotency-Key, created when the form is shown and renewed after any definite answer.
 */
import { ApiError, post } from '../api/client';
import { $, $$, html, safeUrl, setErr, setHtml, setT, toast } from '../lib/dom';
import { fday, fd } from '../lib/format';
import { onFragment } from '../lib/router';
import { getEv, onTick, refresh, st, status } from '../lib/state';
import { clean, MAIL_RE, NAME_RE, normSid, SID_RE } from '../lib/validate';

interface Registration {
  status: 'confirmed' | 'waitlisted'; join_order: number; waitlist_position?: number; full_name: string; student_id: string;
  event: { id: number; name: string; starts_at: string; venue: string };
  ticket_token: string; qr?: string; qr_png?: string; calendar?: { google_url?: string }; replayed?: boolean;
}

/** server field name -> input id */
const FIELD_ID: Record<string, string> = { event_id: 'rg-ev', full_name: 'rg-name', father_name: 'rg-father', email: 'rg-email', student_id: 'rg-sid', department: 'rg-dept', semester: 'rg-sem', accessibility_needs: 'rg-acc', consent: 'rg-consent' };
const FIELD_ORDER = ['event_id', 'full_name', 'father_name', 'email', 'student_id', 'department', 'semester', 'accessibility_needs', 'consent'];

let idemKey = '';
const newKey = (): void => { try { idemKey = crypto.randomUUID(); } catch { idemKey = 'k' + Date.now().toString(36) + Math.random().toString(36).slice(2, 10); } };
let busy = false;

export function seatInfo(): void {
  const e = getEv($<HTMLSelectElement>('#rg-ev').value), bar = $('#rg-bar'), t = $('#rg-seat');
  if (!e) {
    bar.style.width = '0';
    setT(t, status.loaded && $<HTMLSelectElement>('#rg-ev').options.length < 2 ? 'No event is taking online registration right now.' : 'Choose an event to see seats and the opening time.');
    return;
  }
  bar.style.width = Math.min(100, Math.round(e.taken / e.cap * 100)) + '%';
  setT(t, e.taken + ' of ' + e.cap + ' seats taken. ' + st(e).t + '.');
}
function resetRegView(): void { $('#rg-form-wrap').hidden = false; $('#rg-ok').hidden = true; $('#rg-err').hidden = true; newKey(); }

const QR_RE = /^data:image\/png;base64,[A-Za-z0-9+/=]+$/;
function loadImage(src: string): Promise<HTMLImageElement | null> {
  return new Promise((ok) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => ok(null); i.src = src; });
}

/** The downloadable ticket (1400x600, transparent rounded corners): logo and society name on top, the event as a headline, details in a
 *  grid, and a tear-off stub with the real QR, the ticket ID and the status. Long text shrinks or wraps instead of overflowing. */
async function drawTicket(r: Registration, qrSrc: string): Promise<HTMLCanvasElement> {
  try { await Promise.race([Promise.all([document.fonts.load('700 40px Geist'), document.fonts.load('500 20px Geist')]), new Promise((ok) => setTimeout(ok, 1200))]); } catch { /* Arial */ }
  const logoEl = document.querySelector<HTMLImageElement>('.brand img');
  const bgUrl = document.getElementById('rg-ok')?.dataset['ticketBg'] ?? '';
  const [qr, logo, bg] = await Promise.all([qrSrc ? loadImage(qrSrc) : Promise.resolve(null), logoEl ? loadImage(logoEl.src) : Promise.resolve(null), bgUrl ? loadImage(bgUrl) : Promise.resolve(null)]);
  const W = 1400, H = 600, TEAR = 1000, F = 'Geist, Arial, sans-serif', wait = r.status === 'waitlisted';
  const cv = document.createElement('canvas'); cv.width = W; cv.height = H;
  const x = cv.getContext('2d') as CanvasRenderingContext2D;
  const rr = (X: number, Y: number, w: number, h: number, rad: number): void => {
    x.beginPath(); x.moveTo(X + rad, Y); x.arcTo(X + w, Y, X + w, Y + h, rad); x.arcTo(X + w, Y + h, X, Y + h, rad); x.arcTo(X, Y + h, X, Y, rad); x.arcTo(X, Y, X + w, Y, rad); x.closePath();
  };
  const spaced = (px: number): void => { try { (x as unknown as { letterSpacing: string }).letterSpacing = px + 'px'; } catch { /* older browsers */ } };
  const fit = (t: string, w: number, start: number, weight: string): void => { let n = start; do { x.font = `${weight} ${n}px ${F}`; n -= 2; } while (x.measureText(t).width > w && n > 16); };
  const lines = (t: string, w: number, max: number): string[] => {
    const out: string[] = []; let cur = '';
    for (const word of t.split(/\s+/)) {
      const next = cur ? cur + ' ' + word : word;
      if (x.measureText(next).width > w && cur) { out.push(cur); cur = word; } else cur = next;
    }
    if (cur) out.push(cur);
    if (out.length > max) { const keep = out.slice(0, max); let last = keep[max - 1] as string; while (x.measureText(last + '…').width > w && last.length > 1) last = last.slice(0, -1); keep[max - 1] = last + '…'; return keep; }
    return out;
  };

  // body: dark card, soft gold glow, a faint circuit grid, gold frame
  rr(0, 0, W, H, 30); x.save(); x.clip();
  const g = x.createLinearGradient(0, 0, W, H); g.addColorStop(0, '#18181c'); g.addColorStop(1, '#09090b'); x.fillStyle = g; x.fillRect(0, 0, W, H);
  if (bg) { // the campus photo, covering the whole card, faded so the text stays crisp
    const k = Math.max(W / bg.width, H / bg.height), bw = bg.width * k, bh = bg.height * k;
    x.globalAlpha = .34; x.drawImage(bg, (W - bw) / 2, (H - bh) * .42, bw, bh); x.globalAlpha = 1;
    const veil = x.createLinearGradient(0, 0, TEAR, 0); veil.addColorStop(0, 'rgba(10,10,12,.78)'); veil.addColorStop(1, 'rgba(10,10,12,.5)'); x.fillStyle = veil; x.fillRect(0, 0, W, H);
  }
  const glow = x.createRadialGradient(260, -40, 0, 260, -40, 560); glow.addColorStop(0, 'rgba(216,174,72,.20)'); glow.addColorStop(1, 'rgba(216,174,72,0)'); x.fillStyle = glow; x.fillRect(0, 0, W, H);
  x.strokeStyle = 'rgba(216,174,72,.05)'; x.lineWidth = 1;
  for (let k = 40; k < W; k += 44) { x.beginPath(); x.moveTo(k, 0); x.lineTo(k, H); x.stroke(); }
  for (let k = 40; k < H; k += 44) { x.beginPath(); x.moveTo(0, k); x.lineTo(W, k); x.stroke(); }
  x.fillStyle = 'rgba(255,255,255,.035)'; x.fillRect(TEAR, 0, W - TEAR, H); // the stub is a touch lighter
  x.restore();
  rr(1.5, 1.5, W - 3, H - 3, 29); x.strokeStyle = '#D8AE48'; x.lineWidth = 3; x.stroke();
  rr(16, 16, W - 32, H - 32, 20); x.strokeStyle = 'rgba(216,174,72,.28)'; x.lineWidth = 1.5; x.stroke();

  // tear line with half-circle notches cut right through the card
  x.setLineDash([9, 11]); x.strokeStyle = 'rgba(216,174,72,.65)'; x.lineWidth = 2; x.beginPath(); x.moveTo(TEAR, 46); x.lineTo(TEAR, H - 46); x.stroke(); x.setLineDash([]);
  x.save(); x.globalCompositeOperation = 'destination-out';
  for (const Y of [0, H]) { x.beginPath(); x.arc(TEAR, Y, 24, 0, Math.PI * 2); x.fill(); }
  x.restore();
  for (const Y of [0, H]) { x.beginPath(); x.arc(TEAR, Y, 24, 0, Math.PI * 2); x.strokeStyle = '#D8AE48'; x.lineWidth = 3; x.stroke(); }

  // header: logo + society
  const L = 72;
  if (logo) { x.save(); x.beginPath(); x.arc(L + 34, 86, 34, 0, Math.PI * 2); x.clip(); x.drawImage(logo, L, 52, 68, 68); x.restore(); x.beginPath(); x.arc(L + 34, 86, 34, 0, Math.PI * 2); x.strokeStyle = 'rgba(216,174,72,.7)'; x.lineWidth = 2; x.stroke(); }
  const hx = logo ? L + 92 : L;
  x.textAlign = 'left'; x.fillStyle = '#ECE8DF'; spaced(2); x.font = `600 21px ${F}`; x.fillText('TECH VISIONARY', hx, 80); x.fillStyle = '#A39D90'; x.font = `500 17px ${F}`; x.fillText('COMPUTER SCIENCE SOCIETY', hx, 106); spaced(0);

  // headline
  x.fillStyle = '#D8AE48'; spaced(4); x.font = `700 18px ${F}`; x.fillText(wait ? 'WAITLIST' : 'ADMIT ONE', L, 182); spaced(0);
  x.fillStyle = '#ECE8DF'; x.font = `700 54px ${F}`;
  const title = lines(r.event.name, TEAR - L - 70, 2); title.forEach((t, n) => x.fillText(t, L, 246 + n * 62));
  const gy = 246 + (title.length - 1) * 62 + 30;
  x.fillStyle = '#D8AE48'; x.fillRect(L, gy, 84, 4);

  // details grid: date and venue, then name and student id
  const cols = [L, L + 430], vw = 400, top = Math.max(gy + 62, 372);
  const cells: [string, string][] = [['DATE', fday(Date.parse(r.event.starts_at))], ['VENUE', r.event.venue], ['NAME', r.full_name], ['STUDENT ID / ARN', r.student_id]];
  cells.forEach(([k, v], n) => {
    const X = cols[n % 2] as number, Y = top + Math.floor(n / 2) * 88;
    x.fillStyle = '#A39D90'; spaced(2); x.font = `600 14px ${F}`; x.fillText(k, X, Y); spaced(0);
    x.fillStyle = '#ECE8DF'; fit(v, vw, 30, '600'); x.fillText(v, X, Y + 36, vw);
  });

  // stub: QR on a white tile, ticket id, status pill
  const cx = (TEAR + W) / 2;
  x.textAlign = 'center'; x.fillStyle = '#D8AE48'; spaced(3); x.font = `700 16px ${F}`; x.fillText('SCAN AT THE DOOR', cx, 82); spaced(0);
  rr(cx - 140, 108, 280, 280, 20); x.fillStyle = '#fff'; x.fill();
  if (qr) { x.imageSmoothingEnabled = false; x.drawImage(qr, cx - 124, 124, 248, 248); }
  else { x.fillStyle = '#6b665b'; x.font = `500 22px ${F}`; x.fillText(wait ? 'No QR yet' : 'QR unavailable', cx, 255); }
  x.fillStyle = '#A39D90'; fit(r.ticket_token, 340, 17, '500'); x.fillText(r.ticket_token, cx, 428, 340);
  const label = wait ? 'ON THE WAITLIST' : 'CONFIRMED';
  spaced(2); x.font = `700 15px ${F}`; const pw = x.measureText(label).width + 44;
  rr(cx - pw / 2, 460, pw, 40, 20); x.strokeStyle = wait ? '#A39D90' : '#4CC38A'; x.lineWidth = 2; x.stroke();
  x.fillStyle = wait ? '#A39D90' : '#4CC38A'; x.fillText(label, cx + 1, 486); spaced(0);
  return cv;
}

function showTicket(r: Registration): void {
  $('#rg-form-wrap').hidden = true;
  const box = $('#rg-ok'), wait = r.status === 'waitlisted', ev = r.event, qr = QR_RE.test(r.qr ?? '') ? (r.qr as string) : QR_RE.test(r.qr_png ?? '') ? (r.qr_png as string) : '';
  const cal = safeUrl(r.calendar?.google_url);
  const calOk = cal.startsWith('https://calendar.google.com/') ? cal : '';
  box.hidden = false;
  setHtml(box, html`<div class="ok" role="status" tabindex="-1" id="rg-oktitle"><b>${wait ? 'You are on the waitlist' + (r.waitlist_position ? ' (position ' + r.waitlist_position + ').' : '.') : 'You are registered.'}</b> ${wait ? 'The organisers choose who gets a seat that opens up. If it is you, we email you your ticket.' : 'Show the QR code at the door. Download the ticket to keep it on your phone. We also email it to you; if it does not arrive, check your spam or junk folder.'}</div>
<div class="tk-wrap"><div class="tk-art" id="tk-art"></div><div class="tk"><div class="tk-main"><div class="tk-kind">${wait ? 'Waitlist' : 'Admit one'}<span>TVCS</span></div><h3 class="tk-ev">${ev.name}</h3>
<dl class="tk-dl"><div><dt>Date</dt><dd>${fday(Date.parse(ev.starts_at))}</dd></div><div><dt>Venue</dt><dd>${ev.venue}</dd></div><div><dt>Name</dt><dd>${r.full_name}</dd></div><div><dt>Student ID/ARN</dt><dd>${r.student_id}</dd></div></dl></div>
<div class="tk-qr">${qr ? html`<img id="rg-qr" src="${qr}" width="200" height="200" alt="QR code for your ticket">` : html`<p class="hint">${wait ? 'A QR code appears here if a seat opens up.' : 'The QR code could not be shown. Use the Ticket ID.'}</p>`}<span class="tk-id">${r.ticket_token}</span></div></div></div>
<div class="tk-act">${wait ? '' : html`<button class="btn btn-red btn-sm" type="button" id="tk-dl">Download ticket</button>`}${calOk ? html`<a class="btn btn-ghost btn-sm" target="_blank" rel="noopener noreferrer" href="${calOk}">Add to Google Calendar</a>` : ''}<button class="btn btn-ghost btn-sm" type="button" id="rg-again">Register someone else</button></div>`);
  $('#tk-dl', box)?.addEventListener('click', () => {
    void drawTicket(r, qr).then((cv) => cv.toBlob((b) => {
      if (!b) return;
      const a = document.createElement('a'), url = URL.createObjectURL(b);
      a.href = url; a.download = `tvcs-ticket-${ev.id}-${r.student_id}.png`; document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
    }, 'image/png'));
  });
  // the same picture the download makes, shown on wide screens in place of the plain card (CSS decides which one is visible)
  void drawTicket(r, qr).then((cv) => {
    const img = document.createElement('img');
    img.src = cv.toDataURL('image/png');
    img.alt = `${wait ? 'Waitlist' : 'Admit one'}: ${ev.name}. ${fday(Date.parse(ev.starts_at))}, ${ev.venue}. ${r.full_name}, ${r.student_id}. Ticket ID ${r.ticket_token}.`;
    $('#tk-art', box).append(img);
  }).catch(() => { /* the plain card stays */ });
  $('#rg-oktitle').focus();
  $('#rg-again').addEventListener('click', () => { $<HTMLFormElement>('#rg-form').reset(); seatInfo(); resetRegView(); $('#rg-name').focus(); });
}

async function submit(ev: Event): Promise<void> {
  ev.preventDefault();
  if (busy) return;
  const err = $('#rg-err');
  const val = (id: string): string => $<HTMLInputElement>('#' + id).value;
  const e = getEv(val('rg-ev'));
  const name = clean(val('rg-name'), 80), father = clean(val('rg-father'), 80), email = val('rg-email').normalize('NFKC').trim().toLowerCase().slice(0, 254);
  const sid = normSid(val('rg-sid')), dept = val('rg-dept'), semRaw = val('rg-sem').trim(), sem = parseInt(semRaw, 10), acc = clean(val('rg-acc'), 200);
  const depts = $$<HTMLOptionElement>('#rg-dept option').map((o) => o.value).filter(Boolean);
  $$('#rg-form [aria-invalid]').forEach((x) => x.removeAttribute('aria-invalid'));
  const bad = (id: string, msg: string): void => { const f = $(('#' + id)); f.setAttribute('aria-invalid', 'true'); setErr(err, msg); f.focus({ preventScroll: true }); err.scrollIntoView({ block: 'center', behavior: 'auto' }); }; // on a phone the banner sat above the fold, behind the header
  if (!e) return bad('rg-ev', 'Choose an event.');
  if (!e.regOn) return bad('rg-ev', 'Online registration is switched off for this event. Please choose another event.');
  if (st(e).k === 'sold') return bad('rg-ev', 'This event is full. Registration is closed.');
  if (!name) return bad('rg-name', 'Enter your full name.');
  if (!NAME_RE.test(name)) return bad('rg-name', 'Use letters only in your name. Spaces, dots, apostrophes and dashes are fine.');
  if (!father) return bad('rg-father', 'Enter your father\'s name.');
  if (!NAME_RE.test(father)) return bad('rg-father', 'Use letters only in your father\'s name. Spaces, dots, apostrophes and dashes are fine.');
  if (!email) return bad('rg-email', 'Enter your email address.');
  if (!MAIL_RE.test(email)) return bad('rg-email', 'Enter a valid email address, for example you@college.edu.');
  if (!sid) return bad('rg-sid', 'Enter your Student ID/ARN number.');
  if (!SID_RE.test(sid.replace(/-/g, ''))) return bad('rg-sid', 'Student ID/ARN number should be 3 to 20 letters, numbers or dashes, like CS-12345.');
  if (!dept || !depts.includes(dept)) return bad('rg-dept', 'Choose your department from the list.');
  if (!semRaw) return bad('rg-sem', 'Enter your semester.');
  if (!/^\d{1,2}$/.test(semRaw) || sem < 1 || sem > 12) return bad('rg-sem', 'Enter your semester as a number from 1 to 12.');
  if (!$<HTMLInputElement>('#rg-consent').checked) return bad('rg-consent', 'Please tick the box to confirm you agree to how we use your details.');
  if (!idemKey) newKey();
  const btn = $<HTMLButtonElement>('#rg-submit');
  busy = true; btn.disabled = true;
  try {
    const d = await post<{ registration: Registration }>('registrations/', {
      event_id: e.id, full_name: name, father_name: father, email, student_id: sid, department: dept, semester: sem,
      accessibility_needs: acc, photo_consent: false, consent: true,
    }, { idempotencyKey: idemKey });
    err.hidden = true; newKey();
    try { showTicket(d.registration); } catch { /* the seat is booked: a drawing problem must not read as a failed registration */ }
    toast(d.registration.status === 'waitlisted' ? 'Added to the waitlist.' : 'Registration confirmed.');
    void refresh();
  } catch (x) {
    if (!(x instanceof ApiError)) { setErr(err, 'Something went wrong. Please try again.'); return; } // finally still re-enables the button
    if (x.status > 0 && x.status < 500) newKey(); // a definite answer: the next attempt is a new request
    const f = x.code === 'validation' && x.fields ? FIELD_ORDER.find((k) => x.fields?.[k]) : undefined;
    const opens = typeof x.extra['opens_at'] === 'string' ? Date.parse(x.extra['opens_at']) : NaN;
    if (f && FIELD_ID[f]) bad(FIELD_ID[f] as string, x.fields?.[f] ?? x.message);
    else setErr(err, x.code === 'registration_not_open' && Number.isFinite(opens) ? x.message + ' It opens on ' + fd(opens) + '.' : x.message);
    if (x.code === 'duplicate_registration') $('#rg-sid').setAttribute('aria-invalid', 'true');
    if (x.code === 'registration_off') $('#rg-ev').setAttribute('aria-invalid', 'true'); // the refresh below drops the event from the picker
    void refresh();
  } finally { busy = false; btn.disabled = false; }
}

const GENERIC_ERR = (m: string) => html`<div class="err" style="margin-top:0"><span>${m}</span></div>`;

async function recover(ev: Event): Promise<void> {
  ev.preventDefault();
  const sid = normSid($<HTMLInputElement>('#tk-sid').value), em = $<HTMLInputElement>('#tk-email').value.trim().toLowerCase(), out = $('#tk-res');
  if (!sid || !em) { setHtml(out, GENERIC_ERR('Enter both the Student ID/ARN number and the email you registered with.')); return; }
  const btn = $<HTMLButtonElement>('#tk-form button[type="submit"]'); btn.disabled = true;
  try {
    const d = await post<{ message?: string }>('tickets/recover/', { student_id: sid, email: em });
    setHtml(out, html`<div class="ok" style="margin-top:0"><span>${d.message || 'If a ticket matches those details, we have emailed a link to it. It can take a minute and may land in your spam or junk folder, so check there too. The link works for one hour.'}</span></div>`);
  } catch (x) {
    setHtml(out, GENERIC_ERR(x instanceof ApiError ? x.message : 'Something went wrong. Please try again.'));
  } finally { btn.disabled = false; }
}

async function redeem(token: string): Promise<void> {
  const out = $('#tk-res');
  try {
    const d = await post<{ registration: Registration }>('tickets/recover/redeem/', { token });
    showTicket(d.registration);
    toast('Here is your ticket.');
  } catch (x) {
    resetRegView();
    setHtml(out, GENERIC_ERR(x instanceof ApiError && x.code === 'recovery_link_invalid'
      ? 'This link has expired or is not valid. Enter your Student ID/ARN number and email below and we will send a new link.'
      : x instanceof ApiError ? x.message : 'Something went wrong. Please try again.'));
  }
}

export function initRegister(): void {
  newKey();
  $('#rg-ev').addEventListener('change', seatInfo);
  $('#rg-form').addEventListener('submit', (e) => { void submit(e); });
  $('#tk-form').addEventListener('submit', (e) => { void recover(e); });
  onFragment('recover', (t) => { void redeem(t); });
  onTick(seatInfo);
  // Register buttons (carousel, event page): preselect the event and open the form
  document.addEventListener('click', (e) => {
    const r = (e.target as Element).closest<HTMLButtonElement>('[data-reg]');
    if (!r || r.disabled || getEv(r.dataset['reg'])?.regOn === false) return; // no online registration for that event
    $<HTMLSelectElement>('#rg-ev').value = r.dataset['reg'] ?? ''; seatInfo(); resetRegView();
    location.hash = 'register';
    setTimeout(() => { $('#rg-name').focus({ preventScroll: true }); }, 400);
  });
}
