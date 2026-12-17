/**
 * Regression tests for the frontend defects of the external M1 audit (2026-12-15).
 * А-01 command ids on plain-HTTP LAN pages, А-10 WebGL restore of the projector output.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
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
