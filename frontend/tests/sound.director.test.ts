/** B5.4: who says when. The director with a clock, an engine and a scene of its own: what goes to the output and when. */
import { beforeEach, describe, expect, it } from 'vitest';
import { Director, type LineNow } from '../src/game/sound/director';
import type { Engine, Spoken } from '../src/game/sound/engine';
import type { Layer, LineSound, SoundView, Take, Track } from '../src/game/sound/types';
import type { SceneEars, SceneHost } from '../src/game/scene/host';
import type { GameView, LogEntry } from '../src/game/types';

let now = 0, jobs: { id: number; at: number; fn: () => void }[] = [], ids = 0;
const flush = () => new Promise<void>((r) => setImmediate(r));
async function run(ms: number): Promise<void> {
  const end = now + ms;
  await flush();
  for (;;) {
    const j = jobs.filter((x) => x.at <= end).sort((a, b) => a.at - b.at || a.id - b.id)[0];
    if (!j) break;
    jobs = jobs.filter((x) => x !== j);
    now = Math.max(now, j.at);
    j.fn();
    await flush();
  }
  now = end;
}

class FakeEngine {
  out: { what: string; a?: string; due?: number; at: number; gain?: number; key?: string; ms?: number; bus?: string }[] = [];
  latency = 60; audible = true; music: string | null = null; length = 3000; missing = false; held = false;
  beds: string[] = [];
  load = async () => null;
  setDuck() {} setLevels() {} note() {}
  async hold(on: boolean) { this.held = on; }
  play(t: Take, o: { due: number; gain?: number; bus?: string }) { const x = { what: 'play', a: t.a, due: o.due, gain: o.gain, bus: o.bus, at: now }; this.out.push(x); return { stop: (ms: number) => this.out.push({ what: 'stop', a: t.a, ms, at: now }) }; }
  async speak(a: string, o: { due: number; key: string }): Promise<Spoken | null> {
    if (this.missing) return null;
    const start = Math.max(now, o.due); let end: (x: boolean) => void = () => undefined, over = false;
    this.out.push({ what: 'voice', a, key: o.key, due: start, at: now });
    const done = new Promise<boolean>((r) => { end = r; });
    jobs.push({ id: ++ids, at: start + this.length, fn: () => { if (!over) { over = true; end(true); } } });
    return { start, end: done, stop: (ms) => { if (!over) { over = true; this.out.push({ what: 'voice_stop', a, ms, at: now }); end(false); } }, double: (at) => this.out.push({ what: 'double', due: at, at: now }) };
  }
  setBeds(l: readonly Track[]) { this.beds = l.map((x) => x.key); }
  setMusic(t: Track | null) { if ((t?.key ?? null) !== this.music) this.out.push({ what: 'music', a: t?.key ?? '-', at: now }); this.music = t?.key ?? null; }
  of(what: string) { return this.out.filter((x) => x.what === what); }
}
class FakeHost {
  still = false; ears: SceneEars[] = []; began = new Map<string, number>();
  listen(e: SceneEars) { this.ears.push(e); return () => { this.ears = this.ears.filter((x) => x !== e); }; }
  startOf(play: string, id: string) { return this.began.get(`${play}/${id}`); }
  beats: number[] = [];
  aims(at: number) { return this.beats.some((x) => Math.abs(x - at) < 2); }
  begin(play: string, id: string, at = now) { this.began.set(`${play}/${id}`, at); for (const e of this.ears) e.begin?.({ play, id, fx: 'x' }, at); }
  paint() { for (const e of this.ears) e.paint?.(now); }
}

const lay = (key: string, n = 1, more: Partial<Layer> = {}): Layer => ({ bus: 'sfx', key, use: Array.from({ length: n }, (_, i) => ({ a: `${key}.${i}`, on: 0, s: 1 })), ...more });
const hit = (name: string, more: Partial<LineSound> = {}): LineSound => ({ at: 0, from: 'line', name, layers: [lay(name.split('/')[1])], ...more });
const bed = (key: string): Track => ({ key, a: `a.${key}`, s: 20, fade: 1000, end: 400000 });
const view = (o: { id?: string; scene?: string; entry?: string; combat?: boolean; sound?: Partial<SoundView>; mode?: string } = {}) => ({
  id: o.id ?? 'p1', started: true, combat: !!o.combat, round: 1, mode: o.mode ?? 'solo', dice_mode: 'digital', scene: { id: o.scene ?? 'fair' }, table: { entry: o.entry ?? 'e1' }, turn: { active: 'h1', side: 'heroes' },
  heroes: [{ id: 'h1', side: 'hero', ref: 'x' }], enemies: [], npcs: [], world: {}, sound: { pack: 'p', silent: false, beds: [bed('bed.fair')], states: [], signs: [], ...o.sound },
}) as unknown as GameView;
const line = (play: string, more: Partial<LineNow> = {}): LineNow => ({ play, key: `pause:${play}`, audio: `v.${play}`, say: { gain: 0, s: 3 }, text: 'Слова.', ...more });

