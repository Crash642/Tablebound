/** B4: the holder of the layers of one screen. The clock, the frames and the canvases are the test's own. */
import { describe, expect, it, vi } from 'vitest';
import type { SceneFactory, SceneInit, SceneLayer, SceneState } from '../src/game/scene/api';
import { FrameLoop, SceneHost } from '../src/game/scene/host';
import type { GameView, StageCue } from '../src/game/types';

class Canvas extends EventTarget { width = 10; height = 10; lost = false;
  getContext(kind: string) { return kind === '2d' ? { clearRect() {}, drawImage() {} } : kind === 'webgl2' ? { isContextLost: () => this.lost, getExtension: () => ({ loseContext: () => { this.lost = true; } }) } : null; } }
function bench() {
  let now = 1000, next: ((t: number) => void) | null = null, asked = 0;
  const timers: { at: number; fn: () => void; id: number }[] = [];
  const loop = new FrameLoop({ raf: (fn) => { next = fn; return ++asked; }, caf: () => { next = null; }, now: () => now,
    later: (fn, ms) => { timers.push({ at: now + ms, fn, id: timers.length + 1 }); return timers.length; }, never: (id) => { const i = timers.findIndex((t) => t.id === id); if (i >= 0) timers[i].fn = () => undefined; } });
  const step = (ms = 16) => { now += ms; for (const t of timers.splice(0).sort((a, b) => a.at - b.at)) { if (t.at <= now) t.fn(); else timers.push(t); } const f = next; next = null; f?.(now); return !!f; };
  return { loop, step, run: (n: number, ms = 16) => { let k = 0; for (let i = 0; i < n; i++) if (step(ms)) k++; return k; }, waiting: () => next !== null, asked: () => asked, now: () => now };
}
interface Log { made: SceneInit[]; states: SceneState[]; plays: string[]; frames: number[]; gone: number; canvas: Canvas[]; moving: boolean; broken: string; knows: boolean; redraw?: () => void }
function layer(more: Partial<SceneLayer> = {}): [SceneFactory, Log] {
  const log: Log = { made: [], states: [], plays: [], frames: [], gone: 0, canvas: [], moving: false, broken: '', knows: true };
  const may = (what: string) => { if (log.broken === what) throw new Error('broken ' + what); };
  return [(init) => { may('open'); log.made.push(init); log.redraw = init.redraw; const c = new Canvas(); log.canvas.push(c);
    return Object.defineProperties({ resize: () => may('resize'), state: (s: SceneState) => { may('state'); log.states.push(s); }, play: (a) => { may('play'); log.plays.push(`${a.play}@${Math.round(a.start)}`); return log.knows; },
      frame: ({ now }) => { may('frame'); log.frames.push(now); return c as unknown as HTMLCanvasElement; }, moving: () => log.moving, dispose: () => { log.gone++; may('dispose'); } } as SceneLayer, Object.getOwnPropertyDescriptors(more)); }, log];
}
const surface = { w: 30, h: 30, cell: 10, px: 1, cols: 3, rows: 3 };
const cue = (fx: string, delay_ms = 0): StageCue => ({ id: 'a', fx, delay_ms, volume: 1 });
const view = (o: { play?: string; cues?: StageCue[]; scene?: string; entry?: string; look?: string[]; ambience?: string[] } = {}) => ({
  id: 'p', scene: { id: o.scene ?? 'yard', map: 'm', grid: { cols: 3, rows: 3, cell_px: 48 }, explored: [], look: o.look ?? [], ambience: o.ambience ?? [] }, table: { entry: o.entry ?? 'e1' },
  pause: o.play ? { kind: 'narrative', key: 'l', play: o.play, cues: o.cues ?? [cue('x')] } : null, world: { dialogue: null }, heroes: [], enemies: [], npcs: [], objects: [], exits: [] }) as unknown as GameView;
