/** B5.4: the arithmetic of the mixer, the limiter, the words a deed becomes, the pause of the session. */
import { describe, expect, it, vi } from 'vitest';
import { db, fnv1a32, median, Takes, wavOf } from '../src/game/sound/mix';
import { AHEAD, CEILING_DB, HELD_DB, limiterCore, LOOK, TAPS } from '../src/game/sound/limiter';
import { SKILLS, soundsOf } from '../src/game/sound/deeds';
import { deedsOf } from '../src/game/strikes';
import type { CharView, GameView, LogEntry } from '../src/game/types';

describe('which recording', () => {
  it('FNV-1a of 32 bits over UTF-8', () => {
    expect([fnv1a32(''), fnv1a32('a'), fnv1a32('foobar')]).toEqual([0x811c9dc5, 0xe40c292c, 0xbf9cf968]);
    expect(fnv1a32('нить')).not.toBe(fnv1a32('nit'));
  });
  it('the same event finds the same one, two events in a row never the same', () => {
    const t = new Takes(), got: number[] = [];
    for (let i = 0; i < 60; i++) got.push(t.pick(`e${i}`, 'step.soil', 4));
    expect(got.every((x, i) => !i || x !== got[i - 1])).toBe(true);
    expect(new Set(got).size).toBe(4);
    expect(t.pick('e7', 'step.soil', 4)).toBe(got[7]);
    expect(t.pick('one', 'x', 1)).toBe(0);
  });
  it('a clock is read at its middle', () => { expect([median([3, 1, 90]), median([1, 2, 3, 4])]).toEqual([2.5 + .5, 2.5]); });
});

describe('the limiter', () => {
  const rate = 24000, top = db(HELD_DB), through = (x: Float32Array) => { const f = limiterCore(top, rate, LOOK, TAPS); return Float32Array.from(x, (v) => f(v)); };
  const peak4 = (x: Float32Array) => { let m = 0; for (let i = 16; i < x.length - 16; i++) for (let p = 0; p < 4; p++) { let v = 0; for (let k = -15; k <= 16; k++) { const d = k - p / 4; v += x[i + k] * (d ? Math.sin(Math.PI * d) / (Math.PI * d) : 1) * (.5 + .5 * Math.cos(Math.PI * d / 17)); } m = Math.max(m, Math.abs(v)); } return m; };
  it('what is quiet passes as it is, a little later', () => {
    const x = Float32Array.from({ length: 4000 }, (_, i) => .5 * Math.sin(i * .21)), y = through(x);
    let late = -1, best = 1e9;
    for (let d = 0; d < 200; d++) { let s = 0; for (let i = 500; i < 1500; i++) s += Math.abs(y[i] - x[i - d]); if (s < best) { best = s; late = d; } }
    expect(late).toBe(AHEAD);
    expect(best / 1000).toBeLessThan(1e-6);
  });
  it('nothing goes over the ceiling, between the samples neither', () => {
    // the worst for a naive limiter: a tone at a quarter of the rate that has its peaks between the samples
    for (const [f, a] of [[.25, 1.7], [.24, 3], [.02, 4], [.11, 1.2]] as const) {
      const x = Float32Array.from({ length: 6000 }, (_, i) => (i > 2000 && i < 4500 ? a : .3) * Math.sin(2 * Math.PI * f * i + Math.PI / 4));
      expect(20 * Math.log10(peak4(through(x)))).toBeLessThanOrEqual(CEILING_DB);
    }
  });
});

describe('a recording of the game', () => {
  it('is a mono file of 16 bits', () => {
    const w = wavOf(Float32Array.from([0, 1, -1, .5]), 24000), v = new DataView(w.buffer);
    expect([String.fromCharCode(...w.slice(0, 4)), v.getUint32(24, true), v.getUint16(22, true), v.getInt16(46, true), v.getInt16(48, true)]).toEqual(['RIFF', 24000, 1, 32767, -32767]);
  });
});

