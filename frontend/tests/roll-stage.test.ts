import { describe, expect, it } from 'vitest';
import { buildBeats } from '../src/game/results';
import { advance, beforeTheEnd, CLOSED, cutOf, farCut, farShown, MAX_LINES, PATIENCE_MS, placeFor, READ_MS, RESULT_MS, rollStage, roomFor, roundOf, sceneFrom, shownUpTo, stagedView, stageRolls, STEP_MS, tell, toldAt, toldBeats, TUMBLE_MS, type Roll, type Stage } from '../src/game/rollStage';
import type { GameView, LogEntry } from '../src/game/types';

// U3: the order and the tempo of the public dice. The rules are pure, so a simulated clock plays whole fights here:
// what arrives when → which roll stands on the map from when to when, and what of its result may already be seen.
const L = (seq: number, kind: string, data: Record<string, unknown> = {}, audience?: string): LogEntry => ({ seq, kind, data, audience });
const hit = (seq: number, actor: string, against: string, extra: Record<string, unknown> = {}) =>
  L(seq, 'check', { actor, against, kind: 'attack', faces: [3, 4], modifier: 2, total: 9, target: 8, success: true, sides: 6, ...extra });
const roll = (seq: number, round: number | null = 1, extra: Partial<Roll> = {}): Roll => ({ seq, round, actor: 'h1', target: 'e1', still: false, ...extra });

interface Shown { seq: number; from: number; landed: number; gone: number; card: boolean; order: number }
interface Delivery { at: number; rolls: Roll[]; event?: boolean; want?: number }

/** Drives the stage exactly as PublicRolls does: at every delivery and at every time it asked to be woken. */
function watch(deliveries: Delivery[], room = MAX_LINES, until = 600_000): { shown: Shown[]; most: number; end: number; stage: Stage } {
  let stage: Stage = { ...CLOSED, open: true };
  let rolls: Roll[] = [], event = false, wake: number | null = null, now = 0, most = 0, n = 0;
  const seen = new Map<number, Shown>();
  const queue = [...deliveries].sort((a, b) => a.at - b.at);
  const look = () => {
    for (const x of stage.slots) {
      const s = seen.get(x.seq) ?? { seq: x.seq, from: now, landed: Infinity, gone: Infinity, card: false, order: n++ };
      if (x.landed && s.landed === Infinity) s.landed = now;
      if (x === stage.slots[stage.slots.length - 1] && !x.line) s.card = true;
      if (s.gone !== Infinity) { expect(s.landed).toBe(Infinity); s.gone = Infinity; }   // a result that left never comes back
      seen.set(x.seq, s);
    }
    for (const s of seen.values()) if (s.gone === Infinity && !stage.slots.some((x) => x.seq === s.seq)) s.gone = now;
    most = Math.max(most, stage.slots.length);
  };
  for (let guard = 0; guard < 20_000; guard++) {
    const next = Math.min(queue[0]?.at ?? Infinity, wake ?? Infinity);
    if (next === Infinity || next > until) break;
    now = next;
    while (queue.length && queue[0].at <= now) {
      const d = queue.shift()!;
      rolls = [...rolls, ...d.rolls].sort((a, b) => a.seq - b.seq);
      event = d.event ?? event;
      if (d.want) stage = { ...stage, want: d.want };
    }
    const r = advance(stage, rolls, now, event, room);
    stage = r.stage;
    wake = r.wake;
    if (wake !== null) expect(wake).toBeGreaterThan(now);   // the page is never asked to spin
    look();
  }
  return { shown: [...seen.values()].sort((a, b) => a.order - b.order), most, end: now, stage };
}

