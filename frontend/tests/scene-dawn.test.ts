/** B5: an ending whose people come with a hand-over brings its mill, its hands and its things too: the map lays none of its own over them. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { rooms9 } from '../src/game/scene/witches/engine/rooms';
import { settings9 } from '../src/game/scene/witches/engine/pose';

const laid: string[] = [];
/** A canvas that only remembers which pictures were laid on it. */
const pen = (): unknown => new Proxy({ canvas: { width: 1568, height: 1120 }, getTransform: () => ({ a: 1, b: 0, c: 0, d: 1, e: 0, f: 0 }), measureText: () => ({ width: 10 }), getImageData: () => ({ data: new Uint8ClampedArray(4) }) } as Record<string, unknown>, {
  get: (t, k: string) => t[k] ?? (k === 'drawImage' ? (i: { name?: string }) => { if (i?.name) laid.push(i.name); } : /^create/.test(k) ? () => ({ addColorStop() {}, setTransform() {} }) : () => undefined),
  set: (t, k: string, v) => { t[k] = v; return true; },
});
const sheet = () => ({ width: 1568, height: 1120, getContext: () => pen() });
const bank = new Proxy({}, { get: (_, name) => ({ name: String(name), width: 100, height: 100 }), has: () => true });
beforeEach(() => { laid.length = 0; vi.stubGlobal('document', { createElement: sheet }); });
afterEach(() => { vi.unstubAllGlobals(); });

const map = (card: string, line: number, cast?: () => unknown) => {
  const paint = rooms9(sheet() as unknown as HTMLCanvasElement, bank as never);
  laid.length = 0;
  paint({ card, v: 0, d: 10, id: card, lineNo: line } as never, 10, { ...settings9({ publicOnly: true, order: [], env: false, particles: false, sheet: 'ground' } as never), go: true, now: {}, who: () => true, T: 1, cast } as never);
  return laid.filter((n) => ['millDoor', 'grasp', 'turnedBack', 'bootFixed', 'cloth'].includes(n));
};

describe('the map of an ending', () => {
  it.each([['fin7', 2], ['fin8', 1], ['fin9', 1], ['fin9', 3], ['fin10', 0], ['fin10', 5]] as const)('%s, line %i: with the people of the hand-over nothing of the old map is drawn a second time', (card, line) => {
    expect(map(card, line).length).toBeGreaterThan(0);
    expect(map(card, line, () => ({ people: [] }))).toEqual([]);
  });
  it('a hand-over that has not come leaves the map its own mill', () => {
    expect(map('fin9', 1, () => null)).toContain('millDoor');
  });
});
