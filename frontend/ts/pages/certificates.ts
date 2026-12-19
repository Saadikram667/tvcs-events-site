/**
 * Certificates: Event + Student ID + registered email (the server checks eligibility), then the card is shown on screen and can be
 * downloaded as a PNG or JPG. Plus the public verify form. Nothing is emailed.
 * The card is drawn on a canvas with the approved look from the server's data and the real verify QR, then shown as an <img>.
 */
import { ApiError, get, post } from '../api/client';
import { $, html, motion, setErr, setHtml } from '../lib/dom';
import { fday } from '../lib/format';
import { fisoDay } from '../lib/format';
import { onFragment } from '../lib/router';
import { getEv, onLayout } from '../lib/state';
import { clean, MAIL_RE, normId, normSid, SID_RE } from '../lib/validate';
import { fillEventSelect } from './feedback';

const SOC = 'Tech Visionary Computer Science Society';
const QR_RE = /^data:image\/png;base64,[A-Za-z0-9+/=]+$/;

interface Cert {
  public_id: string; status: string; holder_name: string; issued_at: string;
  event: { id: number; name: string; starts_at: string; venue: string };
  verify_url?: string; pdf_url?: string; qr?: string; event_date?: string; society_name?: string;
}

function fontsReady(): Promise<void> {
  return new Promise((ok) => {
    let done = false; const go = (): void => { if (!done) { done = true; ok(); } };
    if (document.fonts && document.fonts.load) {
      void Promise.all([document.fonts.load("italic 500 96px 'Playfair Display'"), document.fonts.load('600 50px Geist'), document.fonts.load('400 30px Geist')]).then(go, go);
      setTimeout(go, 1500);
    } else go();
  });
}
function loadImg(src: string): Promise<HTMLImageElement | null> {
  return new Promise((ok) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => ok(null); i.src = src; });
}
function fitText(x: CanvasRenderingContext2D, text: string, tpl: string, maxW: number, start: number): void {
  let size = start;
  do { x.font = tpl.replace('%s', String(size)); size -= 4; } while (x.measureText(text).width > maxW && size > 28);
}

/** Same artwork as the approved prototype. Long text is shrunk to fit, and `maxWidth` is the last guard against clipping. */
function drawCert(c: Cert, qr: HTMLImageElement | null): HTMLCanvasElement {
  const cv = document.createElement('canvas'); cv.width = 1400; cv.height = 990;
  const x = cv.getContext('2d') as CanvasRenderingContext2D, g = x.createLinearGradient(0, 0, 1400, 990);
  g.addColorStop(0, '#121214'); g.addColorStop(1, '#0A0A0B'); x.fillStyle = g; x.fillRect(0, 0, 1400, 990);
  x.strokeStyle = '#ECE8DF'; x.globalAlpha = .35; x.lineWidth = 3; x.strokeRect(40, 40, 1320, 910); x.globalAlpha = 1;
  x.strokeStyle = '#D8AE48'; x.lineWidth = 2; x.strokeRect(62, 62, 1276, 866);
  x.fillStyle = '#B9B2A3'; x.fillRect(560, 112, 280, 6);
  const soc = (c.society_name || SOC).toUpperCase();
  x.textAlign = 'center'; x.fillStyle = '#ECE8DF'; fitText(x, soc, '600 %spx Geist, Arial, sans-serif', 1150, 34); x.fillText(soc, 700, 190, 1150);
  x.fillStyle = '#A39D90'; x.font = '600 26px Geist, Arial, sans-serif'; x.fillText('CERTIFICATE OF PARTICIPATION', 700, 270);
  x.font = '400 30px Geist, Arial, sans-serif'; x.fillText('This certifies that', 700, 365);
  x.fillStyle = '#ECE8DF'; fitText(x, c.holder_name, "italic 500 %spx 'Playfair Display', Georgia, serif", 1100, 96); x.fillText(c.holder_name, 700, 480, 1100);
  x.fillStyle = '#A39D90'; x.font = '400 30px Geist, Arial, sans-serif'; x.fillText('took part in', 700, 560);
  x.fillStyle = '#ECE8DF'; fitText(x, c.event.name, '600 %spx Geist, Arial, sans-serif', 1100, 50); x.fillText(c.event.name, 700, 640, 1100);
  const day = c.event_date ? fisoDay(c.event_date) : fday(Date.parse(c.event.starts_at));
  x.fillStyle = '#A39D90'; x.font = '400 26px Geist, Arial, sans-serif'; x.fillText(day + ' · ' + c.event.venue, 700, 700, 1100);
  x.textAlign = 'left'; x.fillStyle = '#A39D90'; x.font = '400 22px Geist, Arial, sans-serif';
  x.textAlign = 'right'; x.fillText('Certificate ID', 1110, 835); x.fillStyle = '#ECE8DF'; x.font = '600 22px Geist, Arial, sans-serif'; x.fillText(c.public_id, 1110, 870, 900);
  if (qr) { x.fillStyle = '#fff'; x.fillRect(1146, 731, 158, 158); x.imageSmoothingEnabled = false; x.drawImage(qr, 1150, 735, 150, 150); }
  return cv;
}

let current: { canvas: HTMLCanvasElement; id: string } | null = null;

/** Saves the drawn card as a real image file. The canvas is fully painted, so a JPG has no transparent corners. */
function download(type: 'image/png' | 'image/jpeg'): void {
  if (!current) return;
  const { canvas, id } = current, ext = type === 'image/png' ? 'png' : 'jpg';
  canvas.toBlob((b) => {
    if (!b) return;
    const a = document.createElement('a'), url = URL.createObjectURL(b);
    a.href = url; a.download = `certificate-${id}.${ext}`; document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
  }, type, 0.93);
}