function screen(factories: SceneFactory[], opts: { still?: boolean; audience?: 'public' | 'gm'; late?: boolean } = {}) {
  const b = bench(), laid: string[] = [], g = { save() {}, restore() {}, drawImage: (c: unknown) => laid.push(String(factoriesOf(c))), globalCompositeOperation: '' } as unknown as CanvasRenderingContext2D;
  const factoriesOf = (c: unknown) => (c as Canvas).width;
  const host = new SceneHost({ audience: opts.audience ?? 'public', loop: b.loop, still: !!opts.still, canvas: () => new Canvas() as unknown as HTMLCanvasElement });
  if (!opts.late) host.use(factories);
  let paints = 0;
  const off = host.mount(() => { paints++; host.lay('ground', g, { x: 0, y: 0, w: 30, h: 30 }); host.lay('air', g, { x: 0, y: 0, w: 30, h: 30 }); });
  const show = (v: GameView, o: { hold?: boolean; epoch?: number } = {}) => { host.surface(v.scene!.id, surface); host.update(v, { heroes: true, ...o }); };
  return { ...b, host, show, off, paints: () => paints, laid };
}

describe('the frames', () => {
  it('a picture that stands is drawn once for every change and never by itself', () => {
    const [f, log] = layer(), s = screen([f]);
    s.show(view());
    s.run(50);
    expect([s.paints(), log.frames.length, s.waiting()]).toEqual([1, 1, false]);
    s.show(view({ look: ['drained'] }));
    s.run(50);
    expect([s.paints(), s.waiting()]).toEqual([2, false]);
    log.redraw!();
    s.run(5);
    expect([s.paints(), s.waiting()]).toEqual([3, false]);
  });

  it('a moving one goes on without any news of the server, one loop for all the screens of the page', () => {
    const [f, log] = layer(), s = screen([f]);
    log.moving = true;
    s.show(view());
    expect(s.run(60)).toBe(60);
    expect(log.frames.length).toBe(60);
    const before = s.asked();
    s.show(view());
    s.show(view());
    s.host.redraw();
    s.run(10);
    expect(s.asked() - before).toBe(10);               // asked for once a frame, however many news came
  });

  it('a layer that needs less gets less, and the board is not laid again between its frames', () => {
    const [f, log] = layer({ fps: 30 }), s = screen([f]);
    log.moving = true;
    s.show(view());
    s.run(60, 1000 / 60);
    expect(log.frames.length).toBeGreaterThanOrEqual(29);
    expect(log.frames.length).toBeLessThanOrEqual(31);
    expect(s.paints()).toBe(log.frames.length);
  });

  it('on a weak card news that come one after another wait for the next frame it can keep up with, and none is lost', () => {
    const [f, log] = layer({ fps: 34.6, least: 1000 / 34.6 }), s = screen([f]);
    log.moving = true;
    s.show(view());
    s.run(30, 1000 / 180);
    const before = s.paints();
    // an answer is pressed: the look, the figures, the marks and the words come within a few refreshes of a fast screen
    for (let i = 0; i < 6; i++) { s.host.redraw(); s.run(1, 1000 / 180); }
    expect(s.paints() - before).toBeLessThanOrEqual(2);
    s.show(view({ look: ['drained'] }));
    s.run(5, 1000 / 180);
    expect(log.states.at(-1)!.scene.look).toEqual(['drained']);
    const asked = log.frames.length;
    s.run(180, 1000 / 180);
    expect(s.paints()).toBeGreaterThan(before + 30);
    expect(log.frames.length).toBeGreaterThan(asked + 30);
  });

  it.each([[180, true], [180, false], [60, true], [60, false], [75, true]])('B5.4: at %i Hz (a weak card: %s) no frame is begun right before a blow, and the first refresh after it shows it, however the frames had fallen', (hz, weak) => {
    const pace = weak ? { fps: 34.6, least: 1000 / 34.6 } : { fps: 60 };
    for (let off = 0; off < 34; off += 3) {
      const at = 1300 + off, [f, log] = layer({ ...pace, beats: [at] }), s = screen([f]);
      log.moving = true;
      s.show(view());
      s.run(Math.round(.6 * hz), 1000 / hz);
      const first = log.frames.find((t) => t >= at)!, last = log.frames.filter((t) => t < at).at(-1)!;
      expect(first - at).toBeLessThanOrEqual(1000 / hz + .01);
      expect(at - last).toBeGreaterThanOrEqual(weak ? 28.8 : 14.9);
      expect(first - last).toBeLessThanOrEqual((weak ? 45 : 26) + 2000 / hz);      // the rest before a blow is short: 56 ms at 180 Hz, 78 at most at 60
      expect(s.host.aims(at)).toBe(true);
      expect(s.host.aims(at + 40)).toBe(false);
      const after = log.frames.filter((t) => t > first && t < first + 300);
      expect(after.length).toBeGreaterThan(weak ? 6 : 12);
    }
  });

  it('the first news after a rest is shown at once on a weak card too, and everywhere else always', () => {
    const [weak] = layer({ least: 1000 / 34.6 }), a = screen([weak]);
    a.show(view());
    a.run(10);
    a.host.redraw();
    a.run(1, 1000 / 180);
    expect(a.paints()).toBe(2);
    const [f, log] = layer({ fps: 60 }), s = screen([f]);
    log.moving = true;
    s.show(view());
    s.run(10);
    const before = s.paints();
    for (let i = 0; i < 6; i++) { s.host.redraw(); s.run(1, 1000 / 180); }
    expect(s.paints() - before).toBe(6);
  });

  it('the grounds go before the airs', () => {
    const [a, la] = layer(), [b, lb] = layer({ order: 'ground' }), s = screen([a, b]);
    s.show(view());
    la.canvas[0].width = 1;
    lb.canvas[0].width = 2;
    s.run(1);
    expect(s.laid).toEqual(['2', '1']);
  });

  it('less motion was asked for: the look and no frames by themselves, no actions', () => {
    const [f, log] = layer(), s = screen([f], { still: true });
    log.moving = true;
    s.show(view());
    s.show(view({ play: 'a.1' }));
    s.run(30);
    expect([log.plays, s.waiting(), log.made[0].still]).toEqual([[], false, true]);
    expect(log.frames.length).toBeLessThanOrEqual(2);
  });
});

