/** B5.3: the map tells the pace of its own large shows. The sunset of the wedding is drawn by the layer of the map, not by the one
 * of the large pictures: nobody counted its late frames, and a weak card was asked for sixty of them until the sun was down. */
import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../src/game/scene/witches/bank', async (real) => ({ ...(await real<object>()), openBank: async () => ({ images: {}, close() {} }), openFiles: async () => ({ images: {}, close() {} }) }));
vi.mock('../src/game/scene/witches/paint/fair', () => ({ fairPainter: () => ({ draw: () => ({ figures: [], things: [] }) }) }));
vi.stubGlobal('document', { createElement: () => ({ width: 0, height: 0, getContext: () => new Proxy({}, { get: () => () => undefined, set: () => true }) }) });
const { groundLayer } = await import('../src/game/scene/witches/ground'), { pace } = await import('../src/game/scene/witches/pace');

const look = { scene: { id: 'fair', map: 'sp.map.fair.n33', look: [] }, heroes: [], npcs: [], enemies: [], objects: [], exits: [] } as never;
async function fair(link = { over: false, solid: false }) {
  const l = groundLayer({ scene: 'fair', map: 'sp.map.fair.n33', surface: { w: 1568, h: 1120 }, audience: 'public', still: false } as never, link)!;
  l.state(look);
  await l.ready;
  let now = 1000, n = 0;
  const frames = (gaps: number[]) => { for (const g of gaps) l.frame({ now: now += g, dt: g }); return pace.fps; };
  const show = (id = 'sunset') => l.play({ play: `p${n}`, id: `b5.${n++}`, key: null, channel: 'dialogue', fx: 'sp.show', params: { show: id }, start: now }, null);
  return { l, frames, show };
}

describe('the pace of the map', () => {
  beforeEach(() => pace.reset());
  it('becomes even under a large show of its own when the frames of it come in bursts', async () => {
    const { l, frames, show } = await fair();
    frames(Array(30).fill(33.3));
    expect(show()).toBe(true);
    expect(frames(Array(5).fill([44.5, 16.7, 16.7]).flat())).toBe(34.6);
    expect(l.fps).toBe(34.6);
  });
  it('is not taken for slow while it only lives, thirty times a second', async () => {
    const { frames } = await fair();
    expect(frames(Array(200).fill(33.3))).toBe(60);
  });
  it('is not taken for slow because a show begins after a rest', async () => {
    const { frames, show } = await fair();
    for (let i = 0; i < 12; i++) { frames(Array(3).fill(33.3)); show('gate'); frames(Array(4).fill(16.7)); (frames as unknown as (g: number[]) => number)([2500]); }
    expect(pace.fps).toBe(60);
  });
  it('stays full on a card that keeps up', async () => {
    const { l, frames, show } = await fair();
    show();
    frames(Array(120).fill(16.7));
    expect(l.fps).toBe(60);
  });
});
