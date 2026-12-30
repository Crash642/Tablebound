/** B5.2: every kind of strike is drawn once before the first blow, so that the graphics card meets nothing new in the middle of it. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const draws: string[] = [];
let sheets = 0, status = 200;
const g = new Proxy({}, { get: (_, k) => (k === 'createRadialGradient' || k === 'createLinearGradient' ? () => ({ addColorStop() {} }) : (...a: unknown[]) => { void a; draws.push(String(k)); }), set: () => true });
const spare = { width: 0, height: 0, getContext: () => g };
beforeEach(() => {
  vi.resetModules();
  draws.length = sheets = 0;
  status = 200;
  vi.stubGlobal('document', { createElement: () => spare });
  vi.stubGlobal('fetch', async () => ({ ok: status === 200, status, blob: async () => new Blob() }));
  vi.stubGlobal('createImageBitmap', async () => { sheets++; return { close() {} }; });
});
afterEach(() => { vi.unstubAllGlobals(); });

describe('the rehearsal of the strikes', () => {
  it('draws every kind at three moments, once for the page, and lets the spare sheet go', async () => {
    const { rehearseStrikes } = await import('../src/game/strikeDraw');
    await rehearseStrikes(56);
    expect(sheets).toBe(1 + 23 * 3);          // the atlas itself, then each finished drawing
    expect(draws.filter((k) => k === 'drawImage').length).toBeGreaterThan(100);
    expect([spare.width, spare.height]).toEqual([0, 0]);
    await rehearseStrikes(56);
    expect(sheets).toBe(1 + 23 * 3);
  });
  it('an atlas that did not come stops nothing and is asked for again', async () => {
    const { rehearseStrikes } = await import('../src/game/strikeDraw');
    status = 503;
    await rehearseStrikes(56);
    expect(sheets).toBe(0);
    status = 200;
    await rehearseStrikes(56);
    expect(sheets).toBe(1 + 23 * 3);
  });
});