describe('the tempo of one series', () => {
  it('shows the hero and both answers one after another; each result stands alone, then stays as a line', () => {
    const { shown } = watch([{ at: 0, rolls: [roll(1), roll(5), roll(9)] }]);
    const step = TUMBLE_MS + RESULT_MS;
    expect(shown.map((s) => [s.seq, s.from, s.landed])).toEqual([[1, 0, TUMBLE_MS], [5, step, step + TUMBLE_MS], [9, 2 * step, 2 * step + TUMBLE_MS]]);
    expect(shown.every((s) => s.card)).toBe(true);
    expect(new Set(shown.map((s) => s.gone))).toEqual(new Set([2 * step + TUMBLE_MS + READ_MS]));   // the whole exchange leaves together
  });

  it('never speeds up: the first result of a long series has the same time as the last but one', () => {
    const { shown } = watch([{ at: 0, rolls: Array.from({ length: 9 }, (_, i) => roll(i + 1)) }]);
    for (let i = 1; i < shown.length; i++) expect(shown[i].from - shown[i - 1].landed).toBeGreaterThanOrEqual(RESULT_MS);
  });

  it('physical dice and reduced motion land at once and are readable just as long', () => {
    const { shown } = watch([{ at: 0, rolls: [roll(1, 1, { still: true }), roll(2, 1, { still: true })] }]);
    expect(shown.map((s) => [s.from, s.landed])).toEqual([[0, 0], [RESULT_MS, RESULT_MS]]);
    expect(shown[1].gone).toBe(RESULT_MS + READ_MS);
    const logs = [hit(2, 'h1', 'e1', { source: 'physical' }), hit(3, 'e1', 'h1')];
    expect([false, true].map((still) => stageRolls(logs, 0, still).map((r) => r.still))).toEqual([[true, false], [true, true]]);
  });
});

describe('a player who does not wait', () => {
  it('a new attack is shown within a moment; what was left behind is finished first, as lines, in the server order', () => {
    // the first series is not over (its third roll has not even started) when the next blow is struck
    const { shown } = watch([{ at: 0, rolls: [roll(1, 2), roll(5, 2), roll(9, 2)] }, { at: 4000, rolls: [roll(12, 3), roll(16, 3), roll(20, 3)] }]);
    expect(shown.map((s) => s.seq)).toEqual([1, 5, 9, 12, 16, 20]);
    const [, second, third, blow] = shown;
    expect(second.landed).toBeLessThanOrEqual(4000);
    expect(third.card).toBe(false);                         // put up as a line: its result is kept, only its waiting is not
    expect(blow.from - 4000).toBeLessThanOrEqual(2 * STEP_MS);
    expect(blow.card).toBe(true);
    for (const s of shown) expect(s.gone - s.landed).toBeGreaterThanOrEqual(READ_MS);
  });

  it('in one round too: the next hero of the table strikes while the dice of the first one still lie there', () => {
    const { shown } = watch([{ at: 0, rolls: [roll(1, 2), roll(5, 2)] }, { at: 700, rolls: [roll(9, 2)] }]);
    expect(shown.map((s) => [s.seq, s.card])).toEqual([[1, true], [5, false], [9, true]]);
    expect(shown[2].from - 700).toBeLessThanOrEqual(2 * STEP_MS);
  });

  it('the oldest wait of a quick player is bounded and nothing is lost', () => {
    const blows = Array.from({ length: 6 }, (_, k) => ({ at: k * 400, rolls: [roll(k * 10 + 1, k + 1), roll(k * 10 + 4, k + 1), roll(k * 10 + 7, k + 1)] }));
    const { shown } = watch(blows);
    expect(shown.map((s) => s.seq)).toEqual(blows.flatMap((b) => b.rolls.map((r) => r.seq)));
    const last = blows[blows.length - 1];
    expect(shown.find((s) => s.seq === last.rolls[0].seq)!.from - last.at).toBeLessThan(18 * STEP_MS);
    for (const s of shown) expect(s.gone - s.landed).toBeGreaterThanOrEqual(READ_MS);
  });

  it('a card of this page that is already at a later roll asks for it: the ones before it do not wait any more', () => {
    const { shown } = watch([{ at: 0, rolls: [roll(1), roll(5), roll(9)] }, { at: 700, rolls: [], want: 9 }]);
    expect(shown.map((s) => s.seq)).toEqual([1, 5, 9]);
    expect(shown[2].from).toBeLessThanOrEqual(700 + 2 * STEP_MS);
  });
});

