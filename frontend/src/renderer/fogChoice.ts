/**
 * Which fog mask the table may show (audit А-06). Fail-closed: the table never keeps a
 * previous, possibly MORE revealed mask indefinitely.
 *
 * - A mask belongs to one campaign + scene (`key`) and one monotonic `rev`.
 * - While the mask for the current rev loads, the previous mask of the same key may stay
 *   briefly (no flicker on every brush stroke) — but ONLY if every change since it was a
 *   reveal (`cached.rev >= closedRev`): a more closed mask may stand in, a more open one
 *   never (a hidden area must not stay visible even for a moment). At most FOG_STALE_MS,
 *   and never after the load failed. Otherwise nothing is returned and the renderer shows
 *   a black frame until the current mask arrives.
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

/**
 * allowPrevious: false once the stale window for (key, rev) is over or its load failed.
 * closedRev: Fog.closed_rev — the last change that may have hidden something.
 */
export function chooseFog<T>(cached: CachedFog<T> | null, key: string | null, rev: number, allowPrevious: boolean,
  closedRev = rev): T | null {
  if (!key || !cached || cached.key !== key) return null;
  if (cached.rev === rev) return cached.el;
  if (cached.rev > rev) return null; // the view went back in time: do not trust a newer mask either
  if (cached.rev < closedRev) return null; // something was hidden since: the old mask is more open
  return allowPrevious ? cached.el : null;
}

/**
 * May the output show the composed table at all? False = the renderer clears the output to
 * black WITHOUT sampling the table canvas (audit А-06): an unknown frame is never shown,
 * whatever the canvas → texture path of the GPU/driver does with a stale snapshot. Dice and
 * the test pattern are not drawn over an unknown frame either. A table with no scene is known
 * (black, dice allowed).
 */
export function frameKnown(
  s: { blackout: boolean; scene: { fog: { enabled: boolean } } | null } | null,
  mapReady: boolean,
  fogReady: boolean,
): boolean {
  if (!s || s.blackout) return false;
  if (!s.scene) return true;
  return mapReady && (!s.scene.fog.enabled || fogReady);
}

/** Retry delay after the n-th failed load (0-based): 0.5 s, 1 s, 2 s, 4 s, then 5 s. */
export function fogRetryDelay(attempt: number): number {
  return Math.min(5000, 500 * 2 ** attempt);
}