describe('the actions', () => {
  it('come after the look they belong to, once, at their own hour', () => {
    const [f, log] = layer(), s = screen([f]);
    s.show(view());
    s.run(2);
    const v = view({ play: 'a.1', cues: [cue('x'), { ...cue('y', 300), id: 'b' }], look: ['struck3'] }), t0 = s.now();
    s.show(v);
    s.show(v);
    expect(log.states.at(-1)!.scene.look).toEqual(['struck3']);
    s.run(3);
    expect(log.plays).toEqual([`a.1@${t0}`]);
    s.run(30);
    expect(log.plays).toEqual([`a.1@${t0}`, `a.1@${t0 + 300}`]);
    expect(s.host.report().fired.map((x) => [x.fx, x.n])).toEqual([['x', 1], ['y', 1]]);
  });

  it('wait for the dice on the table and are not lost behind them', () => {
    const [f, log] = layer(), s = screen([f]);
    s.show(view());
    s.show(view({ play: 'a.1' }), { hold: true });
    s.show(view({ play: 'a.2' }), { hold: true });
    s.run(20);
    expect(log.plays).toEqual([]);
    const t = s.now();
    s.show(view({ play: 'a.2' }));
    s.run(3);
    expect(log.plays).toEqual([`a.1@${t}`, `a.2@${t}`]);
  });

  it('what happened while the layers were still being loaded begins with them, and the map opens once', () => {
    const [f, log] = layer(), s = screen([f], { late: true });
    s.show(view());
    s.show(view({ play: 'a.1' }));
    s.run(3);
    expect([log.plays, s.paints()]).toEqual([[], 1]);
    s.host.use([f]);
    s.run(3);
    s.show(view({ play: 'a.1' }));
    s.run(3);
    expect([log.plays.length, log.made.length, s.host.report().opened, s.host.report().fired.map((x) => x.n)]).toEqual([1, 1, 1, [1]]);
  });

  it('however long the layers were coming, the action begins with them, and its parts keep their distances', () => {
    const [f, log] = layer(), s = screen([f], { late: true });
    s.show(view());
    s.show(view({ play: 'a.1', cues: [cue('x'), { ...cue('y', 500), id: 'b' }] }));
    s.run(200);                                        // 3.2 s
    s.host.use([f]);
    s.run(1);
    expect([log.frames.length, log.plays]).toEqual([1, []]);   // the first picture may be a long work: the clock starts after it
    s.step(700);
    const t = s.now();
    expect(log.plays).toEqual([`a.1@${t}`]);
    s.run(40);
    expect(log.plays).toEqual([`a.1@${t}`, `a.1@${t + 500}`]);
    expect(s.host.report().fired.map((x) => x.n)).toEqual([1, 1]);
  });

  it('a telling that was over before the layers came is not told late', () => {
    const [f, log] = layer(), s = screen([f], { late: true });
    s.show(view());
    s.show(view({ play: 'a.1' }));
    s.run(30);
    s.show(view({ play: 'a.2', look: ['struck3'] }));
    s.run(30);
    s.host.use([f]);
    s.run(5);
    expect(log.plays.map((x) => x.split('@')[0])).toEqual(['a.2']);
    expect([log.states.at(-1)!.scene.look, s.host.report().missed]).toEqual([['struck3'], ['x']]);
  });

  it('the log went back: the pictures are opened anew though the map and the entry are the same', () => {
    const [f, log] = layer(), s = screen([f]);
    s.show(view());
    s.show(view({ play: 'a.1', cues: [cue('x'), { ...cue('late', 500), id: 'b' }] }));
    s.run(4);
    expect(log.plays.length).toBe(1);
    s.show(view({ look: ['before'] }), { epoch: 1 });
    expect([log.gone, log.made.length, log.states.at(-1)!.scene.look]).toEqual([1, 2, ['before']]);
    s.run(80);
    expect(log.plays.length).toBe(1);
    s.show(view({ play: 'a.2' }), { epoch: 1 });
    s.run(3);
    expect([log.plays.length, log.made.length]).toEqual([2, 2]);
  });

  it('the log went back while the layers were coming: what waited for them is gone', () => {
    const [f, log] = layer(), s = screen([f], { late: true });
    s.show(view());
    s.show(view({ play: 'a.1' }));
    s.show(view({ play: 'a.1' }), { epoch: 1 });
    s.host.use([f]);
    s.run(80);
    expect(log.plays).toEqual([]);
  });

  it('another map ends the old picture, what is going on it and what was still to come', () => {
    const [f, log] = layer(), s = screen([f]);
    s.show(view());
    s.show(view({ play: 'a.1', cues: [cue('late', 500)] }));
    s.run(3);
    s.show(view({ scene: 'mill', entry: 'e2' }));
    expect([log.gone, log.made.map((i) => i.scene)]).toEqual([1, ['yard', 'mill']]);
    s.run(60);
    expect(log.plays).toEqual([]);
  });

  it('a loaded game opens the picture anew: the look is there, nothing is played', () => {
    const [f, log] = layer(), s = screen([f]);
    s.show(view({ play: 'a.1' }));
    s.show(view({ play: 'a.1', entry: 'e2', look: ['wheel'] }));
    s.run(20);
    expect([log.plays, log.made.length, log.gone, log.states.at(-1)!.scene.look]).toEqual([[], 2, 1, ['wheel']]);
  });

  it('ten maps leave one picture and no canvas of the nine', () => {
    const [f, log] = layer(), s = screen([f]);
    log.moving = true;
    for (let i = 0; i < 10; i++) { s.show(view({ scene: i % 2 ? 'mill' : 'yard', entry: 'e' + i })); s.run(3); }
    expect([log.made.length, log.gone, log.canvas.filter((c) => !c.lost).length]).toEqual([10, 9, 1]);
    const before = s.asked();
    s.run(10);
    expect(s.asked() - before).toBe(10);
    s.host.dispose();
    s.run(5);
    expect([log.gone, s.waiting(), log.canvas.every((c) => c.lost)]).toEqual([10, false, true]);
  });
});

