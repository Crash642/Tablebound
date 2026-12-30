/** B5.4: the raven of the slope: seen, he flies up, sits and flies home; unseen, he is a shadow that tells no side. */
import { describe, expect, it, vi } from 'vitest';
import { amid, perch, roomsPainter, wings } from '../src/game/scene/witches/paint/rooms';
import { Look } from '../src/game/scene/witches/look';
import { partOf } from '../src/game/scene/witches/shows';

/** a canvas that remembers where the pen was put */
const sheet = (put: number[][]) => {
  const pen: unknown = new Proxy({ canvas: { width: 1568, height: 1120 }, getTransform: () => ({ a: 1, b: 0, c: 0, d: 1, e: 0, f: 0 }), translate: (x: number, y: number) => { put.push([x, y]); } } as Record<string, unknown>, {
    get: (t, k: string) => t[k] ?? (/^create/.test(k) ? () => ({ addColorStop() {}, setTransform() {} }) : () => undefined),
    set: (t, k: string, v) => { t[k] = v; return true; },
  });
  return { width: 1568, height: 1120, getContext: () => pen } as unknown as HTMLCanvasElement;
};
const bank = { images: new Proxy({}, { get: (_, name) => ({ name: String(name), width: 100, height: 100 }), has: () => true }) } as never;
const state = (npcs: string[]) => ({ w: 28, h: 20, npcs: npcs.map((ref) => ({ id: ref, ref, alive: true, x: 22, y: 11 })), enemies: [], heroes: [], explored: [], scene: { look: [] }, stand: [[4, 6]], flags: [], lines: [], doors: [], things: [], items: [], objects: [] }) as never;
const told = (npcs: string[], age: number): number[][] => {
  vi.stubGlobal('document', { createElement: () => sheet([]) }); vi.stubGlobal('Path2D', class {});
  const put: number[][] = [], part = partOf({ id: 'c', fx: 'sp.show', params: { show: 'SL12/5' } } as never)!;
  const painter = roomsPainter('slope', sheet(put), bank, false, { has: () => false, lay: () => false } as never);
  painter.draw({ look: new Look(state(npcs)), now: age * 1000, T: age, going: [{ key: 'x', fx: 'sp.show', start: 0, d: 5.1, params: { show: 'SL12/5' }, part }] } as never);
  vi.unstubAllGlobals();
  return put.filter(([x, y]) => x === 4.5 * 56 && y === 6.5 * 56);
};

describe('the raven who has seen the heroes', () => {
  it('flies up, sits for more than a second and flies back without a jump', () => {
    expect(perch(1)).toBe(1);
    expect(perch(2.4)).toBe(2.4);
    expect(perch(3.99)).toBeCloseTo(3.99);
    expect(perch(4.0001)).toBeCloseTo(5.1 * .47, 2);   // the picture of a bird that sits
    expect(perch(5.1)).toBeCloseTo(5.1 * .12, 5);      // the picture of a bird on his post
    for (let t = 4.02; t < 5.1; t += .02) expect(perch(t)).toBeLessThan(perch(t - .02) + 1e-9 + (t < 4.03 ? 2 : 0));
  });
  it('in the mist the shadow comes after the line and is gone soon', () => {
    expect(wings(0)).toBeNull();
    expect(wings(.4)).toBeNull();
    expect(wings(1.1)!.a).toBeGreaterThan(.5);
    expect(wings(2)).toBeNull();
    const k = Array.from({ length: 60 }, (_, i) => wings(.46 + i * .024)!.k);
    expect(Math.min(...k)).toBeLessThan(.55);          // two beats
    expect(k.filter((v, i) => i > 0 && i < 59 && v < k[i - 1] && v <= k[i + 1])).toHaveLength(2);
  });
  it('the shadow lies on a cell of a hero and on no other', () => {
    expect(amid([[6, 11], [16, 3]])).toEqual([6, 11]);
    expect(amid([[4, 4], [5, 4], [9, 9]])).toEqual([5, 4]);
    expect(amid([])).toBeNull();
    expect(amid(undefined)).toBeNull();
  });
  it('is drawn only while nobody sees him', () => {
    expect(told([], 1.1)).toHaveLength(1);
    expect(told([], 3)).toHaveLength(0);
    expect(told(['crow'], 1.1)).toHaveLength(0);
  });
});
