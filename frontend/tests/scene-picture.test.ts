/** B4.1: a scene handed over whole, in the holder of the layers. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { SceneAction, SceneInit, SceneState } from '../src/game/scene/api';
import { pictureLayer, type Moment, type Picture } from '../src/game/scene/picture';

beforeEach(() => vi.stubGlobal('document', { createElement: () => ({ width: 0, height: 0 }) }));
afterEach(() => vi.unstubAllGlobals());
const surface = { w: 300, h: 200, cell: 100, px: 1, cols: 3, rows: 2 };
const init = (scene = 'hill') => ({ scene, map: 'm', surface, audience: 'public', still: false, redraw() {}, renew() {} }) as SceneInit;
const look = (l: string[] = []) => ({ scene: { id: 'hill', look: l }, npcs: [{ id: 'hill.mom' }] }) as unknown as SceneState;
const act = (fx: string, start: number) => ({ play: 'a.1', key: 'k', channel: 'pause', id: 'd4', fx, params: { n: 7 }, start }) as SceneAction;
function hill(more: Partial<Picture<string>> = {}) {
  const seen: Moment[] = [], log = { loads: 0, painters: 0, gone: 0 };
  const p: Picture<string> = { scenes: ['hill'], load: async () => { log.loads++; return 'art'; }, lasts: (a) => (a.fx === 'hill.strike' ? 1000 : null),
    covers: (s) => ({ map: true, figures: s.npcs.map((n) => n.id) }), painter: () => { log.painters++; return { draw: (m) => { seen.push(m); }, dispose: () => { log.gone++; } }; }, ...more };
  return { make: pictureLayer(p), seen, log };
}

describe('a whole scene as a layer', () => {
  it('is only for its own scenes and loads once for all screens and openings', async () => {
    const { make, log } = hill();
    expect(make(init('mill'))).toBeNull();
    const [a, b] = [make(init())!, make(init())!];
    await Promise.all([a.ready, b.ready]);
    a.dispose();
    await make(init())!.ready;
    expect(log).toEqual({ loads: 1, painters: 3, gone: 1 });
  });

  it('gives every moment whole: the look, what is going on and how far, then rests', async () => {
    const { make, seen } = hill(), l = make(init())!;
    l.state(look(['struck6']));
    await l.ready;
    l.frame({ now: 5000, dt: 0 });
    expect([seen[0].going, l.moving(), l.fps, l.covers]).toEqual([[], false, 30, { map: true, figures: ['hill.mom'] }]);
    expect(l.play(act('hill.strike', 5000), null)).toBe(true);
    expect(l.play(act('no.such', 5000), null)).toBe(false);
    expect(l.moving()).toBe(true);
    l.frame({ now: 5250, dt: 16 });
    expect(seen[1].going.map((g) => [g.action.params.n, g.age, g.k])).toEqual([[7, 250, .25]]);
    l.frame({ now: 6000, dt: 16 });
    expect([seen[2].going, l.moving()]).toEqual([[], false]);
  });

  it('keeps what an effect led to until the look says it too, and rests meanwhile', async () => {
    // the guests fly away in one line of the story and leave the data two lines later: they must not come back between
    const here = (ids: string[]) => ({ scene: { id: 'hill', look: ['over'] }, npcs: ids.map((id) => ({ id })) }) as unknown as SceneState;
    const { make, seen } = hill({ keeps: (a, s) => a.fx === 'hill.strike' && s.npcs.length > 0 }), l = make(init())!;
    await l.ready;
    l.state(here(['hill.mom']));
    l.play(act('hill.strike', 1000), null);
    l.frame({ now: 1500, dt: 16 });
    expect([seen[0].going[0].k, l.moving()]).toEqual([.5, true]);
    l.frame({ now: 2100, dt: 16 });
    expect([seen[1].going.map((g) => g.k), l.moving()]).toEqual([[1], false]);
    l.frame({ now: 90_000, dt: 16 });
    expect(seen[2].going.map((g) => g.k)).toEqual([1]);
    l.state(here([]));
    l.frame({ now: 90_016, dt: 16 });
    expect(seen[3].going).toEqual([]);
    l.state(here(['hill.mom']));               // it is over for good
    l.frame({ now: 90_032, dt: 16 });
    expect(seen[4].going).toEqual([]);
  });

  it('hands the look from before the line to an action whose look has lost the one who leaves', async () => {
    const here = (ids: string[]) => ({ scene: { id: 'hill', look: ['over'] }, npcs: ids.map((id) => ({ id })) }) as unknown as SceneState;
    const { make, seen } = hill(), l = make(init())!, was = here(['hill.mom', 'hill.kat']);
    await l.ready;
    l.state(was);
    l.state(here(['hill.mom']));
    l.play(act('hill.strike', 1000), was);
    l.frame({ now: 1500, dt: 16 });
    expect([seen[0].state.npcs.map((x) => x.id), seen[0].going[0].before!.npcs.map((x) => x.id)]).toEqual([['hill.mom'], ['hill.mom', 'hill.kat']]);
  });

  it('may keep a raster of its own, or follow the map', async () => {
    const own = hill({ raster: { w: 1568, h: 1120 } }).make(init())!, free = hill().make(init())!;
    for (const l of [own, free]) { await l.ready; l.state(look()); l.resize({ ...surface, w: 600, h: 400 }); }
    const size = (l: typeof own) => { const c = l.frame({ now: 1, dt: 0 })!; return [c.width, c.height]; };
    expect([size(own), size(free)]).toEqual([[1568, 1120], [600, 400]]);
  });

  it('closed while loading it makes no painter; a failed loading is tried again at the next opening', async () => {
    let fail = true;
    const { make, log } = hill({ load: async () => { if (fail) throw new Error('no picture'); return 'art'; } });
    await expect(make(init())!.ready).rejects.toThrow('no picture');
    fail = false;
    const l = make(init())!;
    l.dispose();
    await l.ready;
    expect(log.painters).toBe(0);
    await make(init())!.ready;
    expect(log.painters).toBe(1);
  });
});