describe('the look a telling brought', () => {
  /** every shown picture: the look the layer had, and whether an action of it was going on */
  const watch = (more: Partial<SceneLayer> = {}) => {
    const seen: string[] = [], befores: (string | null)[] = []; let look = '', on = '';
    const make: SceneFactory = () => { const c = new Canvas(); return { ...more, resize() {}, state: (s) => { look = s.scene.look.join() || '-'; }, play: (a, before) => { on = a.play; befores.push(before ? before.scene.look.join() || '-' : null); return true; },
      frame: () => { seen.push(look + (on ? `+${on}` : '')); return c as unknown as HTMLCanvasElement; }, moving: () => true, dispose() {} } as SceneLayer; };
    return { make, seen, befores, order: () => seen.filter((x, i) => x !== seen[i - 1]) };
  };
  const six = view({ look: ['six'] }), seven = (more: Partial<StageCue> = {}) => view({ look: ['seven'], play: 'a.1', cues: [{ ...cue('x'), ...more }] });
  const settle = async () => { for (let i = 0; i < 5; i++) await Promise.resolve(); };

  for (const ms of [0, 320, 700, 1040, 1200]) for (const beat of [1000 / 60, 1000 / 30]) it(`${ms} ms of loading, a frame every ${beat.toFixed(0)} ms: six, then the blow, and never seven before it`, async () => {
    let come!: () => void;
    const ready = new Promise<void>((r) => { come = r; }), w = watch({ ready }), s = screen([w.make]);
    s.show(six);
    s.run(2, beat);
    s.show(seven());
    s.run(Math.round(ms / beat), beat);
    come();
    await settle();
    s.run(30, beat);
    expect([w.order(), w.befores]).toEqual([['six', 'seven+a.1'], ['six']]);
    expect(w.seen[0]).toBe('six');                     // the first picture of all
  });

  it('the layers themselves come after the telling: they are opened with the look from before it', () => {
    const w = watch(), s = screen([], { late: true });
    s.show(six);
    s.show(seven());
    s.run(20);
    s.host.use([w.make]);
    s.run(10);
    expect(w.order()).toEqual(['six', 'seven+a.1']);
  });

  it('a layer that is ready shows the blow with the first new picture, whatever the beat of the screen', () => {
    const w = watch(), s = screen([w.make]);
    s.show(six);
    s.run(3);
    s.show(seven());
    s.show(seven());
    s.run(5);
    expect(w.order()).toEqual(['six', 'seven+a.1']);
  });

  it('a delay and the dice hold it back in the same way, and other news of the view do not let it out', () => {
    for (const how of ['delay', 'dice']) {
      const w = watch(), s = screen([w.make]), v = seven(how === 'delay' ? { delay_ms: 400 } : {});
      s.show(six);
      s.run(3);
      s.show(v, { hold: how === 'dice' });
      s.run(10);
      s.show({ ...v, exits: [{ point: 'p', x: 1, y: 1, condition_met: true }] } as unknown as GameView, { hold: how === 'dice' });
      s.run(10);
      expect(w.order()).toEqual(['six']);
      s.show(v);
      s.run(20);
      expect(w.order()).toEqual(['six', 'seven+a.1']);
    }
  });

  it('a telling that was over before the layers came leaves its look at once', () => {
    const w = watch(), s = screen([], { late: true });
    s.show(six);
    s.show(seven());
    s.show(view({ look: ['seven'], play: 'a.2', cues: [] }));
    s.host.use([w.make]);
    s.run(10);
    expect([w.order(), w.befores]).toEqual([['seven'], []]);
  });

  it('a game opened or loaded upon the result shows the result, and a new entry forgets the old look', () => {
    const w = watch(), s = screen([w.make]);
    s.show(seven());
    s.run(10);
    expect([w.order(), w.befores]).toEqual([['seven'], []]);
    s.show(view({ look: ['two'], play: 'a.9', entry: 'e2' }));
    s.run(10);
    expect([w.order(), w.befores]).toEqual([['seven', 'two'], []]);
    s.show(view({ look: ['three'], play: 'b.1', entry: 'e2' }));
    s.run(10);
    expect(w.befores).toEqual(['two']);
  });
});

