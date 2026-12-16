/**
 * Small fetch wrapper for the loopback API. Every failure becomes an ApiError with the server's
 * {code, message, params} when present. `missing` marks an endpoint that does not exist in this
 * backend build (route-level 404/405), so screens can show an honest "not available yet" state
 * instead of inventing a result.
 */

import { getLanguage } from '../i18n';

/** Sent with every request so the server can add Russian texts to issues (`text`). */
export function langHeaders(extra?: Record<string, string>): Record<string, string> {
  return { 'Accept-Language': getLanguage(), ...extra };
}

export interface ApiErrorBody {
  code?: string;
  message?: string;
  params?: Record<string, string | number>;
  field?: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly params: Record<string, string | number>;
  readonly missing: boolean;
  readonly body: unknown;

  constructor(status: number, code: string, message: string, params: Record<string, string | number>, missing: boolean, body: unknown) {
    super(message);
    this.status = status;
    this.code = code;
    this.params = params;
    this.missing = missing;
    this.body = body;
  }
}

const ROUTE_MISSING = new Set(['Not Found', 'Не найдено', 'Method Not Allowed']);

function toError(status: number, body: unknown, path: string): ApiError {
  const b = (body ?? {}) as Record<string, unknown>;
  const err = (b.error ?? null) as ApiErrorBody | null;
  if (err && typeof err === 'object') {
    return new ApiError(status, err.code ?? `http_${status}`, err.message ?? '', err.params ?? {}, false, body);
  }
  const detail = b.detail;
  if ((status === 404 || status === 405) && (detail === undefined || (typeof detail === 'string' && ROUTE_MISSING.has(detail)))) {
    return new ApiError(status, 'endpoint_missing', path, { path }, true, body);
  }
  if (Array.isArray(detail)) { // FastAPI request validation (422)
    const first = detail[0] as { loc?: unknown[]; msg?: string } | undefined;
    const field = (first?.loc ?? []).filter((x) => x !== 'body').join('.');
    return new ApiError(status, 'invalid_request', `${field}: ${first?.msg ?? ''}`, { field }, false, body);
  }
  if (detail && typeof detail === 'object') {
    const d = detail as ApiErrorBody;
    return new ApiError(status, d.code ?? `http_${status}`, d.message ?? '', d.params ?? {}, false, body);
  }
  return new ApiError(status, `http_${status}`, typeof detail === 'string' ? detail : '', {}, false, body);
}

export async function request<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  let r: Response;
  try {
    r = await fetch(path, {
      method,
      signal,
      headers: langHeaders(body === undefined ? undefined : { 'Content-Type': 'application/json' }),
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e;
    throw new ApiError(0, 'offline', '', {}, false, null);
  }
  const text = await r.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }
  // A GET to an unknown non-API path returns the SPA's index.html: that is a missing endpoint too.
  if (r.ok && typeof parsed === 'string' && parsed.trimStart().startsWith('<')) {
    throw new ApiError(404, 'endpoint_missing', path, { path }, true, null);
  }
  if (!r.ok) throw toError(r.status, parsed, path);
  return parsed as T;
}

export const api = {
  get: <T>(path: string, signal?: AbortSignal) => request<T>('GET', path, undefined, signal),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body ?? {}),
  put: <T>(path: string, body: unknown) => request<T>('PUT', path, body),
  patch: <T>(path: string, body: unknown) => request<T>('PATCH', path, body),
  del: <T>(path: string) => request<T>('DELETE', path),
};

export function qs(params: Record<string, string | number | boolean | undefined | null | string[]>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === '') continue;
    if (Array.isArray(v)) v.forEach((x) => u.append(k, x));
    else u.set(k, String(v));
  }
  const s = u.toString();
  return s ? `?${s}` : '';
}
