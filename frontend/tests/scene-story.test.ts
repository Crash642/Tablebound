/** B5: the holder of the pictures on the maps of «The Seventh Spoon»: a line and its picture leave together, a large picture
 * lies over the board, a map never shows another look while its own pictures are on their way. */
import { describe, expect, it, vi } from 'vitest';
import type { SceneFactory, SceneLayer, SceneState } from '../src/game/scene/api';
import { openPlays, sceneState } from '../src/game/scene/cues';
import { asked, sceneOn, setSceneOn, setStoryOn, storyOn } from '../src/game/scene/flag';
import { FrameLoop, SceneHost } from '../src/game/scene/host';
import type { Peers } from '../src/game/scene/peers';
import type { GameView, StageCue } from '../src/game/types';

class Canvas extends EventTarget { width = 10; height = 10; getContext(kind: string) { return kind === '2d' ? { clearRect() {}, drawImage() {} } : null; } }
function bench(factories: SceneFactory[], story = (map: string) => map === 'm', peers: Peers | null = null, lead = false) {
  let now = 1000, next: ((t: number) => void) | null = null, n = 0;
  const timers: { at: number; fn: () => void; id: number }[] = [], laid: string[] = [];
  const loop = new FrameLoop({ raf: (fn) => { next = fn; return ++n; }, caf: () => { next = null; }, now: () => now,
    later: (fn, ms) => { timers.push({ at: now + ms, fn, id: ++n }); return n; }, never: (id) => { const i = timers.findIndex((t) => t.id === id); if (i >= 0) timers.splice(i, 1); } });
  const step = (ms = 16) => { now += ms; for (const t of timers.splice(0)) { if (t.at <= now) t.fn(); else timers.push(t); } const f = next; next = null; f?.(now); };
  const host = new SceneHost({ audience: 'public', loop, story, peers, lead, canvas: () => new Canvas() as unknown as HTMLCanvasElement });
  host.use(factories);
  let order = '';
  const g = { save() {}, restore() {}, drawImage: () => laid.push(order) } as unknown as CanvasRenderingContext2D;
  host.mount(() => { laid.length = 0; for (const o of ['ground', 'air', 'over'] as const) { order = o; host.lay(o, g, { x: 0, y: 0, w: 30, h: 30 }); } });
  const show = (v: GameView, epoch = 0) => { host.surface(v.scene!.id, { w: 30, h: 30, cell: 10, px: 1, cols: 3, rows: 3 }); host.update(v, { heroes: true, epoch }); };
  return { host, show, step, run: (k: number, ms = 16) => { for (let i = 0; i < k; i++) step(ms); }, laid, now: () => now };
}
interface Log { states: SceneState[]; plays: string[]; stops: string[][]; at: number[]; on: boolean; gone: number }
function layer(more: Partial<SceneLayer> = {}): [SceneFactory, Log] {
  const log: Log = { states: [], plays: [], stops: [], at: [], on: false, gone: 0 };
  return [() => { const c = new Canvas(); return Object.defineProperties({ resize() {}, state: (s: SceneState) => { log.states.push(s); }, play: (a) => { log.plays.push(`${a.play}:${a.fx}`); log.at.push(a.start); log.on = true; return true; },
    stop: (open: string[]) => { log.stops.push(open); log.on = log.on && open.length > 0; }, frame: () => c as unknown as HTMLCanvasElement, moving: () => log.on, dispose: () => { log.gone++; } } as SceneLayer, Object.getOwnPropertyDescriptors(more)); }, log];
}
const cue = (fx: string, delay_ms = 0, id = 'b5.0'): StageCue => ({ id, fx, delay_ms, volume: 1 });
const view = (o: { play?: string; key?: string | null; cues?: StageCue[]; scene?: string; map?: string; entry?: string; look?: string[]; talk?: Record<string, unknown> | null; kind?: string; pending?: unknown; combat?: unknown } = {}) => ({
  id: 'p', scene: { id: o.scene ?? 'yard', map: o.map ?? 'm', grid: { cols: 3, rows: 3, cell_px: 48 }, explored: [], look: o.look ?? [], ambience: [] }, table: { entry: o.entry ?? 'e1' }, pending: o.pending ?? null, combat: o.combat ?? null,
  pause: o.play ? { kind: o.kind ?? 'narrative', key: o.key === undefined ? 'l' : o.key, play: o.play, cues: o.cues ?? [cue('x')] } : null, world: { dialogue: o.talk ?? null }, heroes: [], enemies: [], npcs: [], objects: [], exits: [] }) as unknown as GameView;