describe('a layer that has to load its pictures', () => {
  const settle = async () => { for (let i = 0; i < 5; i++) await Promise.resolve(); };
  const slow = (more: Partial<SceneLayer> = {}) => { let come!: () => void, fail!: (e: Error) => void; const ready = new Promise<void>((a, b) => { come = a; fail = b; }); const [f, log] = layer({ ready, ...more }); return { f, log, come, fail }; };

  it('is told the look but asked for nothing until it is ready, and the action waits for it', async () => {
    const { f, log, come } = slow({ covers: { map: true, figures: ['mom'] } }), [quick, lq] = layer(), s = screen([quick, f]);
    log.moving = true;
    s.show(view());
    s.show(view({ play: 'a.1', cues: [cue('x', 100)] }));
    s.run(150);
    expect([log.states.length > 0, log.frames.length, log.plays, lq.plays, s.host.covers().map, s.waiting()]).toEqual([true, 0, [], [], false, false]);
    expect(s.host.report().loading).toBe(1);
    come();
    await settle();
    expect(s.host.covers()).toEqual({ map: true, figures: ['mom'] });
    s.run(1);
    const t = s.now() + 16 + 100;
    s.run(20);
    expect([log.plays, lq.plays, s.host.report().loading]).toEqual([[`a.1@${t}`], [`a.1@${t}`], 0]);
  });

  it('that cannot be loaded goes alone, and the action goes on with the others', async () => {
    const { f, log, fail } = slow({ covers: { map: true } }), [quick, lq] = layer(), s = screen([f, quick]);
    s.show(view());
    s.show(view({ play: 'a.1' }));
    s.run(5);
    fail(new Error('no picture'));
    await settle();
    s.run(5);
    expect([log.gone, lq.plays.length, s.host.report().layers, s.host.covers().map]).toEqual([1, 1, 1, false]);
    expect(s.host.report().broken).toEqual(['0:ready: no picture']);
  });

  it('is not waited for for ever, and still comes in when it is ready', async () => {
    const { f, log, come } = slow(), [quick, lq] = layer(), s = screen([f, quick]);
    s.show(view());
    s.show(view({ play: 'a.1' }));
    s.run(900);                                        // 14.4 s
    expect(lq.plays).toEqual([]);
    s.run(60);
    expect([lq.plays.length, log.plays]).toEqual([1, []]);
    come();
    await settle();
    s.run(3);
    expect(log.frames.length).toBe(1);
  });

  it('that comes when its map is gone changes nothing', async () => {
    const { f, log, come } = slow(), s = screen([f]);
    s.show(view());
    s.host.dispose();
    come();
    await settle();
    expect([log.gone, log.frames.length, s.waiting()]).toEqual([1, 0, false]);
  });

  it('may ask to be made anew (a graphics context of its own was lost): the present look, no second action', () => {
    const [f, log] = layer(), s = screen([f]);
    s.show(view());
    s.show(view({ play: 'a.1', look: ['struck3'] }));
    s.run(3);
    log.made[0].renew();
    s.run(3);
    expect([log.made.length, log.gone, log.plays.length, log.states.at(-1)!.scene.look]).toEqual([2, 1, 1, ['struck3']]);
    log.made[0].renew();                               // the old one has nothing to say any more
    expect(log.made.length).toBe(2);
  });
});

