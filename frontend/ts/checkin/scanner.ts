/** Camera QR scanning: native BarcodeDetector when present, otherwise jsQR (loaded on demand, only then). */

interface DetectorLike { detect(source: CanvasImageSource): Promise<{ rawValue: string }[]> }
declare global {
  interface Window { BarcodeDetector?: { new (opts: { formats: string[] }): DetectorLike; getSupportedFormats?: () => Promise<string[]> } }
}

export type CameraProblem = 'denied' | 'none' | 'unsupported' | 'failed';

export class CameraError extends Error {
  problem: CameraProblem;
  constructor(problem: CameraProblem) {
    super(problem);
    this.problem = problem;
  }
}

export interface Scanner {
  start(): Promise<void>;
  stop(): void;
  readonly running: boolean;
}

async function makeDecoder(): Promise<(video: HTMLVideoElement, canvas: HTMLCanvasElement) => Promise<string | null>> {
  const BD = window.BarcodeDetector;
  if (BD) {
    try {
      const formats = (await BD.getSupportedFormats?.()) ?? ['qr_code'];
      if (formats.includes('qr_code')) {
        const det = new BD({ formats: ['qr_code'] });
        return async (video) => (await det.detect(video))[0]?.rawValue ?? null;
      }
    } catch { /* fall through to jsQR */ }
  }
  const { default: jsQR } = await import('jsqr');
  return async (video, canvas) => {
    const scale = Math.min(1, 480 / Math.max(video.videoWidth, 1));
    const w = Math.max(1, Math.round(video.videoWidth * scale));
    const h = Math.max(1, Math.round(video.videoHeight * scale));
    canvas.width = w;
    canvas.height = h;
    const g = canvas.getContext('2d', { willReadFrequently: true });
    if (!g) return null;
    g.drawImage(video, 0, 0, w, h);
    return jsQR(g.getImageData(0, 0, w, h).data, w, h, { inversionAttempts: 'dontInvert' })?.data ?? null;
  };
}

export function createScanner(video: HTMLVideoElement, onCode: (text: string) => void): Scanner {
  const canvas = document.createElement('canvas');
  let stream: MediaStream | null = null;
  let timer = 0;
  let running = false;

  const loop = (decode: (v: HTMLVideoElement, c: HTMLCanvasElement) => Promise<string | null>): void => {
    if (!running) return;
    const next = (): void => { if (running) timer = window.setTimeout(() => loop(decode), 160); };
    if (video.readyState < 2 || document.hidden) return next();
    decode(video, canvas).then((t) => { if (t && running) onCode(t); }, () => { /* a bad frame is not an error */ }).finally(next);
  };

  return {
    get running() { return running; },
    async start() {
      if (running) return;
      if (!navigator.mediaDevices?.getUserMedia) throw new CameraError('unsupported');
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' } }, audio: false });
      } catch (e) {
        const name = e instanceof DOMException ? e.name : '';
        throw new CameraError(name === 'NotAllowedError' || name === 'SecurityError' ? 'denied' : name === 'NotFoundError' || name === 'OverconstrainedError' ? 'none' : 'failed');
      }
      video.srcObject = stream;
      video.setAttribute('playsinline', '');
      video.muted = true;
      try {
        await video.play();
        const decode = await makeDecoder();
        running = true;
        loop(decode);
      } catch {
        this.stop();
        throw new CameraError('failed');
      }
    },
    stop() {
      running = false;
      clearTimeout(timer);
      stream?.getTracks().forEach((t) => t.stop());
      stream = null;
      video.srcObject = null;
    },
  };
}
