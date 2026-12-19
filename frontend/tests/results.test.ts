import { describe, expect, it } from 'vitest';
import { buildBeats, concernsMe, isMinor } from '../src/game/results';
import type { LogEntry } from '../src/game/types';

// 0.3.0 rework U18: «I attacked and lost HP» — the stream must read as two actions in order, each with its own cause.
const L = (seq: number, kind: string, data: Record<string, unknown> = {}): LogEntry => ({ seq, kind, data });
const enemy = (id: string) => id.startsWith('sk');

describe('result beats', () => {
  const log: LogEntry[] = [
    L(10, 'moved', { hero: 'ann' }),
    L(11, 'attack', { attacker: 'ann', target: 'sk1' }),
    L(12, 'check', { actor: 'ann', kind: 'attack', faces: [4, 5], total: 12, target: 10, success: true, against: 'sk1' }),
    L(13, 'damage', { target: 'sk1', amount: 4, hp: 8, max_hp: 12 }),
    L(14, 'end_turn', { hero: 'ann' }),
    L(15, 'turn_started', { character: 'sk1', side: 'enemies' }),
    L(16, 'enemy_moved', { enemy: 'sk1' }),
    L(17, 'attack', { attacker: 'sk1', target: 'ann' }),
    L(18, 'check', { actor: 'sk1', kind: 'attack', faces: [6, 6], total: 14, target: 11, success: true, against: 'ann' }),
    L(19, 'damage', { target: 'ann', amount: 6, hp: 14, max_hp: 20 }),
    L(20, 'turn_started', { character: 'ann', side: 'heroes' }),
  ];

  it('splits the hero action and the enemy turn, in seq order, each with its own check and damage', () => {
    const b = buildBeats(log, 0, enemy);
    expect(b.map((x) => [x.actor, x.side, x.kind])).toEqual([['ann', 'hero', 'attack'], ['sk1', 'enemy', 'attack']]);
    expect(b[0].check?.seq).toBe(12);
    expect(b[0].entries.map((e) => e.kind)).toEqual(['attack', 'damage']);
    expect(b[1].check?.seq).toBe(18);
    expect(b[1].entries.map((e) => e.kind)).toEqual(['enemy_moved', 'attack', 'damage']);
  });

  it('shows only what came after the queue was opened, never replays older entries', () => {
    expect(buildBeats(log, 14, enemy).map((x) => x.actor)).toEqual(['sk1']);
    expect(buildBeats(log, 99, enemy)).toEqual([]);
  });

  it('an enemy attack on my hero concerns me; another hero alone does not', () => {
    const [mine, theirs] = buildBeats(log, 0, enemy);
    expect(concernsMe(theirs, ['ann'])).toBe(true);
    expect(concernsMe(mine, ['bob'])).toBe(false);
  });

  it('a read with an author text is a real result; equipping is a minor reaction', () => {
    const read = buildBeats([L(1, 'interacted', { hero: 'ann', action: 'read' }),
      L(2, 'interaction_result', { hero: 'ann', text: 'На пне вырезано: «Отдай, что взял».', nothing_visible: false })], 0, enemy);
    expect(isMinor(read[0])).toBe(false);
    const eq = buildBeats([L(1, 'equipped', { hero: 'ann', item: 'x' })], 0, enemy);
    expect(isMinor(eq[0])).toBe(true);
  });
});