describe('the page\'s one stage', () => {
  it('a card that came with the rolls changes nothing; one the player opened later asks for its roll', () => {
    rollStage.open(0);
    rollStage.run([roll(1), roll(5), roll(9)], 1000, false, MAX_LINES);
    rollStage.want(9, 1010);
    expect(rollStage.get().want).toBe(0);
    rollStage.want(9, 1800);
    expect(rollStage.get().want).toBe(9);
    rollStage.want(5, 1900);                                 // back to an older card: nothing to hurry for
    expect(rollStage.get().want).toBe(9);
    rollStage.close();
    rollStage.want(12, 9000);                                // no shared map on this page
    expect(rollStage.get()).toEqual(CLOSED);
  });

  it('tells its readers only when something changed', () => {
    let n = 0;
    const off = rollStage.subscribe(() => { n += 1; });
    rollStage.open(0);
    rollStage.run([roll(1)], 0, false, MAX_LINES);
    const seen = n;
    rollStage.run([roll(1)], 10, false, MAX_LINES);
    expect(n).toBe(seen);
    off();
    rollStage.close();
    expect(n).toBe(seen);
  });
});

describe('interruptions', () => {
  it('a story text or the end of the game comes after the dice that led to it, and does not wait long for them', () => {
    const { shown, end } = watch([{ at: 0, rolls: [roll(1), roll(5), roll(9)], event: true }]);
    expect(shown.map((s) => [s.seq, s.card])).toEqual([[1, false], [5, false], [9, true]]);   // the deciding roll is the big one
    expect(end).toBeLessThanOrEqual(2 * STEP_MS + TUMBLE_MS + RESULT_MS);
  });

  it('a log tail delivered again after a reconnect shows nothing twice, a missed roll takes its own place', () => {
    const { shown } = watch([{ at: 0, rolls: [roll(1), roll(9)] }, { at: 2700, rolls: [roll(5)] }]);
    expect(shown.map((s) => s.seq)).toEqual([1, 9, 5]);      // 9 was already in motion on the screen …
    const s9 = shown.find((s) => s.seq === 9)!, s5 = shown.find((s) => s.seq === 5)!;
    expect(s5.landed).toBeLessThan(s9.landed);               // … but the results land in the server's order
    const logs = [hit(1, 'h1', 'e1'), hit(5, 'e1', 'h1'), hit(1, 'h1', 'e1'), hit(5, 'e1', 'h1')];
    expect(stageRolls(logs, 0, false).map((r) => r.seq)).toEqual([1, 5]);
  });

  it('a new scene takes the dice of the old one off its map at once', () => {
    const open: Stage = { ...CLOSED, open: true };
    const old = [hit(1, 'h1', 'e1'), hit(5, 'e1', 'h1')];
    const { stage } = advance(open, stageRolls(old, 0, false), 0);
    expect(stage.slots.map((x) => x.seq)).toEqual([1]);
    const next = advance(stage, stageRolls([...old, L(9, 'scene_entered', { scene: 'b' })], 0, false), 100);
    expect([next.stage.slots, next.wake]).toEqual([[], null]);
    const there = advance(next.stage, stageRolls([...old, L(9, 'scene_entered', { scene: 'b' }), hit(12, 'h1', 'e2')], 0, false), 200);
    expect(there.stage.slots.map((x) => [x.seq, x.from])).toEqual([[12, 200]]);
  });

  it('a screen that was away for whole rounds catches up in the server order and drops nothing', () => {
    const rounds = [2, 3, 4, 5].flatMap((r) => [roll(r * 10 + 1, r), roll(r * 10 + 2, r), roll(r * 10 + 3, r)]);
    const { shown } = watch([{ at: 0, rolls: rounds }]);
    expect(shown.map((s) => s.seq)).toEqual(rounds.map((r) => r.seq));
    expect(shown.filter((s) => s.card).map((s) => s.seq)).toEqual([51, 52, 53]);               // only the round that is being played
    for (const s of shown) expect(s.gone - s.landed).toBeGreaterThanOrEqual(READ_MS);
  });
});