describe('«Next»', () => {
  it('takes the picture of the line away with the line, before the next frame', () => {
    const [f, log] = layer(), s = bench([f]);
    s.show(view());
    s.run(2);
    s.show(view({ play: 'a' }));
    s.run(3);
    expect(log.plays).toEqual(['a:x']);
    s.show(view());                                     // no frame between: the layer already knows
    expect([log.stops.at(-1), log.on]).toEqual([[], false]);
  });

  it('pressed before the picture is ready or within its delay: nothing of the line begins any more', () => {
    const [f, log] = layer({ ready: new Promise(() => undefined) }), s = bench([f]);
    s.show(view());
    s.show(view({ play: 'a' }));
    s.run(4);
    s.show(view({ play: 'b', cues: [cue('y')] }));
    s.run(4);
    expect(log.plays).toEqual([]);
    expect(s.host.report().missed).toEqual(['x']);
    const [q, late] = layer(), t = bench([q]);
    t.show(view());
    t.run(2);
    t.show(view({ play: 'a', cues: [cue('x'), cue('y', 500, 'b5.1')] }));
    t.run(3);
    t.show(view());
    t.run(60);
    expect(late.plays).toEqual(['a:x']);
  });

  it('a page turned, a repeated packet and `again` begin nothing; the same words told anew do, and a line may have no key', () => {
    const [f, log] = layer(), s = bench([f]);
    s.show(view());
    s.run(2);
    for (let i = 0; i < 4; i++) { s.show(view({ play: 'a', key: null })); s.run(2); }
    s.show(view({ play: 'b', key: null }));
    s.run(2);
    expect(log.plays).toEqual(['a:x', 'b:x']);
    expect(log.stops.at(-1)).toEqual(['b']);
  });

  it('all the effects of one telling begin at one moment, and two ways of one line do not double it', () => {
    const [f, log] = layer(), s = bench([f]), cues = [cue('hill.strike'), cue('sp.show', 0, 'b5.1')];
    s.show(view());
    s.run(2);
    s.show(view({ play: 'a', cues, talk: { play: 'a', key: 'l', cues, options: [] } }));
    s.run(3);
    expect(log.plays).toEqual(['a:hill.strike', 'a:sp.show']);
    expect(new Set(log.at).size).toBe(1);
  });
});

describe('a word of the teller before a talk', () => {
  const talk = { play: 't', key: 'k', cues: [cue('sp.show', 0, 'b5.t')], options: [] };
  it('the picture of the talk waits until the word has been read: the player does not see the talk before', () => {
    const [f, log] = layer(), s = bench([f]);
    s.show(view());
    s.run(2);
    s.show(view({ play: 'a', talk }));
    s.run(40);
    expect(log.plays).toEqual(['a:x']);
    expect(log.states.at(-1)!.lines!.map((l) => l.play)).toEqual(['a']);
    s.show(view({ talk }));
    s.run(3);
    expect(log.plays).toEqual(['a:x', 't:sp.show']);
    s.show(view({ talk }));
    s.run(3);
    expect(log.plays).toHaveLength(2);
  });

  it('opened with both, the page begins neither, and the talk not after the word either', () => {
    const [f, log] = layer(), s = bench([f]);
    s.show(view({ play: 'a', talk }));
    s.run(3);
    s.show(view({ talk }));
    s.run(3);
    expect(log.plays).toEqual([]);
  });

  it('on a map without pictures of its own both begin at once, as in B4', () => {
    const [f, log] = layer(), s = bench([f]);
    s.show(view({ map: 'other' }));
    s.run(2);
    s.show(view({ map: 'other', play: 'a', talk }));
    s.run(3);
    expect(log.plays).toEqual(['a:x', 't:sp.show']);
  });
});

