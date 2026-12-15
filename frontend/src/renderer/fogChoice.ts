/**
 * Which fog mask the table may show (audit А-06). Fail-closed: the table never keeps a
 * previous, possibly MORE revealed mask indefinitely.
 *
 * - A mask belongs to one campaign + scene (`key`) and one monotonic `rev`.
 * - While the mask for the current rev loads, the previous mask of the same key may stay
 *   briefly (no flicker on every brush stroke): at most FOG_STALE_MS, and never after the
 *   load failed. Then nothing is returned and the renderer does not draw the map at all
 *   (black table) until the current mask arrives.
 */
export const FOG_STALE_MS = 1500;

export interface CachedFog<T> {
  key: string;
  rev: number;
  el: T;
}

export function fogKey(sessionId: string | null, sceneId: string | null): string | null {
  return sessionId && sceneId ? `${sessionId}|${sceneId}` : null;
}

export function fogTag(key: string | null, rev: number): string {
  return `${key}#${rev}`;
}

/** allowPrevious: false once the stale window for (key, rev) is over or its load failed. */
export function chooseFog<T>(cached: CachedFog<T> | null, key: string | null, rev: number, allowPrevious: boolean): T | null {
  if (!key || !cached || cached.key !== key) return null;
  if (cached.rev === rev) return cached.el;
  if (cached.rev > rev) return null; // the view went back in time: do not trust a newer mask either
  return allowPrevious ? cached.el : null;
}

/** Retry delay after the n-th failed load (0-based): 0.5 s, 1 s, 2 s, 4 s, then 5 s. */
export function fogRetryDelay(attempt: number): number {
  return Math.min(5000, 500 * 2 ** attempt);
}
