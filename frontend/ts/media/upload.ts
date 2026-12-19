/**
 * Team and event media upload (browser side).
 *
 * Flow per file: validate -> POST /api/v1/media/sign/ (server chooses the path and issues a
 * short-lived signed upload token) -> TUS resumable upload straight to Supabase Storage with
 * the token in `x-signature` -> POST /api/v1/media/complete/ (server verifies size and type).
 * The service-role key never reaches the browser. Not wired into the admin UI yet.
 */
import { Upload } from 'tus-js-client';
import { SITE_VIDEO_MAX_BYTES, backgroundVideoProblem } from './rules';

export { MAX_BG_SECONDS, SITE_VIDEO_MAX_BYTES, backgroundVideoProblem, videoDurationOk } from './rules';

export type MediaKind = 'image' | 'video';
/**
 * `prof` = a team member's profile photo: set from Admin > Team, never listed in the public memories gallery.
 * `cover` = an event's cover picture (photo only) and `site` = homepage panel / team campus media (photo or a short video).
 * Neither is ever listed in the public gallery.
 */
export type MediaCategory = 'team' | 'bts' | 'prep' | 'prof' | 'cover' | 'site';

export const CATEGORY_LABEL: Record<MediaCategory, string> = {
  team: 'Team',
  bts: 'Behind the scenes',
  prep: 'Certificates & awards', // the stored key stays "prep" so existing uploads keep their category
  prof: 'Profile photo',
  cover: 'Event cover',
  site: 'Site media',
};

/** The groups the Team Memories gallery offers (the others are managed from their own tabs). */
export const GALLERY_CATEGORIES: readonly MediaCategory[] = ['team', 'bts', 'prep'];

/** Supabase TUS requires exactly 6 MiB chunks. */
export const CHUNK_SIZE = 6 * 1024 * 1024;
/** Largest video in MB. The server renders its limit (MEDIA_VIDEO_MAX_MIB) onto #adm; 150 is the product limit. Pre-check only. */
export const videoLimitMb = (): number =>
  (typeof document === 'undefined' ? 0 : Number(document.getElementById('adm')?.dataset['videoMb'])) || 150;
export const maxBytes = (kind: MediaKind, category?: MediaCategory): number =>
  kind === 'image' ? 10 * 1048576 : category === 'site' ? SITE_VIDEO_MAX_BYTES : videoLimitMb() * 1048576;
const TOO_LARGE = (category?: MediaCategory): string =>
  category === 'site' ? 'photos 10 MB, background clips 8 MB' : `photos 10 MB, videos ${videoLimitMb()} MB`;
export const ACCEPT_ATTR = 'image/jpeg,image/png,image/webp,image/gif,image/avif,video/mp4,video/webm';

const TYPES: Record<string, { kind: MediaKind; exts: readonly string[] }> = {
  'image/jpeg': { kind: 'image', exts: ['jpg', 'jpeg'] },
  'image/png': { kind: 'image', exts: ['png'] },
  'image/webp': { kind: 'image', exts: ['webp'] },
  'image/gif': { kind: 'image', exts: ['gif'] },
  'image/avif': { kind: 'image', exts: ['avif'] },
  'video/mp4': { kind: 'video', exts: ['mp4'] },
  'video/webm': { kind: 'video', exts: ['webm'] },
};

export interface UploadMeta {
  category: MediaCategory;
  /** Omit for team memories. */
  eventId?: number | null;
  caption?: string;
  /** Photos only; ignored for videos. */
  altText?: string;
  /** Photos only: a link to a video hosted elsewhere (YouTube, Drive...). The picture becomes its play button. */
  linkUrl?: string;
}

export interface MediaItem {
  id: number;
  kind: MediaKind;
  category: MediaCategory;
  caption: string;
  alt_text: string;
  /** Present on photos that stand in for a video hosted elsewhere. */
  link_url?: string;
  content_type: string;
  event_id: number | null;
  created_at: string;
  url: string;
}

// ---------------------------------------------------------------- validation (client pre-check; the server decides)
export type Classification =
  | { ok: true; kind: MediaKind }
  | { ok: false; reason: 'type' | 'size' };

export function classifyFile(file: Pick<File, 'name' | 'type' | 'size'>, category?: MediaCategory): Classification {
  const t = TYPES[file.type];
  const ext = file.name.includes('.') ? (file.name.split('.').pop() ?? '').toLowerCase() : '';
  // An empty file or a type/extension mismatch counts as "not allowed", as in the prototype.
  if (!t || !t.exts.includes(ext) || file.size <= 0) return { ok: false, reason: 'type' };
  if (t.kind === 'video' && (category === 'prof' || category === 'cover')) return { ok: false, reason: 'type' }; // photos only
  if (file.size > maxBytes(t.kind, category)) return { ok: false, reason: 'size' };
  return { ok: true, kind: t.kind };
}