let e: FakeEngine, sent: unknown[], told: [string, string][], d: Director;
const make = () => new Director(e as unknown as Engine, { now: () => now, later: (fn, ms) => { jobs.push({ id: ++ids, at: now + ms, fn }); return ids; }, never: (id) => { jobs = jobs.filter((x) => x.id !== id); }, send: (m) => { sent.push(m); }, tell: (k, v) => { told.push([k, v]); } });
const mine = (said: string[] = []) => d.hear({ type: 'sound', mine: true, taken: false, said });
const show = (l: LineNow | null, v = view(), logs: LogEntry[] = [], epoch = 0) => d.update(v, l, logs, { epoch, voiced: true });
beforeEach(() => { now = 1000; jobs = []; e = new FakeEngine(); sent = []; told = []; d = make(); });

describe('one line, once', () => {
  it('sounds only in the window the server has named, and tells it', async () => {
    show(line('a')); await run(500);
    expect(e.out).toEqual([]);
    d.hear({ type: 'sound', mine: false, taken: true, said: [] }); await run(500);
    expect(e.out).toEqual([]);
    mine(); await run(100);
    expect(e.of('voice').map((x) => x.a)).toEqual(['v.a']);
    expect(sent).toEqual([{ type: 'said', play: 'a' }]);
    expect(told).toEqual([['pause:a', 'sounds']]);
  });
  it('what the server has written down as told stays silent: A, B, a late A; a new telling of the same words sounds', async () => {
    mine(); show(line('a')); await run(100);
    show(line('b')); await run(100);
    show(line('a')); await run(100);
    expect(e.of('voice').map((x) => x.key)).toEqual(['a', 'b']);
    show(line('a2', { audio: 'v.a' })); await run(100);
    expect(e.of('voice').map((x) => x.a)).toEqual(['v.a', 'v.b', 'v.a']);
  });
  it('a second window that takes over says only what has not been begun', async () => {
    show(line('a')); mine(['a']); await run(200);
    expect(e.of('voice')).toEqual([]);
    expect(e.beds).toEqual(['bed.fair']);
    show(line('b')); await run(200);
    expect(e.of('voice').map((x) => x.a)).toEqual(['v.b']);
  });
  it('the output that is given away ends at once, everything with it', async () => {
    mine(); show(line('a', { sounds: [hit('x/later', { at: 900 })] })); await run(200);
    d.hear({ type: 'sound', mine: false, taken: true, said: ['a'] }); await run(3000);
    expect(e.of('voice_stop')).toHaveLength(1);
    expect(e.of('play')).toEqual([]);
    expect(e.beds).toEqual([]);
  });
  it('a line that is closed takes its voice and what was still to come along; its last tune stays', async () => {
    mine(); show(line('a', { sounds: [hit('x/blow', { at: 200 }), hit('x/late', { at: 900 }), hit('x/tune', { at: 900, from: 'after', stay: true })] })); await run(300);
    show(null); await run(4000);
    expect(e.of('play').map((x) => x.a)).toEqual(['blow.0', 'tune.0']);
    expect(e.of('voice_stop')[0].ms).toBeLessThanOrEqual(60);
  });
  it('without a recording the words are read, not heard: the sounds keep their order', async () => {
    e.missing = true; mine(); show(line('a', { text: 'x'.repeat(50), sounds: [hit('x/end', { from: 'after' }), hit('x/on', { at: 100, from: 'voice' })] }));
    await run(1000);
    expect(e.of('play').map((x) => x.a)).toEqual(['on.0']);
    await run(4000);
    expect(e.of('play').map((x) => x.a)).toEqual(['on.0', 'end.0']);
    expect(told).toEqual([['pause:a', 'silent']]);
  });
});

