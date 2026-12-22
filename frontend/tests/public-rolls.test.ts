import { describe, expect, it } from 'vitest';
import { publicChecks, rollReason, twinNo, verdictKey } from '../src/game/publicRolls';
import { consequences } from '../src/game/rolls';
import type { GameView, LogEntry } from '../src/game/types';

// 0.3.2 §3: one 2D roll animation over the public map for every open check — only what the public may see, each
// check once, in the order the server resolved them (attack → answer → effects).
const L = (seq: number, kind: string, data: Record<string, unknown> = {}, audience?: string): LogEntry => ({ seq, kind, data, audience });
const chk = (seq: number, extra: Record<string, unknown> = {}, audience?: string) =>
  L(seq, 'check', { actor: 'ann', kind: 'attack', faces: [3, 4], modifier: 2, total: 9, target: 8, success: true, sides: 6, ...extra }, audience);

describe('publicChecks', () => {
  it('keeps only open checks after the start, in seq order', () => {
    const logs = [chk(5), L(6, 'damage'), chk(8, { actor: 'sk1' }), chk(7)];
    expect(publicChecks(logs, 4, new Set()).map((e) => e.seq)).toEqual([5, 7, 8]);
    expect(publicChecks(logs, 5, new Set()).map((e) => e.seq)).toEqual([7, 8]);       // history before the start: never replayed
  });

  it('never queues a secret check: a private answer, a GM-only roll or the neutral copy of a private scope', () => {
    const logs = [chk(5, {}, 'hero:ann'), chk(6, {}, 'gm'), chk(7, {}, 'others:ann'), chk(8, {}, 'all'), chk(9)];
    expect(publicChecks(logs, 0, new Set()).map((e) => e.seq)).toEqual([8, 9]);
  });

  it('a check already shown is not shown again when the log tail comes again after a reconnect', () => {
    const logs = [chk(5), chk(6), chk(5)];
    expect(publicChecks(logs, 0, new Set([5])).map((e) => e.seq)).toEqual([6]);
  });

  it('a scene change drops the rolls of the scene left behind', () => {
    const logs = [chk(5), chk(6), L(7, 'scene_entered', { scene: 'b' }), chk(8)];
    expect(publicChecks(logs, 0, new Set()).map((e) => e.seq)).toEqual([8]);
  });

  it('a check without its faces is not drawn (the overlay never invents dice)', () => {
    expect(publicChecks([chk(5, { faces: undefined }), chk(6, { faces: [] })], 0, new Set())).toEqual([]);
  });
});

describe('what a roll says', () => {
  it('says why: the total against the number, or the all-ones / all-max rule', () => {
    expect(rollReason({ total: 9, target: 8, success: true })).toEqual({ key: 'roll.reason.ok', params: { total: 9, target: 8 } });
    expect(rollReason({ total: 5, target: 8, success: false })).toEqual({ key: 'roll.reason.fail', params: { total: 5, target: 8 } });
    expect(rollReason({ total: 4, target: 3, success: false, fumble: true }).key).toBe('roll.reason.fumble');
    expect(rollReason({ total: 14, target: 8, success: true, crit: true }).key).toBe('roll.reason.crit');
  });

  it('one word for the outcome: an attack hits or misses, any other check works or does not', () => {
    expect(verdictKey({ kind: 'attack', success: true })).toBe('roll.hit');
    expect(verdictKey({ kind: 'attack', success: false })).toBe('roll.miss');
    expect(verdictKey({ kind: 'interact', success: true })).toBe('roll.success');
    expect(verdictKey({ kind: 'interact', success: false })).toBe('roll.fail');
    expect(verdictKey({ kind: 'attack', success: true, crit: true })).toBe('roll.crit');
    expect(verdictKey({ kind: 'attack', success: false, fumble: true })).toBe('roll.fumble');
  });
});

// U3: who, against whom and what it changed must be readable without the log
describe('two enemies of one name', () => {
  const c = (id: string, name: string, side: string, alive = true) => ({ id, name, side, hp: 6, max_hp: 6, alive });
  const view = { heroes: [c('h1', 'Ann', 'hero')], enemies: [c('w0', 'Wolf', 'enemy', false), c('w1', 'Wolf', 'enemy'), c('b', 'Bear', 'enemy')], npcs: [] } as unknown as GameView;
  const t = ((key: string, p?: Record<string, string | number>) => `${key}${p ? ` ${Object.values(p).join('|')}` : ''}`) as never;
  const nameOf = ((id: string) => ({ name: id })) as never;

  it('are told apart by their number, which does not change when one of them falls', () => {
    expect(['h1', 'w0', 'w1', 'b', 'nobody'].map((id) => twinNo(view, id))).toEqual([null, 1, 2, null, null]);
  });

  it('the result names them the same way, with the health before and after', () => {
    const check = chk(5, { actor: 'h1', against: 'w0' });
    const logs = [check, L(6, 'damage', { target: 'w0', amount: 4, hp: 0 }), L(7, 'death', { character: 'w0' }), chk(8, { actor: 'w1', against: 'h1' }), L(9, 'damage', { target: 'h1', amount: 2, hp: 4 })];
    const label = (id: string) => `${id}!`;
    expect(consequences(view, logs, check, nameOf, t, { label })).toEqual(['result.damage w0!|4|4|0', 'w0! roll.fx_out']);
    expect(consequences(view, logs, check, nameOf, t, { short: true, label })).toEqual(['roll.fx_damage 4', 'roll.fx_out']);   // one line: the target is already in it
    expect(consequences(view, logs, logs[3], nameOf, t, { short: true, label })).toEqual(['roll.fx_damage 2']);                 // the effects of the next roll are its own
  });

  it('somebody else who was hurt is named even in one line', () => {
    const check = chk(5, { actor: 'h1', against: 'w0' });
    const logs = [check, L(6, 'damage', { target: 'w0', amount: 1, hp: 5 }), L(7, 'damage', { target: 'b', amount: 1, hp: 5 })];
    expect(consequences(view, logs, check, nameOf, t, { short: true })).toEqual(['roll.fx_damage 1', 'Bear roll.fx_damage 1']);
  });
});