describe('what the layers hear', () => {
  const talk = (more: Record<string, unknown>) => ({ play: 't', key: 'k', cues: [], options: [], ...more });
  it('which lines are open, whether an answer is chosen and whether the game waits for a deed', () => {
    const state = (v: GameView) => sceneState(v, true, 'public')!;
    expect(state(view({ play: 'a' }))).toMatchObject({ asks: false, lines: [{ play: 'a', channel: 'pause', choice: false, cues: [{ fx: 'x' }] }] });
    expect(state(view({ talk: talk({ options: [{ id: 'a' }, { id: 'b' }] }) })).lines![0].choice).toBe(true);
    expect(state(view({ talk: talk({ options: [{ id: 'a' }, { id: 'b', available: false }] }) })).lines![0].choice).toBe(false);
    for (const v of [view({ pending: {} }), view({ combat: true }), view({ play: 'a', kind: 'transition' }), view({ talk: talk({ awaiting_check: {} }) })]) expect(state(v).asks).toBe(true);
    expect(sceneState(view({ play: 'a' }), true)).not.toHaveProperty('lines');
    expect(openPlays(view({ play: 'a', talk: talk({}) }))).toEqual(['a', 't']);
  });

  it('nothing of it on a map without pictures of its own: there everything stays as in B4', () => {
    const [f, log] = layer(), s = bench([f]);
    s.show(view({ map: 'other' }));
    s.run(2);
    s.show(view({ map: 'other', play: 'a' }));
    s.run(2);
    s.show(view({ map: 'other' }));
    expect(log.stops).toEqual([]);
    expect(log.states.every((x) => !('lines' in x))).toBe(true);
  });
});

describe('a picture over the board', () => {
  it('is laid after the ground and the air, and the tokens step back as much as it stands', () => {
    let hush = 0;
    const [a] = layer({ order: 'over', get hush() { return hush; } } as Partial<SceneLayer>), [b] = layer({ order: 'ground' }), [c] = layer(), s = bench([a, b, c]);
    s.show(view());
    s.run(2);
    expect(s.laid).toEqual(['ground', 'air', 'over']);
    expect(s.host.bare()).toBe(1);
    hush = .7;
    expect(s.host.bare()).toBeCloseTo(.3);
  });

  it('the tokens step back in the very frame the picture closes the field, and the picture is asked for once', () => {
    // a line read away early: the next frame of the picture stands whole at once, and the board lays its tokens before it
    let hush = 0, asked = 0, whole = false;
    const c = new Canvas() as unknown as HTMLCanvasElement, seen: number[] = [], frames: number[] = [];
    const [a, log] = layer({ order: 'over', get hush() { return hush; }, frame: () => { asked++; if (whole) hush = 1; return c; } } as Partial<SceneLayer>), [b] = layer({ order: 'ground' }), s = bench([a, b]);
    const g = { save() {}, restore() {}, drawImage() {} } as unknown as CanvasRenderingContext2D, at = { x: 0, y: 0, w: 30, h: 30 };
    s.host.mount(() => { asked = 0; s.host.lay('ground', g, at); seen.push(s.host.bare()); s.host.lay('air', g, at); s.host.lay('over', g, at); frames.push(asked); });
    s.show(view());
    s.run(2);
    log.on = true;
    s.show(view({ play: 'a' }));
    s.run(3);
    whole = true;
    const before = seen.length;
    s.run(1);
    expect(seen.slice(before)).toEqual([0]);
    expect(frames.every((n) => n <= 1)).toBe(true);
    expect(frames.at(-1)).toBe(1);
  });
});