describe('a small field', () => {
  it('holds fewer lines, never fewer than one, never more than the panel has', () => {
    expect(roomFor(209, 16)).toBe(2);                        // a phone on its side
    expect(roomFor(720, 19.2)).toBe(MAX_LINES);
    expect(roomFor(90, 16)).toBe(1);
  });

  it('a line still gets its full reading time when there is room for one only', () => {
    const { shown, most } = watch([{ at: 0, rolls: [roll(1, 2), roll(2, 2), roll(3, 2)] }, { at: 500, rolls: [roll(4, 3), roll(5, 3), roll(6, 3)] }], 1);
    expect(most).toBe(2);
    expect(shown.map((s) => s.seq)).toEqual([1, 2, 3, 4, 5, 6]);
    for (const s of shown) expect(s.gone - s.landed).toBeGreaterThanOrEqual(READ_MS);
  });
});

describe('any fight', () => {
  // a small seeded generator: the same 400 fights every time
  const rng = (seed: number) => () => { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed / 0x7fffffff; };
  it('keeps the promises: server order, once, a readable result, at most the lines there is room for', () => {
    const next = rng(33);
    for (let game = 0; game < 400; game++) {
      const room = 1 + Math.floor(next() * MAX_LINES);
      const deliveries: Delivery[] = [];
      let at = 0, seq = 1, round = 1;
      const commands = 1 + Math.floor(next() * 7);
      for (let c = 0; c < commands; c++) {
        const rolls = Array.from({ length: Math.floor(next() * 5) }, () => roll((seq += 1 + Math.floor(next() * 4)), next() < 0.1 ? null : round, { still: next() < 0.2 }));
        deliveries.push({ at, rolls, event: next() < 0.15 });
        at += Math.floor(next() * 6000);
        if (next() < 0.6) round += 1;
      }
      const { shown, most, stage } = watch(deliveries, room);
      const all = deliveries.flatMap((d) => d.rolls.map((r) => r.seq));
      expect(shown.map((s) => s.seq)).toEqual(all);
      expect(most).toBeLessThanOrEqual(room + 1);
      expect(stage.slots).toEqual([]);
      for (let i = 0; i < shown.length; i++) {
        expect(shown[i].gone - shown[i].landed).toBeGreaterThanOrEqual(RESULT_MS);             // READ_MS unless a story text waited
        if (i) expect(shown[i].from - shown[i - 1].landed).toBeGreaterThanOrEqual(STEP_MS);
      }
    }
  });
});

describe('the round of a roll', () => {
  const logs = [L(1, 'round_started', { round: 2 }), L(2, 'turn_started', { round: 2, character: 'h1' }), hit(3, 'h1', 'e1'), L(4, 'turn_ended', { round: 2 }),
    hit(5, 'e1', 'h1'), L(6, 'round_started', { round: 3 }), L(7, 'turn_started', { round: 3, character: 'h1' }), hit(8, 'h1', 'e1')];
  it('comes from the entries around it, not from the view that is already a round ahead', () => {
    expect([3, 5, 8].map((s) => roundOf(logs, s))).toEqual([2, 2, 3]);
    expect(roundOf(logs.slice(2), 3)).toBe(2);               // the start of the round is not in this tail: the next entry tells
    expect(roundOf([hit(3, 'h1', 'e1')], 3)).toBeNull();
  });
});