describe('a deed is heard as it is seen', () => {
  const who = (id: string, side: 'hero' | 'enemy', x: number, ref = 'x') => ({ id, side, name: id, ref, hp: 10, max_hp: 10, alive: true, pos: { scene: 's', x, y: 1 }, statuses: [] });
  const view = { id: 'g', scene: { id: 's', map: 'sp.map.x' }, heroes: [who('ann', 'hero', 1), who('bob', 'hero', 2)], enemies: [who('wolf', 'enemy', 5, 'sp.enemy.wolves')], npcs: [], world: {}, turn: { side: 'heroes', active: 'ann' } } as unknown as GameView;
  const e = (seq: number, kind: string, data: Record<string, unknown>) => ({ seq, kind, data, audience: 'all' }) as LogEntry;
  const of = (logs: LogEntry[]) => deedsOf(view, logs, 0).flatMap((d) => soundsOf(d, view, 200, () => 'soil')).map((b) => `${b.code}/${b.phase}@${b.at}${b.contact ? '!' : ''}`);
  const cast = (id: string, ok: boolean, more: LogEntry[] = []) => [e(1, 'ability', { user: 'ann', ability: `ability.${id}`, target: 'wolf', rolls: true }), e(2, 'check', { kind: 'attack', actor: 'ann', against: 'wolf', success: ok }), ...more];
  it('a bash that hits is wood, a state is heard only when it was laid on, a miss is only a miss', () => {
    expect(of(cast('guardian.shield_bash', true, [e(3, 'damage', { target: 'wolf', amount: 2 }), e(4, 'debuff_applied', { target: 'wolf', effect: 'effect.stun' })]))).toEqual(['skill.guardian.shield_bash/hit@200!', 'skill.guardian.shield_bash/shock@270']);
    expect(of(cast('guardian.shield_bash', true, [e(3, 'damage', { target: 'wolf', amount: 2 })]))).toEqual(['skill.guardian.shield_bash/hit@200!']);
    expect(of(cast('guardian.shield_bash', false))).toEqual(['skill.guardian.shield_bash/miss@200']);
    expect(of(cast('paladin.smite', false))).toEqual(['common.miss/miss@200']);
  });
  it('a bite is a growl and teeth; the wound of a hero comes a moment after; somebody who falls does not cry of the wound too', () => {
    const bite = [e(1, 'attack', { attacker: 'wolf', target: 'ann', rolls: true }), e(2, 'check', { kind: 'attack', actor: 'wolf', against: 'ann', success: true }), e(3, 'damage', { target: 'ann', amount: 4 })];
    expect(of(bite)).toEqual(['common.beast/wolf@0', 'common.beast/attack@200!', 'common.hurt/damage@260']);
    expect(of([...bite, e(4, 'death', { target: 'ann' })])).toEqual(['common.beast/wolf@0', 'common.beast/attack@200!', 'common.fall/ground@370']);
  });
  it('a drink that needs a throw is heard as a drink, a scroll as a thing from the bag; the state it gave stays a word on its owner', () => {
    const used = (item: string, ok: boolean, more: LogEntry[] = []) => [e(1, 'item_used_up', { hero: 'ann', item }), e(2, 'item_used', { hero: 'ann', item, target: 'ann', rolls: true }), e(3, 'check', { actor: 'ann', kind: 'use_item', on: 'ann', success: ok }), ...more];
    const might = e(4, 'buff_applied', { target: 'ann', source: 'ann', effect: 'effect.might.strong', effect_name: 'Rage' }), drunk = used('consumable.elixir.berserk', true, [might]);
    expect(of(drunk)).toEqual(['common.drink/spent@0']);
    expect(deedsOf(view, drunk, 0).map((d) => [d.strikes.length, d.words.map((w) => [w.kind, w.name])])).toEqual([[0, [['good', 'Rage']]]]);
    expect(of(used('consumable.scroll.warding', false))).toEqual(['common.gear/bag@0']);
    // the throw of somebody else is not its throw
    expect(of([...used('consumable.elixir.berserk', true).slice(0, 2), e(3, 'check', { actor: 'bob', kind: 'use_item', success: true })])).toEqual([]);
  });
  it('the last blow of a training bout is wood too, though the bout and the partner have left the table with it', () => {
    const mate = who('mate', 'enemy', 3, 'sp.enemy.mate') as unknown as CharView, gone = new Map([['mate', mate]]), ring = { ...view, world: { spar: { fighters: ['ann'], foe: 'mate' } } } as unknown as GameView;
    const blow = (user: string, aim: string, ok = true) => [e(1, 'attack', { attacker: user, target: aim, weapon: 'sp.weapon.sabre' }), e(2, 'check', { kind: 'attack', actor: user, against: aim, success: ok }), ...(ok ? [e(3, 'damage', { target: aim, amount: 4, source: user, cause: 'sp.weapon.sabre' })] : [])];
    const last = (user: string, aim: string) => [...blow(user, aim), e(4, 'spar_down', { who: aim, by: user }), e(5, 'spar_over', { winner: user, loser: aim })];
    const heard = (v: GameView, logs: LogEntry[]) => deedsOf(v, logs, 0, Infinity, gone).flatMap((d) => soundsOf(d, v, 200, () => 'soil')).map((b) => `${b.code}/${b.phase}@${b.at}`);
    expect(heard(ring, blow('ann', 'bob'))).toEqual(['common.melee/swing@0', 'common.melee/practice@200', 'common.hurt/damage@260']);
    for (const pair of [['ann', 'mate'], ['mate', 'ann'], ['ann', 'bob']] as const)
      expect(heard(view, last(...pair))).toEqual(['common.melee/swing@0', 'common.melee/practice@200', 'common.fall/spar@370']);
    expect(deedsOf(view, last('ann', 'mate'), 0, Infinity, gone)[0].strikes).toMatchObject([{ way: 'blade', from: { x: 1 }, to: { x: 3 }, hit: true }]);
    // the next real fight is a real one; who has gone out of sight in any other way is told of nowhere
    expect(heard(view, [...last('ann', 'mate'), e(9, 'attack', { attacker: 'ann', target: 'bob', weapon: 'sp.weapon.sword' }), e(10, 'check', { kind: 'attack', actor: 'ann', against: 'bob', success: true })]).slice(3)).toEqual(['common.melee/swing@0', 'common.melee/sword@200']);
    expect(deedsOf(view, blow('ann', 'mate'), 0, Infinity, gone).flatMap((d) => d.strikes)).toEqual([]);
  });
  it('every phase of the table belongs to one skill of the thirty two that can be used', () => {
    expect(Object.keys(SKILLS)).toHaveLength(29);
    for (const row of Object.values(SKILLS)) expect(Object.keys(row).length).toBeGreaterThan(0);
  });
});