describe('a map with pictures of its own', () => {
  it('keeps the board still until they are here, but never for ever', async () => {
    let come = () => undefined as void;
    const [f] = layer({ order: 'ground', ready: new Promise<void>((ok) => { come = ok; }) }), s = bench([f]);
    s.show(view());
    s.run(1);
    expect(s.host.covers().wait).toBe(true);
    come();
    await Promise.resolve();
    await Promise.resolve();
    s.run(2);
    expect(s.host.covers().wait).toBeFalsy();
    const [g] = layer({ order: 'ground', ready: new Promise(() => undefined) }), t = bench([g]);
    t.show(view());
    t.run(1);
    expect(t.host.covers().wait).toBe(true);
    t.run(6, 1500);
    expect(t.host.covers().wait).toBeFalsy();
  });

  it('left while a story is told: the old pictures are closed and nothing of them begins on the new map', () => {
    const [f, log] = layer(), s = bench([f]);
    s.show(view());
    s.run(2);
    s.show(view({ play: 'a', cues: [cue('x'), cue('y', 400, 'b5.1')] }));
    s.run(2);
    s.show(view({ scene: 'hill', entry: 'e2' }));
    s.run(60);
    expect([log.plays, log.gone]).toEqual([['a:x'], 1]);
  });

  it('a saved game opened upon a line shows its look and begins nothing', () => {
    const [f, log] = layer(), s = bench([f]);
    s.show(view({ play: 'a' }));
    s.run(5);
    expect([log.plays, log.states.length > 0]).toEqual([[], true]);
    s.show(view({ play: 'a' }), 1);                     // the log went back: loaded once more upon the same line
    s.run(5);
    expect(log.plays).toEqual([]);
  });
});

describe('the switch in the address', () => {
  it('is on by itself where the server has a stage, and the word of the address goes first', () => {
    const kept = new Map<string, string>();
    vi.stubGlobal('localStorage', { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v) });
    vi.stubGlobal('window', { dispatchEvent: () => true });
    expect([sceneOn(), storyOn(), sceneOn(true), storyOn(true)]).toEqual([false, false, true, true]);
    setStoryOn(false);
    expect([sceneOn(true), storyOn(true)]).toEqual([true, false]);
    setSceneOn(false);
    expect([sceneOn(true), storyOn(true)]).toEqual([false, false]);
    setStoryOn(true);
    expect([sceneOn(), storyOn()]).toEqual([true, true]);
    vi.unstubAllGlobals();
  });
  it('is read by its name and leaves the rest of the address alone', () => {
    const at = 'http://127.0.0.1:1/game?playthrough=7&b4=1&b5=0#x';
    expect(asked(at, 'b5')).toEqual({ on: false, rest: '/game?playthrough=7&b4=1#x' });
    expect(asked(at).on).toBe(true);
    expect(asked('http://127.0.0.1:1/game', 'b5').on).toBeNull();
  });
});

