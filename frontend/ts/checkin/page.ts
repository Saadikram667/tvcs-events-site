/** Check-in page behaviour. The shell is rendered by Django (templates/staff/checkin.html); this wires camera, manual lookup and results. */
import { ApiError, api } from '../api/client';
import { describeError, describeSuccess, extractToken, shouldProcess, type Outcome } from './logic';
import { CameraError, createScanner } from './scanner';

const CAMERA_TEXT: Record<string, string> = {
  denied: 'Camera access was blocked. Allow the camera for this site in your browser settings, or use the Student ID box below.',
  none: 'No camera was found on this device. Use the Student ID box below.',
  unsupported: 'This browser cannot open the camera here (it needs a secure https page). Use the Student ID box below.',
  failed: 'The camera could not start. Close other apps that use it, or use the Student ID box below.',
};

export function initCheckin(): void {
  const root = document.getElementById('ci');
  if (!root) return;
  const q = <T extends HTMLElement>(id: string): T => root.querySelector<T>(`#${id}`)!;
  const eventId = Number(root.dataset['eventId']);
  const tz = root.dataset['tz'] || undefined;
  const video = q<HTMLVideoElement>('ci-video');
  const camBox = q('ci-cam');
  const camMsg = q('ci-cam-msg');
  const start = q<HTMLButtonElement>('ci-start');
  const stop = q<HTMLButtonElement>('ci-stop');
  const result = q('ci-result');
  const count = q('ci-count');
  const form = q<HTMLFormElement>('ci-manual');
  const sid = q<HTMLInputElement>('ci-sid');

  let busy = false;
  let last: { text: string; at: number } | null = null;
  let resumeOnShow = false;

  const fmt = (iso: string | null | undefined): string => {
    if (!iso) return '';
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? '' : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short', ...(tz ? { timeZone: tz } : {}) });
  };

  function show(o: Outcome): void {
    result.hidden = false;
    result.className = `ci-result ${o.tone}`;
    result.replaceChildren();
    const t = document.createElement('h2');
    t.textContent = o.title;
    const p = document.createElement('p');
    p.textContent = o.detail;
    result.append(t, p);
  }

  async function refreshCount(): Promise<void> {
    try {
      const r = await api<{ event: { checked_in_count: number; seats_taken: number } }>('GET', `staff/events/${eventId}/`);
      count.textContent = `${r.event.checked_in_count} of ${r.event.seats_taken}`;
    } catch { /* the count is a convenience; keep the last value */ }
  }

  async function submit(body: Record<string, unknown>): Promise<boolean> {
    busy = true;
    show({ tone: 'warn', title: 'Checking...', detail: 'Looking up the ticket.' });
    try {
      const r = await api<Parameters<typeof describeSuccess>[0]>('POST', 'staff/check-in/', { event_id: eventId, ...body });
      show(describeSuccess(r, fmt(r.registration.checked_in_at)));
      void refreshCount();
      return true;
    } catch (e) {
      if (e instanceof ApiError) {
        const t = e.extra['opens_at'] ?? e.extra['closed_at'];
        show(describeError(e.code, e.message, fmt(typeof t === 'string' ? t : null)));
      } else show(describeError('network', ''));
      return false;
    } finally {
      busy = false;
    }
  }

  function onScan(text: string): void {
    const token = extractToken(text);
    if (!token) {
      if (shouldProcess(last, text, Date.now(), busy)) { last = { text, at: Date.now() }; show({ tone: 'bad', title: 'Not a ticket QR code', detail: 'That code is not one of our tickets. Try again or use the Student ID.' }); }
      return;
    }
    if (!shouldProcess(last, token, Date.now(), busy)) return;
    last = { text: token, at: Date.now() };
    void submit({ ticket_token: token });
  }

  const scanner = createScanner(video, onScan);

  async function startCamera(): Promise<void> {
    camMsg.hidden = true;
    start.disabled = true;
    try {
      await scanner.start();
      camBox.hidden = false;
      start.hidden = true;
      stop.hidden = false;
      stop.focus();
    } catch (e) {
      const problem = e instanceof CameraError ? e.problem : 'failed';
      camMsg.textContent = CAMERA_TEXT[problem] ?? CAMERA_TEXT['failed']!;
      camMsg.hidden = false;
      sid.focus();
    } finally {
      start.disabled = false;
    }
  }

  function stopCamera(): void {
    scanner.stop();
    camBox.hidden = true;
    stop.hidden = true;
    start.hidden = false;
  }

  start.addEventListener('click', () => void startCamera());
  stop.addEventListener('click', () => { resumeOnShow = false; stopCamera(); start.focus(); });
  // The camera must never keep running in a hidden tab or a page that was left.
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && scanner.running) { resumeOnShow = true; stopCamera(); }
    else if (!document.hidden && resumeOnShow) { resumeOnShow = false; camMsg.textContent = 'Camera paused while the page was hidden. Press Start camera to continue.'; camMsg.hidden = false; }
  });
  window.addEventListener('pagehide', stopCamera);

  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const raw = sid.value.trim();
    if (!raw) { show({ tone: 'warn', title: 'Enter a Student ID', detail: 'Type the Student ID/ARN number or paste the ticket code.' }); sid.focus(); return; }
    if (busy) return;
    const token = extractToken(raw);
    void submit(token ? { ticket_token: token } : { student_id: raw }).then((ok) => { if (ok) sid.value = ''; sid.focus(); });
  });

  void refreshCount();
  window.setInterval(() => { if (!document.hidden) void refreshCount(); }, 15000);
}
