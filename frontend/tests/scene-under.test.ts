/** B5.4: from line to line of an ending the field is never seen through the change, however early the reader goes on. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MAP_IDS } from '../src/game/scene/witches/maps';

/** A canvas that keeps how much of it is covered: enough to see whether anything looks through. */
class Sheet {
  width = 1568; height = 1120; cover = 0; pen: Pen;
  constructor() { this.pen = new Pen(this); }
  getContext() { return this.pen; }
}
class Pen {
  globalAlpha = 1; globalCompositeOperation = 'source-over'; fillStyle = '';
  constructor(readonly canvas: Sheet) {}
  setTransform() {}
  clearRect() { this.canvas.cover = 0; }
  drawImage(i: Sheet) { this.canvas.cover = 1 - (1 - this.canvas.cover) * (1 - this.globalAlpha * i.cover); }
  fillRect() {}
}
const COMES = 1.2;                                         // the painting of a line comes up only then, as in the sixth ending
let sheets: Sheet[] = [];
vi.mock('../src/game/scene/witches/bank', async (own) => ({ ...await own<object>(), openBank: async () => ({ images: {}, close() {} }) }));
vi.mock('../src/game/scene/witches/slots', async (own) => ({ ...await own<object>(), DETAILS: [], hasSlot: () => false, openSlots: async () => ({ has: () => false, lay: () => false, close() {} }) }));
vi.mock('../src/game/scene/witches/engine/rooms', () => ({
  rooms9: (sheet: Sheet) => {
    let mark = '', known = false;
    return (e: { lineNo: number }, t: number, o: { lit(a: number): void }) => {
      const key = String(e.lineNo); known = mark === key; mark = key;
      const a = known ? Math.min(1, Math.max(0, (t - (e.lineNo ? 0 : COMES)) / .3)) : 0;      // the first drawing only learns
      sheet.cover = a; o.lit(a);
      return { state: {} };
    };
  },
}));
beforeEach(() => { sheets = []; vi.stubGlobal('document', { createElement: () => { const s = new Sheet(); sheets.push(s); return s; } }); vi.stubGlobal('createImageBitmap', async () => ({ close() {} })); });
afterEach(() => { vi.unstubAllGlobals(); });

const line = (n: number) => ({ play: `p${n}`, cues: [{ id: 'c', fx: 'sp.dawn', params: { show: 'fin6b', line: n } }], choice: false });
const state = (n: number) => ({ scene: { id: 'dawn', map: MAP_IDS.dawn, look: [] }, explored: [], npcs: [], enemies: [], heroes: [], stand: [[4, 4]], lines: [line(n)], asks: false }) as never;

/** Reads line 0 for `read` ms and every next one for `next`; `gap` frames pass before the windows agree on a beginning. Gives the cover of every frame from line 1 on. */
async function reading(read: number, next: number, gap: number): Promise<{ cover: number[]; hush: number[] }> {
  const { overLayer } = await import('../src/game/scene/witches/over');
  let coming = '';
  const link = { over: false, solid: false }, layer = overLayer({ map: MAP_IDS.dawn, audience: 'public', still: false, surface: { w: 1568, h: 1120 }, coming: (p: string) => p === coming } as never, link as never)!;
  layer.state(state(0));
  expect(layer.hush).toBe(1);                              // the paintings are not here yet: nobody stands in the dark
  await layer.ready;
  let now = 1000; const cover: number[] = [], hush: number[] = [];
  const frame = () => { const out = layer.frame({ now, dt: 16 } as never) as unknown as Sheet | null; cover.push(out ? out.cover : 0); hush.push(layer.hush ?? 0); now += 16; };
  layer.play({ ...line(0).cues[0], play: 'p0', start: now, delay: 0 } as never, state(0));
  for (let t = 0; t < read; t += 16) frame();
  cover.length = hush.length = 0;
  for (const n of [1, 2, 3]) {
    layer.stop!([`p${n}`]); coming = `p${n}`;
    for (let i = 0; i < gap; i++) frame();
    coming = '';
    layer.state(state(n));
    layer.play({ ...line(n).cues[0], play: `p${n}`, start: now, delay: 0 } as never, state(n - 1));
    for (let t = 0; t < next; t += 16) frame();
  }
  return { cover, hush };
}

describe('from line to line of an ending', () => {
  it.each([[32, 32, 0], [32, 32, 2], [32, 1400, 2], [600, 600, 2], [1300, 40, 1], [3000, 3000, 2], [3000, 3000, 0]])('read for %i ms, then %i ms, %i frames between the lines', async (read, next, gap) => {
    const { cover, hush } = await reading(read, next, gap);
    expect(Math.min(...cover)).toBeGreaterThan(.98);
    expect(Math.min(...hush)).toBeGreaterThan(.95);  // and under so much of a picture a twentieth of a token is nothing
  });
});

describe('the field of an ending comes up out of the dark', () => {
  it('and the tokens come up with it, not before it', async () => {
    const { overLayer } = await import('../src/game/scene/witches/over'), link = { over: false, solid: false, dark: 1 };
    const layer = overLayer({ map: MAP_IDS.dawn, audience: 'public', still: false, surface: { w: 1568, h: 1120 }, coming: () => false } as never, link)!;
    layer.state(state(0));
    await layer.ready;
    layer.frame({ now: 1000, dt: 16 } as never);
    expect(layer.hush).toBe(1);
    link.dark = .4;
    expect(layer.hush).toBeCloseTo(.4);
    link.dark = 0;
    expect(layer.hush).toBe(0);                              // the heroes stand on the road until the painting comes
    link.dark = 1;
    layer.state({ ...(state(0) as object), lines: [] } as never);
    expect(layer.hush).toBe(0);                              // without an ending it is as on every map
  });
});
