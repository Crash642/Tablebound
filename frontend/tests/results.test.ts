import { describe, expect, it } from 'vitest';
import { beatLines, buildBeats, concernsMe, isMinor, silent } from '../src/game/results';
import type { GameView, LogEntry } from '../src/game/types';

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

  it('an answer tells the blow and the loss once: no walk up, no second name of the one who was struck', () => {
    const b = buildBeats(log, 0, enemy)[1], view = { heroes: [], enemies: [], npcs: [], names: {} } as unknown as GameView;
    const lines = (named?: string) => beatLines(view, b, ((x: string) => x) as never, ((k: string) => k) as never, named).lines;
    expect(lines()).toEqual(['result.damage']);
    expect(lines('ann')).toEqual(['result.line_damage']);
    expect(lines('bob')).toEqual(['result.damage']);              // someone else was hurt: named
    const walk = buildBeats([L(1, 'enemy_moved', { enemy: 'sk1' })], 0, enemy)[0];
    expect(walk && beatLines(view, walk, ((x: string) => x) as never, ((k: string) => k) as never).lines).toEqual(['result.enemy_moved']);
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

  it('taking a seen item is a short reaction; a reward found by a search is a result card', () => {
    const take = buildBeats([L(1, 'item_taken', { hero: 'ann', item: 'pot' }), L(2, 'item_gained', { hero: 'ann', item: 'pot', told: true })], 0, enemy);
    expect(isMinor(take[0])).toBe(true);
    const found = buildBeats([L(1, 'interact_attempt', { hero: 'ann', action: 'search' }),
      L(2, 'item_gained', { hero: 'ann', item: 'bone' })], 0, enemy);
    expect(isMinor(found[0])).toBe(false);
  });

  it('a lever that opened an area says so instead of «nothing new»; an area opened by itself makes no card (W21)', () => {
    const lever = [L(1, 'area_revealed', { area: 'zone-area2' }), L(2, 'interacted', { hero: 'ann', action: 'use' }), L(3, 'area_revealed', { area: 'zone-area2' }),
      L(4, 'interaction_result', { hero: 'ann', effects: ['area_revealed'], changed: [], nothing_visible: false })];
    const [beat, ...more] = buildBeats(lever, 0, enemy);
    expect(more).toEqual([]);
    expect(beat.entries[0].kind).toBe('interacted');
    expect(beatLines({ heroes: [], enemies: [], npcs: [], objects: [] } as unknown as GameView, beat, String, ((k: string) => k) as never).lines).toEqual(['log.area_revealed']);
  });

  it('a beat with nothing to tell is not announced; «nothing new» after a search is', () => {
    const view = { heroes: [], enemies: [], npcs: [], names: {} } as unknown as GameView;
    const nameOf = (id: string) => ({ name: id });
    const t = (k: string) => k;
    const quiet = buildBeats([L(1, 'moved', { hero: 'ann' }), L(2, 'enemy_moved_hidden', {}), L(3, 'status_ended', { character: 'ann' })], 0, enemy);
    // a world beat whose only entry has no line of its own
    const empty = { ...quiet[0], entries: [] };
    expect(silent(view, empty, nameOf as never, t as never)).toBe(true);
    const search = buildBeats([L(1, 'interact_attempt', { hero: 'ann', action: 'search' }),
      L(2, 'interaction_result', { hero: 'ann', nothing_visible: true })], 0, enemy);
    expect(silent(view, search[0], nameOf as never, t as never)).toBe(false);
    // a key lying on the ground, picked up by its «take» interaction, names the key
    const key = buildBeats([L(1, 'interacted', { hero: 'ann', object: 'k', action: 'take' }),
      L(2, 'item_gained', { hero: 'ann', item: 'key.rusty', told: true }),
      L(3, 'interaction_result', { hero: 'ann', object: 'k', nothing_visible: false })], 0, enemy);
    expect(silent(view, key[0], nameOf as never, t as never)).toBe(false);
    expect(beatLines(view, key[0], nameOf as never, t as never).lines).toEqual(['log.item_gained']);
  });
});
