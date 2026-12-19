/**
 * The single way the browser talks to the server (docs/API.md).
 * JSON in and out, Django CSRF flow (GET /api/v1/csrf/ once, X-CSRFToken on unsafe calls, one retry
 * on `csrf_failed`), and every failure surfaces as an `ApiError`.
 * Both error shapes are understood: events `{error:{code,message,fields}}` and media `{error:code,message,fields}`.
 */
export type Method = 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';

export interface ApiOptions {
  signal?: AbortSignal;
  /** Sent as the `Idempotency-Key` header (registration). */
  idempotencyKey?: string;
}

export class ApiError extends Error {
  status: number;
  code: string;
  fields?: Record<string, string>;
  /** Extra keys the server adds to some errors (opens_at, closed_at ...) and Retry-After seconds on 429. */
  extra: Record<string, unknown>;
  constructor(status: number, code: string, message: string, fields?: Record<string, string>, extra: Record<string, unknown> = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    if (fields) this.fields = fields;
    this.extra = extra;
  }
}

const BASE = '/api/v1';
let csrf: { token: string; header: string } | null = null;
let csrfPending: Promise<{ token: string; header: string }> | null = null;

function correlationId(): string {
  try { return crypto.randomUUID(); } catch { return String(Date.now()); }
}

async function parse(res: Response): Promise<unknown> {
  const text = await res.text();
  if (!text) return null;
  try { return JSON.parse(text) as unknown; } catch { return null; }
}

function toError(res: Response, data: unknown): ApiError {
  const d = (data && typeof data === 'object' ? data : {}) as Record<string, unknown>;
  const e = d['error'];
  let code = 'http_' + res.status, message = '', fields: Record<string, string> | undefined;
  const extra: Record<string, unknown> = {};
  let src: Record<string, unknown> = d;
  if (e && typeof e === 'object') {
    src = e as Record<string, unknown>;
    if (typeof src['code'] === 'string') code = src['code'];
    if (typeof src['message'] === 'string') message = src['message'];
  } else if (typeof e === 'string') {
    code = e;
    if (typeof d['message'] === 'string') message = d['message'];
  }
  const f = src['fields'];
  if (f && typeof f === 'object') {
    fields = {};
    for (const [k, v] of Object.entries(f as Record<string, unknown>)) if (typeof v === 'string') fields[k] = v;
  }
  for (const [k, v] of Object.entries(src)) if (k !== 'code' && k !== 'message' && k !== 'fields') extra[k] = v;
  const ra = res.headers.get('Retry-After');
  if (ra) extra['retry_after'] = Number(ra) || ra;
  if (!message) message = res.status === 429 ? 'Too many attempts. Please wait a little and try again.' : res.status >= 500 ? 'Something went wrong on our side. Please try again.' : 'The request could not be completed.';
  return new ApiError(res.status, code, message, fields, extra);
}

function loadCsrf(signal?: AbortSignal): Promise<{ token: string; header: string }> {
  if (csrf) return Promise.resolve(csrf);
  csrfPending ??= (async () => {
    const res = await fetch(BASE + '/csrf/', { credentials: 'same-origin', headers: { Accept: 'application/json' }, ...(signal ? { signal } : {}) });
    const data = (await parse(res)) as { csrf_token?: string; header?: string } | null;
    if (!res.ok || !data?.csrf_token) throw toError(res, data);
    csrf = { token: data.csrf_token, header: data.header || 'X-CSRFToken' };
    return csrf;
  })().finally(() => { csrfPending = null; });
  return csrfPending;
}

export async function api<T>(method: Method, path: string, body?: unknown, opts: ApiOptions = {}): Promise<T> {
  const unsafe = method !== 'GET';
  for (let attempt = 0; ; attempt++) {
    const headers: Record<string, string> = { Accept: 'application/json', 'X-Correlation-ID': correlationId() };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (opts.idempotencyKey) headers['Idempotency-Key'] = opts.idempotencyKey;
    if (unsafe) { const c = await loadCsrf(opts.signal); headers[c.header] = c.token; }
    let res: Response;
    try {
      res = await fetch(path.startsWith('/api/') ? path : BASE + '/' + path.replace(/^\/+/, ''), {
        method, headers, credentials: 'same-origin',
        ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
        ...(opts.signal ? { signal: opts.signal } : {}),
      });
    } catch (e) {
      if (e instanceof DOMException && e.name === 'AbortError') throw e;
      throw new ApiError(0, 'network', 'We could not reach the server. Check your connection and try again.');
    }
    const data = await parse(res);
    if (res.ok) return data as T;
    const err = toError(res, data);
    if (unsafe && attempt === 0 && err.code === 'csrf_failed') { csrf = null; continue; }
    throw err;
  }
}

/** `path` is "/api/v1/..." or relative to /api/v1 (e.g. "events/?when=all", "staff/me/"). */
export const get = <T>(path: string, opts?: ApiOptions) => api<T>('GET', path, undefined, opts);
export const post = <T>(path: string, body?: unknown, opts?: ApiOptions) => api<T>('POST', path, body, opts);
