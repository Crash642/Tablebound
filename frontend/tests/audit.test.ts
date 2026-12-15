/**
 * Regression tests for the frontend defects of the external M1 audit (2026-12-15).
 * А-01 command ids on plain-HTTP LAN pages, А-06 fail-closed fog, А-10 WebGL restore.
 * А-04 (campaign switch while offline) is covered end-to-end in e2e/tests/audit.spec.ts.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { chooseFog, fogKey, fogRetryDelay, fogTag, frameKnown, type CachedFog } from '../src/renderer/fogChoice';
import { Warp } from '../src/renderer/warp';
import { newId } from '../src/state/session';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('А-01: command ids without a secure context', () => {
  it('works when crypto.randomUUID is missing (http://192.168.x.y)', () => {
    const real = globalThis.crypto;
    // What a browser exposes on a non-secure origin: getRandomValues yes, randomUUID no.
    vi.stubGlobal('crypto', { getRandomValues: real.getRandomValues.bind(real) });
    expect('randomUUID' in globalThis.crypto).toBe(false);
    const id = newId();
    expect(id).toMatch(/^[0-9a-f]{32}$/); // valid for the server's command_id pattern (8–64, [A-Za-z0-9_-])
  });

  it('is random: no collisions in 10 000 ids, all hex digits used', () => {
    const ids = new Set(Array.from({ length: 10_000 }, newId));
    expect(ids.size).toBe(10_000);
    expect(new Set([...ids].join('')).size).toBe(16);
  });

  it('never falls back to Math.random', () => {
    const spy = vi.spyOn(Math, 'random');
    newId();
    expect(spy).not.toHaveBeenCalled();
    spy.mockRestore();
  });
});

describe('А-06: fog mask is fail-closed', () => {
  const k = fogKey('camp-a', 'scene-1');
  const cached = (key: string | null, rev: number): CachedFog<string> => ({ key: key!, rev, el: `mask@${rev}` });

  it('shows the mask of exactly the current campaign, scene and rev', () => {
    expect(chooseFog(cached(k, 5), k, 5, false)).toBe('mask@5');
  });

  it('keeps the previous mask only while the current one is loading, and only after reveals', () => {
    expect(chooseFog(cached(k, 4), k, 5, true, 4)).toBe('mask@4'); // 5 only revealed: a more closed mask may stay
    expect(chooseFog(cached(k, 4), k, 5, false, 4)).toBeNull(); // window over or load failed: black table
    expect(chooseFog(cached(k, 4), k, 5, true, 5)).toBeNull(); // 5 hid something: never the more open mask
    expect(chooseFog(cached(k, 3), k, 6, true, 4)).toBeNull(); // a hide happened between 3 and 6
  });

  it('never reuses a mask of another scene or another campaign with the same scene id', () => {
    expect(chooseFog(cached(fogKey('camp-a', 'scene-2'), 5), k, 5, true)).toBeNull();
    expect(chooseFog(cached(fogKey('camp-b', 'scene-1'), 5), k, 5, true)).toBeNull();
  });

  it('does not trust a mask newer than the view', () => {
    expect(chooseFog(cached(k, 7), k, 5, true)).toBeNull();
  });

  it('has nothing to show without a scene', () => {
    expect(chooseFog(cached(k, 1), null, 1, true)).toBeNull();
    expect(fogKey(null, 's')).toBeNull();
  });

  it('tags distinguish campaign, scene and rev', () => {
    expect(fogTag(k, 5)).not.toBe(fogTag(k, 6));
    expect(fogTag(fogKey('a', 's'), 1)).not.toBe(fogTag(fogKey('b', 's'), 1));
  });

  it('retries with bounded exponential backoff', () => {
    expect([0, 1, 2, 3, 4, 10].map(fogRetryDelay)).toEqual([500, 1000, 2000, 4000, 5000, 5000]);
  });

  it('an unknown frame is never shown: the output is cleared, the table canvas not sampled', () => {
    const fogged = { blackout: false, scene: { fog: { enabled: true } } };
    expect(frameKnown(fogged, true, false)).toBe(false); // fog failed / loading past the stale window
    expect(frameKnown(fogged, false, true)).toBe(false); // map not loaded (audit M1-12)
    expect(frameKnown(fogged, true, true)).toBe(true);
    expect(frameKnown({ ...fogged, blackout: true }, true, true)).toBe(false);
    expect(frameKnown({ blackout: false, scene: { fog: { enabled: false } } }, true, false)).toBe(true);
    expect(frameKnown({ blackout: false, scene: null }, false, false)).toBe(true); // empty table is known
    expect(frameKnown(null, true, true)).toBe(false);
  });
});

/** Minimal WebGL2 stand-in: every method is a no-op returning a truthy handle. */
function fakeCanvas() {
  const listeners = new Map<string, Set<(e: Event) => void>>();
  let lost = false;
  const gl = new Proxy({} as Record<string, unknown>, {
    get(target, prop: string) {
      if (prop === 'isContextLost') return () => lost;
      if (prop === 'getShaderParameter') return () => true;
      if (prop in target) return target[prop];
      return /^[A-Z_0-9]+$/.test(prop) ? 1 : () => ({});
    },
  });
  const canvas = {
    width: 100, height: 100,
    getContext: (kind: string) => (kind === 'webgl2' ? gl : null),
    addEventListener: (t: string, f: (e: Event) => void) => {
      if (!listeners.has(t)) listeners.set(t, new Set());
      listeners.get(t)!.add(f);
    },
    removeEventListener: (t: string, f: (e: Event) => void) => listeners.get(t)?.delete(f),
    fire: (t: string) => {
      lost = t === 'webglcontextlost';
      const e = { preventDefault: vi.fn() } as unknown as Event;
      listeners.get(t)?.forEach((f) => f(e));
      return e;
    },
    count: (t: string) => listeners.get(t)?.size ?? 0,
  };
  return canvas;
}

describe('А-10: WebGL context restore redraws the current frame', () => {
  it('asks its owner to redraw after the context is restored', () => {
    const c = fakeCanvas();
    const redraw = vi.fn();
    const w = new Warp(c as unknown as HTMLCanvasElement, redraw);
    expect(w.mode).toBe('webgl2');
    const lostEvt = c.fire('webglcontextlost');
    expect(lostEvt.preventDefault).toHaveBeenCalled(); // otherwise the browser never restores it
    expect(redraw).not.toHaveBeenCalled();
    c.fire('webglcontextrestored');
    expect(redraw).toHaveBeenCalledTimes(1);
  });

  it('removes its listeners on dispose (no redraw of an unmounted canvas)', () => {
    const c = fakeCanvas();
    const redraw = vi.fn();
    const w = new Warp(c as unknown as HTMLCanvasElement, redraw);
    expect(c.count('webglcontextrestored')).toBe(1);
    w.dispose();
    expect(c.count('webglcontextrestored')).toBe(0);
    c.fire('webglcontextrestored');
    expect(redraw).not.toHaveBeenCalled();
  });
});