/** Length in seconds of a local video file (a hidden <video> reads its metadata); null when it cannot be read. */
export function readVideoSeconds(file: File): Promise<number | null> {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file);
    const v = document.createElement('video');
    const done = (n: number | null): void => { URL.revokeObjectURL(url); v.removeAttribute('src'); resolve(n); };
    v.preload = 'metadata';
    v.muted = true;
    v.onloadedmetadata = () => done(Number.isFinite(v.duration) ? v.duration : null);
    v.onerror = () => done(null);
    window.setTimeout(() => done(null), 8000);
    v.src = url;
  });
}

/** Everything the browser can check before a `site` upload: type, size and (for a video) the 5 second limit. '' means fine. */
export async function checkSiteFile(file: File, allowVideo: boolean): Promise<string> {
  const c = classifyFile(file, 'site');
  if (!c.ok) return c.reason === 'size' ? 'That file is too large (photos 10 MB, background clips 8 MB).' : 'Use a JPG, PNG, WebP, GIF or AVIF photo' + (allowVideo ? ', or an MP4 or WebM clip.' : '.');
  if (c.kind === 'image') return '';
  if (!allowVideo) return 'This spot takes a photo, not a video.';
  return backgroundVideoProblem(file, await readVideoSeconds(file));
}

export interface Precheck {
  accepted: File[];
  badType: number;
  tooLarge: number;
  /** Prototype-style explanation of what was skipped; empty when nothing was. */
  message: string;
}

export function precheckFiles(files: ArrayLike<File>, category?: MediaCategory): Precheck {
  const accepted: File[] = [];
  let badType = 0;
  let tooLarge = 0;
  for (const f of Array.from(files)) {
    const c = classifyFile(f, category);
    if (c.ok) accepted.push(f);
    else if (c.reason === 'size') tooLarge++;
    else badType++;
  }
  const parts: string[] = [];
  if (badType) parts.push(`${badType} skipped: only JPG, PNG, WebP, GIF, AVIF, MP4 and WebM are allowed.`);
  if (tooLarge) parts.push(`${tooLarge} skipped: too large (${TOO_LARGE(category)}).`);
  return { accepted, badType, tooLarge, message: parts.join(' ') };
}

export function uploadedMessage(count: number, skippedMessage = ''): string {
  return `${count} ${count === 1 ? 'file uploaded.' : 'files uploaded.'} ${skippedMessage}`.trim();
}

// ---------------------------------------------------------------- errors
export type UploadErrorCode = 'invalid' | 'auth' | 'storage' | 'upload' | 'verify' | 'aborted';

export class UploadError extends Error {
  constructor(
    public readonly code: UploadErrorCode,
    message: string,
    public readonly fields: Record<string, string> = {},
  ) {
    super(message);
    this.name = 'UploadError';
  }
}

// ---------------------------------------------------------------- server calls
interface SignResponse {
  asset_id: number;
  bucket: string;
  path: string;
  token: string;
  endpoint: string;
  chunk_size: number;
  apikey: string | null;
}

export interface UploadOptions {
  onProgress?: (fraction: number) => void;
  signal?: AbortSignal;
  /** Defaults to /api/v1/media. */
  apiBase?: string;
}

function csrfToken(): string {
  const m = /(?:^|; )csrftoken=([^;]*)/.exec(document.cookie);
  return m?.[1] ? decodeURIComponent(m[1]) : '';
}

async function postJson<T>(url: string, body: unknown, signal?: AbortSignal): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
      body: JSON.stringify(body),
      ...(signal ? { signal } : {}),
    });
  } catch (e) {
    if (signal?.aborted) throw new UploadError('aborted', 'Upload cancelled.');
    throw new UploadError('storage', 'Could not reach the server. Check your connection and try again.');
  }
  const data = (await res.json().catch(() => ({}))) as {
    error?: string;
    message?: string;
    fields?: Record<string, string>;
  };
  if (res.ok) return data as T;
  if (res.status === 401 || res.status === 403) throw new UploadError('auth', 'Sign in as staff to upload.');
  const code: UploadErrorCode = res.status === 400 ? 'invalid' : res.status === 409 || res.status === 422 ? 'verify' : 'storage';
  throw new UploadError(code, data.message ?? 'The upload failed.', data.fields ?? {});
}