describe('what breaks', () => {
  for (const what of ['open', 'state', 'play', 'frame', 'resize', 'dispose']) {
    it(`a layer broken in «${what}» goes alone, the other one and the board stay`, () => {
      const [bad, lb] = layer(), [good, lg] = layer(), s = screen([bad, good]);
      lb.broken = what === 'dispose' ? '' : what;
      lg.moving = true;
      s.show(view());
      s.host.surface('yard', { ...surface, w: 60, h: 60, cell: 20 });
      s.show(view({ play: 'a.1' }));
      s.run(5);
      if (what === 'dispose') { lb.broken = what; s.show(view({ scene: 'mill', entry: 'e2' })); s.run(5); }
      expect(lg.plays.length).toBe(1);
      expect(s.paints()).toBeGreaterThan(3);
      expect(s.host.report().broken.length).toBe(1);
      const n = lb.frames.length;
      if (what !== 'dispose') { s.run(5); expect(lb.frames.length).toBe(n); }
    });
  }

  it('an effect nobody knows is counted and changes nothing', () => {
    const [f, log] = layer(), s = screen([f]);
    log.knows = false;
    s.show(view());
    s.show(view({ play: 'a.1', cues: [cue('no.such')] }));
    s.run(5);
    expect([s.host.report().unknown, s.host.report().broken]).toEqual([['no.such'], []]);
  });

  it('no layers at all: the board is painted and rests', () => {
    const s = screen([]);
    s.show(view({ play: 'a.1' }));
    s.run(5);
    expect([s.paints(), s.waiting()]).toEqual([1, false]);
  });

  it('the graphics context is lost and comes back: a new picture with the present look and no second action', () => {
    const [f, log] = layer(), s = screen([f]);
    s.show(view());
    s.show(view({ play: 'a.1', look: ['struck3'] }));
    s.run(3);
    const c = log.canvas[0], lost = new Event('webglcontextlost', { cancelable: true });
    c.dispatchEvent(lost);
    expect(lost.defaultPrevented).toBe(true);
    const n = log.frames.length;
    s.run(3);
    expect(log.frames.length).toBe(n);                 // nothing is asked of a dead picture
    c.dispatchEvent(new Event('webglcontextrestored'));
    s.run(3);
    expect([log.made.length, log.gone, log.plays.length, log.states.at(-1)!.scene.look]).toEqual([2, 1, 1, ['struck3']]);
    expect(log.frames.length).toBeGreaterThan(n);
  });

  it('what happens while a graphics context is away waits for it, a little', () => {
    const [f, log] = layer(), s = screen([f]);
    s.show(view());
    s.run(3);
    log.canvas[0].dispatchEvent(new Event('webglcontextlost', { cancelable: true }));
    s.show(view({ play: 'a.1' }));
    s.run(60);
    log.canvas[0].dispatchEvent(new Event('webglcontextrestored'));
    s.run(3);
    expect([log.made.length, log.plays.length]).toEqual([2, 1]);
    log.canvas[1].dispatchEvent(new Event('webglcontextlost', { cancelable: true }));
    s.show(view({ play: 'a.2' }));
    s.run(200);
    expect(s.host.report().fired.map((x) => x.play)).toEqual(['a.1', 'a.2']);   // it did not come back: the game does not wait
  });

  it('figures a layer draws itself come back to the board when it breaks', () => {
    const [f, log] = layer({ covers: { map: true, figures: ['mom'] } }), s = screen([f]), told = vi.fn();
    s.host.subscribe(told);
    s.show(view());
    expect(s.host.covers()).toEqual({ map: true, figures: ['mom'] });
    expect(s.host.covers()).toBe(s.host.covers());
    log.broken = 'frame';
    s.run(2);
    expect(s.host.covers()).toEqual({ map: false, figures: [] });
    expect(told).toHaveBeenCalledTimes(2);
  });
});