describe('two windows of one computer', () => {
  /** the other window, as this one hears it */
  const other = (near = true) => { let fn: (name: string, at: number) => void = () => undefined; const told: [string, number][] = []; return { told, say: (name: string, at: number) => fn(name, at), near, tell: (name: string, at: number) => { told.push([name, at]); }, hear: (f: typeof fn) => { fn = f; }, close() {}, beat() {}, beats() {} }; };

  it('begin a telling together: the one that is late enters it where the first one is, delays and all', () => {
    const [f, log] = layer(), o = other(), s = bench([f], undefined, o);
    s.show(view());
    s.run(3);
    const at = s.now() - 50;
    o.say('p/a', at);                                   // the word has come before the packet was taken in
    s.show(view({ play: 'a', cues: [cue('x'), cue('y', 300, 'b5.1')] }));
    s.run(30);
    expect([log.plays, log.at]).toEqual([['a:x', 'a:y'], [at, at + 300]]);
    expect(o.told).toEqual([]);
    s.show(view({ play: 'b' }));                        // the word comes while the packet is being taken in
    const mine = s.now();
    o.say('p/b', mine - 40);
    s.run(4);
    expect(log.at.at(-1)).toBe(mine - 40);
    expect(o.told).toEqual([['p/b', mine]]);
  });

  it('a window that opened its pictures much later tells the story from the beginning; a later word moves nothing', () => {
    const [f, log] = layer(), o = other(), s = bench([f], undefined, o);
    s.show(view());
    s.run(3);
    o.say('p/a', s.now() - 900);
    s.show(view({ play: 'a' }));
    const at = s.now();
    o.say('p/a', at + 20);
    s.run(4);
    expect(log.at).toEqual([at]);
    o.say('p/a', at - 10);
    s.run(4);
    expect([log.plays, log.at]).toEqual([['a:x'], [at]]);
  });

  it('the new look does not come a frame before the gesture that brings it', () => {
    const [f, log] = layer(), s = bench([f], undefined, other());
    s.show(view({ look: ['struck6'] }));
    s.run(3);
    s.show(view({ look: ['struck7'], play: 'a' }));
    for (let i = 0; i < 4; i++) {
      s.step();
      expect(log.states.at(-1)!.scene.look).toEqual([log.plays.length ? 'struck7' : 'struck6']);
    }
    expect(log.plays).toEqual(['a:x']);
  });
});

describe('two windows of one weak card', () => {
  const pair = (): [Peers, Peers] => {
    const beats: ((at: number) => void)[] = [];
    const one = (k: number): Peers => ({ near: true, tell() {}, hear() {}, close() {}, beat: (at) => beats[1 - k]?.(at), beats: (fn) => { beats[k] = fn; } });
    return [one(0), one(1)];
  };
  /** the refreshes of a 180 Hz screen in which each window has laid its board */
  const play = (more: Partial<SceneLayer>, hz = 180, still = 0) => {
    const [a, b] = pair(), moving = { moving: () => true }, [f] = layer({ ...more, ...moving }), [q] = layer({ ...more, ...moving });
    const table = bench([f], undefined, a, true), game = bench([q], undefined, b), at: [number[], number[]] = [[], []];
    table.show(view());
    game.show(view());
    for (let i = 0; i < 2 * hz; i++) {
      const was = [table.host.report().paints, game.host.report().paints];
      if (!still || i < still) table.step(1000 / hz);
      game.step(1000 / hz);
      if (table.host.report().paints > was[0]) at[0].push(i);
      if (game.host.report().paints > was[1]) at[1].push(i);
    }
    return at;
  };
  const weak = { fps: 34.6, least: 1000 / 34.6 };

  it.each([60, 144, 180])('lay their frames in turn and not both at once, %i Hz', (hz) => {
    const [table, game] = play(weak, hz), late = game.filter((i) => i > hz / 2);
    const apart = late.map((i) => Math.min(...table.map((t) => Math.abs(t - i))) * 1000 / hz);
    expect(Math.min(...apart)).toBeGreaterThan(9);
    const gaps = late.slice(1).map((i, k) => (i - late[k]) * 1000 / hz);
    expect(Math.max(...gaps)).toBeLessThan(36);                                             // as often as before
    const own = table.slice(1).map((i, k) => (i - table[k]) * 1000 / hz);
    expect(Math.max(...own.slice(2))).toBeLessThan(36);                                     // the table waits for nobody
  });

  it('a strong card lays both at once, as ever', () => {
    const [table, game] = play({ fps: 60 });
    expect(game).toEqual(table);
  });

  it('a table that is closed is waited for no more', () => {
    const [, game] = play(weak, 180, 90), late = game.filter((i) => i > 150), gaps = late.slice(1).map((i, k) => (i - late[k]) * 1000 / 180);
    expect(late.length).toBeGreaterThan(30);
    expect(Math.max(...gaps)).toBeLessThan(36);
  });
});