describe('what the page may already show', () => {
  const pos = { scene: 's1', x: 1, y: 1 };
  const ch = (id: string, side: string, hp: number, alive = true) => ({ id, side, name: id, hp, max_hp: 20, alive, pos, statuses: [] });
  const view = (over: Record<string, unknown> = {}) => ({ scene: { id: 's1' }, round: 3, heroes: [ch('h1', 'hero', 13)], enemies: [ch('e1', 'enemy', 0, false), ch('e2', 'enemy', 6)], npcs: [], ...over }) as unknown as GameView;
  // one answer of the server: the hero fells e1, then e2 bites twice (17 → 15 → 13); the view already is the end of it
  const logs = [L(1, 'round_started', { round: 2 }), hit(2, 'h1', 'e1'), L(3, 'damage', { target: 'e1', amount: 4, hp: 0 }), L(4, 'death', { character: 'e1' }),
    hit(5, 'e2', 'h1'), L(6, 'damage', { target: 'h1', amount: 2, hp: 15 }), hit(7, 'e2', 'h1'), L(8, 'damage', { target: 'h1', amount: 2, hp: 13 }), L(9, 'round_started', { round: 3 })];
  const shownOf = (v: GameView) => [v.heroes[0].hp, v.enemies[0].hp, v.enemies[0].alive, v.enemies[1].hp];

  it('health and the fallen change with the roll that caused it, one roll at a time', () => {
    expect(shownOf(stagedView(view(), logs, 2))).toEqual([17, 4, true, 6]);
    expect(shownOf(stagedView(view(), logs, 5))).toEqual([17, 0, false, 6]);
    expect(shownOf(stagedView(view(), logs, 7))).toEqual([15, 0, false, 6]);
    expect(shownOf(stagedView(view(), logs, Infinity))).toEqual([13, 0, false, 6]);
    // a fall without a wound of its own (an effect that simply ends it) is not told early either
    expect(stagedView(view(), [hit(2, 'h1', 'e1'), L(3, 'death', { character: 'e1' })], 2).enemies[0].alive).toBe(true);
  });

  it('everything else stays the server\'s: the round, the turn, the rest of the view', () => {
    const v = view({ turn: { active: 'h1', side: 'hero' }, pending: null });
    const s = stagedView(v, logs, 2);
    expect([s.round, s.turn, s.scene]).toEqual([v.round, v.turn, v.scene]);
  });

  it('the same object comes back when nothing is pending: nothing is drawn again for it', () => {
    const v = view();
    expect(stagedView(v, logs, Infinity)).toBe(v);
    expect(stagedView(v, [hit(20, 'h1', 'e2')], 20)).toBe(v);
    expect(stagedView(v, logs, 5).enemies[0]).toBe(v.enemies[0]);
  });

  it('the player\'s own sheet follows too', () => {
    const v = view({ me: { ...ch('h1', 'hero', 13), inventory: ['x'] }, mine: { h1: ch('h1', 'hero', 13), h2: ch('h2', 'hero', 9) } });
    const s = stagedView(v, logs, 7);
    expect([s.me!.hp, s.mine!.h1.hp, s.me!.inventory]).toEqual([15, 15, ['x']]);
    expect(s.mine!.h2).toBe(v.mine!.h2);
  });

  it('a heal is not given ahead of its roll; a hero who stands again is never shown as fallen', () => {
    const heal = [hit(2, 'h1', 'h1', { kind: 'ability' }), L(3, 'heal', { target: 'h1', amount: 5, hp: 13 }), L(4, 'revive', { character: 'h1' })];
    const s = stagedView(view(), heal, 2);
    expect([s.heroes[0].hp, s.heroes[0].alive]).toEqual([8, true]);
  });

  it('the end of the game: until its last dice are shown nobody has a turn and nothing says it is over', () => {
    const v = view({ outcome: 'defeat', turn: { side: 'enemies', active: 'e2', movement_left: null } });
    const s = beforeTheEnd(v);
    expect([s.outcome, s.turn]).toEqual([null, { side: 'enemies', active: null, movement_left: null }]);
    const running = view({ outcome: null });
    expect(beforeTheEnd(running)).toBe(running);
  });

  it('a card with the whole answer of the server tells a reply when its dice have landed, not when the answer came', () => {
    // the strike of an enemy opens with entries that come BEFORE its check: they must not name it ahead of its dice
    const answer = [L(30, 'attack', { attacker: 'h1', target: 'e1' }), hit(31, 'h1', 'e1'), L(32, 'damage', { target: 'e1', amount: 3, hp: 2 }), L(33, 'end_turn', { hero: 'h1' }),
      L(34, 'turn_started', { character: 'e1', side: 'enemies' }), L(35, 'attack', { attacker: 'e1', target: 'h1' }), hit(36, 'e1', 'h1'), L(37, 'damage', { target: 'h1', amount: 1, hp: 9 }),
      L(38, 'turn_started', { character: 'e2', side: 'enemies' }), L(39, 'attack', { attacker: 'e2', target: 'h1' }), hit(40, 'e2', 'h1', { success: false }), L(41, 'round_started', { round: 2 })];
    const beats = buildBeats(answer, 0, (id) => id.startsWith('e'));
    const told = (landed: number[]) => toldBeats(beats, cutOf(answer, { ...CLOSED, open: true, landed: new Set(landed) })).map((b) => b.check?.seq);
    expect([[], [31], [31, 36], [31, 36, 40]].map(told)).toEqual([[], [31], [31, 36], [31, 36, 40]]);
    expect(toldBeats(beats, cutOf(answer, CLOSED))).toBe(beats);             // a phone has no shared map: everything at once
  });

  it('cutOf: the first check whose dice have not landed; no shared map on the page = nothing waits', () => {
    const open: Stage = { ...CLOSED, open: true, start: 0 };
    expect(cutOf(logs, open)).toBe(2);
    expect(cutOf(logs, { ...open, landed: new Set([2]) })).toBe(5);
    expect(cutOf(logs, { ...open, landed: new Set([2, 5, 7]) })).toBe(Infinity);
    expect(cutOf(logs, { ...open, start: 8 })).toBe(Infinity);                // the history a page opens with
    expect(cutOf(logs, CLOSED)).toBe(Infinity);
    expect(cutOf([L(2, 'check', { faces: [1, 2] }, 'gm')], open)).toBe(Infinity);   // a secret roll holds nothing back: it is not hinted at
  });

  it('a phone takes its dice in hand after the answer has come: while they fall the talk stands where it was', () => {
    let told = tell({ v: 'question', top: -1, before: 'question' }, 'question', [L(3, 'dialogue_started')]);
    const answer = [L(3, 'dialogue_started'), hit(4, 'h1', 'npc'), L(5, 'dialogue_choice')];
    told = tell(told, 'answer', answer);                                      // drawn once before the card holds anything back
    const held: Stage = { ...CLOSED, hand: 4 };
    expect(toldAt(told, cutOf(answer, held))).toBe('question');
    told = tell(told, 'answer again', answer);                                // the same news delivered twice (REST and WS)
    expect(toldAt(told, cutOf(answer, held))).toBe('question');
    expect(toldAt(told, 9)).toBe('answer again');                             // a later roll holds back only what it decides
  });
});

