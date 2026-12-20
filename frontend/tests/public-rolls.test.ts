import { describe, expect, it } from 'vitest';
import { holdMs, publicChecks, rollReason } from '../src/game/publicRolls';
import type { LogEntry } from '../src/game/types';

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

describe('rollReason / holdMs', () => {
  it('says why: the total against the number, or the all-ones / all-max rule', () => {
    expect(rollReason({ total: 9, target: 8, success: true })).toEqual({ key: 'roll.reason.ok', params: { total: 9, target: 8 } });
    expect(rollReason({ total: 5, target: 8, success: false })).toEqual({ key: 'roll.reason.fail', params: { total: 5, target: 8 } });
    expect(rollReason({ total: 4, target: 3, success: false, fumble: true }).key).toBe('roll.reason.fumble');
    expect(rollReason({ total: 14, target: 8, success: true, crit: true }).key).toBe('roll.reason.crit');
  });

  it('a fast series is shown faster, never below a readable minimum', () => {
    expect(holdMs(0)).toBeGreaterThan(holdMs(3));
    expect(holdMs(10)).toBeGreaterThanOrEqual(1100);
  });
});