describe('the picture and the sound', () => {
  const cue = [{ id: 'k', fx: 'hill.strike', delay_ms: 0, volume: 1 }];
  it('words wait for their picture, a blow goes out with the frame that shows it', async () => {
    const h = new FakeHost(); d.setScene(h as unknown as SceneHost); mine();
    show(line('a', { cues: cue, sounds: [hit('hill.strike/contact', { at: 460, from: 'show', contact: true })] })); await run(300);
    expect(e.out.filter((x) => x.what !== 'music')).toEqual([]);
    h.begin('a', 'k'); const t0 = now; await run(5);
    expect(e.of('voice')[0].due).toBe(t0);
    // frames of a slow screen: 33 ms apart; the one that shows the contact is the first at or after 460
    for (let i = 1; i < 20; i++) { await run(33); h.paint(); }
    const p = e.of('play'); expect(p).toHaveLength(1);
    expect(Math.abs(p[0].due! - (t0 + 460))).toBeLessThanOrEqual(33.3);
  });
  it('B5.4: a frame that is aimed at the blow comes with the next refresh, whatever the pace was: so does the sound', async () => {
    for (let off = 0; off < 33; off += 4) {
      const h = new FakeHost(); e = new FakeEngine(); d = make(); d.setScene(h as unknown as SceneHost); mine();
      show(line('a', { cues: cue, sounds: [hit('hill.strike/contact', { at: 460, from: 'show', contact: true })] })); await run(20 + off); h.begin('a', 'k'); const t0 = now; h.beats = [t0 + 460];
      for (let t = off; t < 460 - 36; t += 33) { await run(Math.min(33, 460 - 36 - t)); h.paint(); }
      await run(t0 + 463 - now); h.paint(); await run(60);
      const p = e.of('play'); expect(p).toHaveLength(1);
      expect(p[0].due! - (t0 + 460)).toBeGreaterThanOrEqual(0);
      expect(p[0].due! - (t0 + 460)).toBeLessThanOrEqual(14);
      d.dispose();
    }
  });
  it('no frame comes: the blow is heard all the same, once', async () => {
    const h = new FakeHost(); d.setScene(h as unknown as SceneHost); mine();
    show(line('a', { cues: cue, sounds: [hit('hill.strike/contact', { at: 460, from: 'show', contact: true })] })); await run(10); h.begin('a', 'k'); await run(800); h.paint(); await run(300);
    expect(e.of('play')).toHaveLength(1);
  });
  it('the picture never comes: the words do not wait for ever', async () => {
    d.setScene(new FakeHost() as unknown as SceneHost); mine(); show(line('a', { cues: cue, sounds: [hit('x/y', { from: 'show', at: 100 })] })); await run(1100);
    expect(e.of('voice')).toEqual([]);
    await run(400);
    expect(e.of('voice')).toHaveLength(1);
  });
  it('left before the blow: neither the blow nor the voice', async () => {
    const h = new FakeHost(); d.setScene(h as unknown as SceneHost); mine();
    show(line('a', { cues: cue, sounds: [hit('hill.strike/contact', { at: 460, from: 'show', contact: true })] })); await run(5); h.begin('a', 'k'); await run(300); h.paint(); show(null); await run(50); h.paint(); await run(900);
    expect(e.of('play')).toEqual([]);
    // a moment before it: it has been handed to the output already and is taken back before it is heard
    show(line('b', { cues: cue, sounds: [hit('hill.strike/contact', { at: 460, from: 'show', contact: true })] })); await run(5); h.begin('b', 'k'); await run(440); h.paint(); show(null);
    expect(e.of('play')).toHaveLength(1);
    expect(e.of('stop').filter((x) => x.a === 'contact.0').map((x) => x.ms)).toEqual([0]);
  });
  it('the menu of the session holds everything and lets it go on from the same moment', async () => {
    mine(); show(line('a', { sounds: [hit('x/blow', { at: 500 })] })); await run(300);
    d.hold(true); await run(10000); expect(e.held).toBe(true); expect(e.of('play')).toEqual([]);
    const back = now; d.hold(false); await run(1000);
    expect(e.of('play')[0].due).toBe(back + 200);
  });
});