describe('where the panel stands', () => {
  const field = { w: 1000, h: 600 }, panel = { w: 500, h: 200 };
  const at = (x: number, y: number) => ({ x, y, w: 40, h: 40 });
  it('away from who rolls and from whom it is aimed at', () => {
    expect(placeFor(field, panel, [at(500, 500), at(540, 500)], [], 'bottom')).toBe('top');
    expect(placeFor(field, panel, [at(500, 100), at(540, 100)], [], 'top')).toBe('bottom');
    expect(placeFor(field, panel, [at(600, 100), at(600, 500)], [], 'bottom')).toBe('bottom-left');
  });
  it('and it does not move without a reason', () => {
    expect(placeFor(field, panel, [at(500, 280)], [], 'top')).toBe('top');
    expect(placeFor(field, panel, [at(500, 280)], [], 'bottom')).toBe('bottom');
  });
});

describe('a phone beside the shared map of another page', () => {
  // h1 of this phone strikes, two enemies answer; h2 plays on another phone
  const answer = [hit(31, 'h1', 'e1'), L(32, 'damage', { target: 'e1', amount: 3, hp: 2 }), hit(36, 'e1', 'h1'), L(37, 'damage', { target: 'h1', amount: 1, hp: 9 }),
    hit(40, 'e2', 'h2'), L(41, 'damage', { target: 'h2', amount: 2, hp: 7 }), L(42, 'round_started', { round: 2 })];
  const h1 = new Set(['h1']), h2 = new Set(['h2']);

  it('tells somebody else\'s roll after the map, the own one at once; without a map everything at once', () => {
    expect([30, 31, 35, 36, 39, 40, 42].map((shown) => farCut(answer, { shown, mine: h1 }))).toEqual([36, 36, 36, 40, 40, Infinity, Infinity]);
    expect(farCut(answer, { shown: 30, mine: h2 }), 'the companion waits for the blow of h1 too').toBe(31);
    expect(farCut(answer, { shown: Infinity, mine: h1 })).toBe(Infinity);
    expect(farCut(answer, undefined)).toBe(Infinity);
  });

  it('the dice in hand and the map hold together; a page with a map of its own does not look at the others', () => {
    const far = { shown: 30, mine: h1 };
    expect(cutOf(answer, { ...CLOSED, far, hand: 31 })).toBe(31);
    expect(cutOf(answer, { ...CLOSED, far })).toBe(36);
    expect(cutOf(answer, { ...CLOSED, far, open: true, start: 50 })).toBe(Infinity);
  });

  it('a roll only this phone may know is never on a map: it is told at once', () => {
    expect(farCut([L(5, 'check', { actor: 'e1', faces: [1, 2] }, 'hero:h1')], { shown: 0, mine: h1 })).toBe(Infinity);
  });

  it('health and the journal stop at the same roll', () => {
    const ch = (id: string, hp: number) => ({ id, name: id, hp, max_hp: 20, alive: true, side: 'hero', pos: { scene: 's', x: 0, y: 0 }, statuses: [] });
    const v = { heroes: [ch('h1', 9), ch('h2', 7)], enemies: [ch('e1', 2)], npcs: [], chronicle: answer.map((e) => ({ ...e, round: 1 })) } as unknown as GameView;
    const s = stagedView(v, answer, 36);
    expect([s.heroes.map((h) => h.hp), s.enemies[0].hp, s.chronicle!.map((e) => e.seq)]).toEqual([[10, 9], 2, [31, 32]]);
    expect(stagedView(v, answer, 40).chronicle!.map((e) => e.seq)).toEqual([31, 32, 36, 37]);
    // a miss changes no health, its line waits all the same
    expect(stagedView(v, [hit(40, 'e2', 'h2', { success: false })], 40).chronicle!.at(-1)!.seq).toBe(37);
  });

  it('what a map says: up to the roll in the air, else everything the page has; the server\'s cursor counts too', () => {
    expect(shownUpTo(answer, 36, 42)).toBe(35);
    expect(shownUpTo(answer, Infinity, 42)).toBe(42);
    expect(shownUpTo([], Infinity, 17)).toBe(17);                             // just opened: the log before it is history
    expect(shownUpTo([], Infinity, null)).toBe(0);
  });

  it('the slowest open map counts, a silent one does not until it speaks again; what was told stays told', () => {
    const none = new Map<number, number>();
    expect(farShown([], none, 40)).toBe(Infinity);
    expect(farShown([{ id: 1, shown: 40 }, { id: 2, shown: 35 }], none, 0)).toBe(35);
    expect(farShown([{ id: 1, shown: 40 }, { id: 2, shown: 35 }], new Map([[2, 35]]), 0)).toBe(40);
    expect(farShown([{ id: 2, shown: 35 }], new Map([[2, 35]]), 0)).toBe(Infinity);
    expect(farShown([{ id: 2, shown: 41 }], new Map([[2, 35]]), 0)).toBe(41);
    expect(farShown([{ id: 1, shown: 35 }], none, 40)).toBe(40);
  });

  it('a working map is never taken for a silent one: between two words of it there is less than the patience', () => {
    const series = [{ at: 0, rolls: Array.from({ length: 12 }, (_, i) => roll(i + 1)) }];
    for (const room of [1, 2, MAX_LINES]) {
      const { shown } = watch(series, room);
      for (let i = 0; i < shown.length; i++) expect(shown[i].landed - (shown[i - 1]?.landed ?? 0)).toBeLessThan(PATIENCE_MS);
    }
  });

  it('taking the dice in hand does not forget the maps', () => {
    rollStage.far({ shown: 30, mine: h1 });
    rollStage.hold(31);
    rollStage.hold(null);
    expect(rollStage.get().far).toEqual({ shown: 30, mine: h1 });
    rollStage.far(null);
    expect(rollStage.get()).toEqual(CLOSED);
  });
});

describe('a scene left behind', () => {
  it('starts at the last entry into a scene; before any it starts where the screen opened', () => {
    expect(sceneFrom([hit(2, 'h1', 'e1'), L(5, 'scene_entered'), hit(7, 'h1', 'e2'), L(9, 'scene_entered'), L(10, 'outcome')])).toBe(9);
    expect([sceneFrom([hit(2, 'h1', 'e1')]), sceneFrom([], 4)]).toEqual([0, 4]);
  });
});