function tusUpload(file: File, s: SignResponse, opts: UploadOptions): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    const upload = new Upload(file, {
      endpoint: s.endpoint,
      // Signed token only: no Authorization header (the signed route does not take a JWT).
      headers: { 'x-signature': s.token, ...(s.apikey ? { apikey: s.apikey } : {}) },
      metadata: { bucketName: s.bucket, objectName: s.path, contentType: file.type, cacheControl: '3600' },
      chunkSize: s.chunk_size || CHUNK_SIZE,
      retryDelays: [0, 3000, 5000, 10000, 20000],
      uploadDataDuringCreation: true,
      // Every upload gets a fresh server-chosen path, so a stored URL from an earlier attempt must never be resumed.
      storeFingerprintForResuming: false,
      removeFingerprintOnSuccess: true,
      onProgress: (sent, total) => opts.onProgress?.(total > 0 ? sent / total : 0),
      onError: () => reject(new UploadError('upload', 'The upload was interrupted. Try again.')),
      onSuccess: () => {
        opts.onProgress?.(1);
        resolve();
      },
    });
    opts.signal?.addEventListener(
      'abort',
      () => {
        void upload.abort(true);
        reject(new UploadError('aborted', 'Upload cancelled.'));
      },
      { once: true },
    );
    if (opts.signal?.aborted) return reject(new UploadError('aborted', 'Upload cancelled.'));
    upload.start();
  });
}

/** Upload one file end to end. Rejects with UploadError. */
export async function uploadFile(file: File, meta: UploadMeta, opts: UploadOptions = {}): Promise<MediaItem> {
  const c = classifyFile(file, meta.category);
  if (!c.ok) {
    throw new UploadError(
      'invalid',
      c.reason === 'size'
        ? `${file.name}: too large (${TOO_LARGE(meta.category)}).`
        : `${file.name}: only JPG, PNG, WebP, GIF, AVIF, MP4 and WebM are allowed.`,
    );
  }
  const base = opts.apiBase ?? '/api/v1/media';
  const signed = await postJson<SignResponse>(
    `${base}/sign/`,
    {
      filename: file.name,
      content_type: file.type,
      size: file.size,
      category: meta.category,
      event_id: meta.eventId ?? null,
      caption: meta.caption ?? '',
      alt_text: c.kind === 'image' ? (meta.altText ?? '') : '',
      link_url: c.kind === 'image' ? (meta.linkUrl ?? '') : '',
    },
    opts.signal,
  );
  await tusUpload(file, signed, opts);
  return postJson<MediaItem>(`${base}/complete/`, { asset_id: signed.asset_id }, opts.signal);
}

// ---------------------------------------------------------------- batch
export type FileResult =
  | { file: File; ok: true; item: MediaItem }
  | { file: File; ok: false; error: UploadError };

export interface BatchOptions {
  /** Per-file progress, 0..1. */
  onFileProgress?: (index: number, fraction: number) => void;
  onFileDone?: (index: number, result: FileResult) => void;
  signal?: AbortSignal;
  apiBase?: string;
  /** Files uploaded at the same time (default 2). */
  concurrency?: number;
}

/** Upload several files with per-file progress. Never rejects: inspect each result. */
export async function uploadFiles(files: File[], meta: UploadMeta, opts: BatchOptions = {}): Promise<FileResult[]> {
  const results: FileResult[] = new Array<FileResult>(files.length);
  let next = 0;
  const worker = async (): Promise<void> => {
    while (next < files.length) {
      const i = next++;
      const file = files[i];
      if (!file) continue;
      let result: FileResult;
      try {
        const item = await uploadFile(file, meta, {
          onProgress: (f) => opts.onFileProgress?.(i, f),
          ...(opts.signal ? { signal: opts.signal } : {}),
          ...(opts.apiBase ? { apiBase: opts.apiBase } : {}),
        });
        result = { file, ok: true, item };
      } catch (e) {
        result = { file, ok: false, error: e instanceof UploadError ? e : new UploadError('upload', 'The upload failed.') };
      }
      results[i] = result;
      opts.onFileDone?.(i, result);
    }
  };
  await Promise.all(Array.from({ length: Math.max(1, Math.min(opts.concurrency ?? 2, files.length)) }, worker));
  return results;
}

// ---------------------------------------------------------------- read / delete (for the admin tab and galleries)
export async function listMedia(
  filter: { category?: MediaCategory; kind?: MediaKind; event?: number | 'none'; limit?: number; offset?: number } = {},
  apiBase = '/api/v1/media',
): Promise<MediaItem[]> {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(filter)) if (v !== undefined) q.set(k, String(v));
  const res = await fetch(`${apiBase}/?${q.toString()}`, { credentials: 'same-origin' });
  if (!res.ok) throw new UploadError('storage', 'Could not load the gallery.');
  return ((await res.json()) as { items: MediaItem[] }).items;
}

/** Staff only. The two-step "are you sure" is the caller's job. */
export async function deleteMedia(id: number, apiBase = '/api/v1/media'): Promise<void> {
  const res = await fetch(`${apiBase}/${id}/`, {
    method: 'DELETE',
    credentials: 'same-origin',
    headers: { 'X-CSRFToken': csrfToken() },
  });
  if (!res.ok) throw new UploadError(res.status === 401 || res.status === 403 ? 'auth' : 'storage', 'Could not delete that file.');
}