describe('the pause of the session', () => {
  it('a window that holds is believed as long as it says so', async () => {
    vi.useFakeTimers();
    class Line { static all: Line[] = []; onmessage: ((e: { data: unknown }) => void) | null = null; constructor() { Line.all.push(this); } postMessage(data: unknown) { for (const x of Line.all) if (x !== this) x.onmessage?.({ data }); } }
    vi.stubGlobal('BroadcastChannel', Line);
    vi.resetModules(); const menu = await import('../src/game/hold'); vi.resetModules(); const table = await import('../src/game/hold');
    const heard: boolean[] = [], other: boolean[] = [];
    table.onHold('p', (x) => heard.push(x)); table.onHold('q', (x) => other.push(x));
    const free = menu.hold('p');
    vi.advanceTimersByTime(9000); expect(heard).toEqual([true]);
    free(); expect(heard).toEqual([true, false]);
    menu.hold('p'); expect(heard).toEqual([true, false, true]);
    Line.all[1].postMessage = () => undefined;                  // the window with the menu is gone without a word
    vi.advanceTimersByTime(3500); expect(heard).toEqual([true, false, true, false]);
    expect(other).toEqual([]);
    vi.useRealTimers(); vi.unstubAllGlobals();
  });
});

describe('the settings of the sound in a tab of their own', () => {
  it('the windows of the game hear the volume and the chosen window at once', async () => {
    const said: unknown[] = [];
    class Line { onmessage: ((e: { data: unknown }) => void) | null = null; postMessage(data: unknown) { said.push(data); } }
    const target = new EventTarget();
    vi.stubGlobal('BroadcastChannel', Line); vi.stubGlobal('window', target);
    vi.resetModules(); const { shareLevels } = await import('../src/game/sound/levels');
    const say = (detail: object) => target.dispatchEvent(new CustomEvent('tb-audio-settings', { detail }));
    say({ output: 'game_window' }); expect(said).toEqual([]);
    shareLevels(); shareLevels();
    say({ output: 'projector_window' }); say({ master: .5 });
    expect(said).toEqual([{ output: 'projector_window' }, { master: .5 }]);
    vi.unstubAllGlobals();
  });
});