describe('the place', () => {
  const m = (key: string, more = {}) => ({ key, a: `a.${key}`, s: 10, fade: 500, ...more });
  it('a loaded game has the air and the tune that goes round, never the past', async () => {
    const wheel = { name: 'mill.running/start', does: 'enter' as const, layers: [lay('start')] };
    show(line('a', { sounds: [hit('x/blow')] }), view({ sound: { music: m('intro'), states: [wheel] } })); mine(['a']); await run(3000);
    expect(e.beds).toEqual(['bed.fair']);
    expect(e.of('play')).toEqual([]); expect(e.of('voice')).toEqual([]); expect(e.of('music').filter((x) => x.a !== '-')).toEqual([]);
    show(null, view({ sound: { music: m('theme', { end: 100000 }) } })); await run(10);
    expect(e.music).toBe('theme');
  });
  it('a state that comes sounds once, one that goes too; what goes on follows the clock of its picture', async () => {
    mine(); show(null); await run(10);
    const states = [{ name: 'mill.running/start', does: 'enter' as const, layers: [lay('start')] }, { name: 'mill.running/axis', does: 'loop' as const, layers: [lay('axis')], every: 549.23 }];
    show(null, view({ sound: { states } })); await run(1650);
    expect(e.of('play').filter((x) => x.a === 'start.0')).toHaveLength(1);
    const axis = e.of('play').filter((x) => x.a === 'axis.0');
    expect(axis.length).toBeGreaterThanOrEqual(2);
    for (const x of axis) expect(Math.abs(x.due! / 549.23 - Math.round(x.due! / 549.23))).toBeLessThan(.001);
    show(null); await run(50); const n = e.of('play').length; await run(3000);
    expect(e.of('play')).toHaveLength(n);
  });
  it('a sign of a figure sounds when it has moved, not when it is first seen', async () => {
    const at = (id: string) => ({ id, name: 'slope.patrol/para', layers: [lay('tap')] });
    mine(); show(null, view({ scene: 'slope' })); await run(10);
    show(null, view({ scene: 'slope', sound: { signs: [at('0:3,4')] } })); await run(200);
    expect(e.of('play')).toEqual([]);
    show(null, view({ scene: 'slope', sound: { signs: [at('0:3,5')] } })); await run(200);
    show(null, view({ scene: 'slope', sound: { signs: [at('0:3,5')] } })); await run(200);
    expect(e.of('play')).toHaveLength(1);
  });
  it('another place: the beds of the old one go, a feast that is stopped stays stopped', async () => {
    mine(); show(null); await run(10); expect(e.beds).toEqual(['bed.fair']);
    show(line('a', { sounds: [{ at: 0, from: 'line', name: 'x/hush', stop: 'beds' }] })); await run(100);
    expect(e.beds).toEqual([]);
    show(null); await run(100); expect(e.beds).toEqual([]);
    show(null, view({ scene: 'house', entry: 'e2', sound: { beds: [bed('bed.house')] } })); await run(10);
    expect(e.beds).toEqual(['bed.house']);
  });
  it('a private talk leaves no trace: no line, no step back of the music, no word to the server', async () => {
    mine(); show(null); await run(10); const before = e.out.length; sent = [];
    show(null, { ...view(), world: { dialogue: { private: true, session: 's', step: 1 } } } as unknown as GameView); await run(3000);
    expect(e.out).toHaveLength(before); expect(sent).toEqual([]); expect(told).toEqual([]);
  });
});

describe('the table itself', () => {
  const codes = { 'common.check': { success: [lay('ok')], fail: [lay('no')] }, 'common.step': { soil: [lay('step', 3)] }, 'common.digital': { multiple: [lay('dice')], single: [lay('die')] }, 'common.melee': { swing: [lay('swing')], sword: [lay('sword')] } };
  const log = (seq: number, kind: string, data = {}, audience = 'all'): LogEntry => ({ seq, kind, audience, data });
  it('a check of the journal sounds once, a secret one never, a packet that comes again adds nothing', async () => {
    d.setCommon({ pack: 'p', codes }); mine(); show(null, view(), [log(1, 'scene_entered')]); await run(10);
    const more = [log(1, 'scene_entered'), log(2, 'check', { kind: 'skill', success: true }), log(3, 'check', { kind: 'skill', success: false }, 'gm')];
    show(null, view({ mode: 'no_gm' }), more); await run(300); show(null, view({ mode: 'no_gm' }), [...more]); await run(300);
    expect(e.of('play').map((x) => x.a)).toEqual(['ok.0']);
  });
  it('the story comes first: beside its own sound the common one is left out', async () => {
    d.setCommon({ pack: 'p', codes }); mine(); show(null, view(), [log(1, 'scene_entered')]); await run(10);
    show(line('a', { sounds: [hit('fair.barrel/tap')] }), view(), [log(1, 'scene_entered'), log(2, 'check', { success: true })]); await run(400);
    expect(e.of('play').map((x) => x.a)).toEqual(['tap.0']);
  });
  it('a long way is two steps, not a queue of them', async () => {
    d.setCommon({ pack: 'p', codes }); mine(); show(null, view(), [log(1, 'scene_entered')]); await run(10);
    show(null, view(), [log(1, 'scene_entered'), log(2, 'moved', { hero: 'h1', path: [1, 2, 3, 4, 5, 6] })]); await run(2000);
    expect(e.of('play')).toHaveLength(2);
  });
  it('one deed shown by two boards of a page is heard once', async () => {
    d.setCommon({ pack: 'p', codes }); mine(); show(null); await run(10);
    const deed = { seq: 9, strikes: [{ seq: 9, way: 'blade', hit: true }], words: [], act: { kind: 'attack', id: 'item.sword', user: 'h1', aim: 'e1', rolls: true }, facts: [] };
    const s = [{ deed, at: now, arrive: 200 }] as never; d.tellDeeds(s); d.tellDeeds(s); await run(500);
    expect(e.of('play').map((x) => x.a)).toEqual(['swing.0', 'sword.0']);
  });
});