/** Draw the certificate the server returned and show it with its QR and download buttons. */
async function showCert(c: Cert): Promise<void> {
  await fontsReady();
  const qr = QR_RE.test(c.qr ?? '') ? (c.qr as string) : '';
  const qrImg = qr ? await loadImg(qr) : null;
  const back = $('.back', $('#cflip'));
  const qrEl = $<HTMLImageElement>('#ce-qr');
  if (qr) { qrEl.src = qr; qrEl.hidden = false; } else qrEl.hidden = true;
  $('#ce-bid').textContent = c.public_id;
  $('#cflip').classList.remove('f');
  const fl = $('#ce-flip'); fl.textContent = 'Flip certificate'; fl.setAttribute('aria-pressed', 'false'); back.setAttribute('aria-hidden', 'true');
  const canvas = drawCert(c, qrImg); current = { canvas, id: c.public_id };
  const img = $<HTMLImageElement>('#ce-img'); img.src = canvas.toDataURL('image/png');
  img.alt = 'Certificate of participation for ' + c.holder_name + ', ' + c.event.name;
  $('#ce-id').textContent = 'Certificate ID: ' + c.public_id + '. Anyone can check it in "Verify a certificate".';
  $('#ce-out').hidden = false;
  $('#ce-out').scrollIntoView({ behavior: motion.paused ? 'auto' : 'smooth', block: 'nearest' });
}

const ERR: Record<string, string> = {
  waitlisted: 'You are on the waitlist for this event, so no certificate can be issued.',
  ticket_cancelled: 'Your registration for this event was cancelled, so no certificate can be issued.',
  not_checked_in: 'Your attendance at this event is not recorded, so no certificate can be issued. Contact the organisers if this is a mistake.',
  feedback_required: 'Send your feedback for this event first, then come back here.',
  certificates_off: 'Certificates are not available for this event.',
  certificate_revoked: 'This certificate was cancelled by the organisers. Please contact them for details.',
};

/** Event + Student ID + registered email. The server checks all three and your attendance, then returns your certificate. */
async function claim(ev: Event): Promise<void> {
  ev.preventDefault();
  const err = $('#ce-err'), e = getEv($<HTMLSelectElement>('#ce-ev').value), sid = normSid($<HTMLInputElement>('#ce-sid').value);
  const email = clean($<HTMLInputElement>('#ce-mail').value, 254).toLowerCase();
  $('#ce-out').hidden = true; err.hidden = true;
  if (!e || !e.certOn) return setErr(err, 'Choose the event.');
  if (!SID_RE.test(sid.replace(/-/g, ''))) return setErr(err, 'Enter your Student ID/ARN number, like CS-12345.');
  if (!MAIL_RE.test(email)) return setErr(err, 'Enter the email address you registered with.');
  const btn = $<HTMLButtonElement>('#ce-form button[type="submit"]'); btn.disabled = true;
  try {
    const { certificate: c } = await post<{ certificate: Cert }>('certificates/claim/', { event_id: e.id, student_id: sid, email });
    await showCert(c);
  } catch (x) {
    setErr(err, x instanceof ApiError ? ERR[x.code] ?? x.message : 'Something went wrong. Please try again.');
  } finally { btn.disabled = false; }
}

interface Verify { valid: boolean; status: string; holder: string | null; event: string | null; issued_on: string | null }
async function verify(ev?: Event): Promise<void> {
  ev?.preventDefault();
  const id = normId($<HTMLInputElement>('#vf-id').value, 40), out = $('#vf-res');
  if (!id) { setHtml(out, html`<div class="err"><span>Enter the certificate ID first.</span></div>`); $('#vf-id').focus(); return; }
  try {
    const r = await get<Verify>('verify/' + encodeURIComponent(id) + '/');
    if (r.valid) setHtml(out, html`<div class="ok"><b>Valid certificate.</b> Issued to ${r.holder} for ${r.event} on ${r.issued_on ? fisoDay(r.issued_on) : ''}. Names are shortened to protect students.</div>`);
    else if (r.status === 'revoked') setHtml(out, html`<div class="err"><span>This certificate is not valid. It was cancelled by the organisers.</span></div>`);
    else setHtml(out, html`<div class="err"><span>No certificate with that ID. Check the ID printed on the certificate. It looks like CERT-XXXX-XXXX-XXXX-XXXX-XXXX-XXXX-XXXX.</span></div>`);
  } catch (x) {
    setHtml(out, html`<div class="err"><span>${x instanceof ApiError ? x.message : 'Something went wrong. Please try again.'}</span></div>`);
  }
}

export function initCertificates(): void {
  onLayout(() => fillEventSelect($('#ce-ev'), (e) => e.certOn));
  $('#ce-form').addEventListener('submit', (e) => { void claim(e); });
  $('#vf-form').addEventListener('submit', (e) => { void verify(e); });
  $('#ce-flip').addEventListener('click', function (this: HTMLElement) {
    const f = $('#cflip'), on = f.classList.toggle('f');
    this.setAttribute('aria-pressed', String(on)); this.textContent = on ? 'Flip back to certificate' : 'Flip certificate';
    $('.back', f).setAttribute('aria-hidden', String(!on));
  });
  // /verify/<id>/ redirects to #verify=<id>: show the Verify box filled in and answer it
  onFragment('verify', (id) => { $<HTMLInputElement>('#vf-id').value = id.slice(0, 64); void verify(); });
  $('#ce-png').addEventListener('click', () => download('image/png'));
  $('#ce-jpg').addEventListener('click', () => download('image/jpeg'));
}
