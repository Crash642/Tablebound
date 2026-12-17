import { describe, expect, it } from 'vitest';
import { bigEvent, effectsBetween, gridHiddenFor } from '../src/game/PublicField';
import type { GameView } from '../src/game/types';

// D2-08: cell effects come only from what changed between two server views of the same map entry.
type C = { id: string; hp: number; pos: { scene: string; x: number; y: number }; statuses?: { effect: string; canonical: string }[] };
const ch = (id: string, hp: number, x: number, y: number, statuses: C['statuses'] = []): C => ({ id, hp, pos: { scene: 's1', x, y }, statuses });
const view = (heroes: C[], enemies: C[] = [], extra: Record<string, unknown> = {}) =>
  ({ scene: { id: 's1' }, table: { entry: 'b-1' }, heroes, enemies, pause: null, outcome: null, ...extra }) as unknown as GameView;

describe('D2-08 event effects', () => {
  it('damage, heal and a new status mark the character cell', () => {
    const a = view([ch('h1', 20, 1, 1), ch('h2', 10, 2, 2)], [ch('e1', 10, 4, 1)]);
    const b = view([ch('h1', 15, 1, 1), ch('h2', 14, 2, 2, [{ effect: 'x', canonical: 'burn' }])], [ch('e1', 10, 4, 1, [{ effect: 'f', canonical: 'slow' }])]);
    expect(effectsBetween(a, b, 9).map((h) => [h.kind, h.x, h.y])).toEqual([['damage', 1, 1], ['heal', 2, 2], ['magic', 4, 1]]);
  });

  it('nothing for an unchanged view, a move, a new entry or another map', () => {
    const a = view([ch('h1', 20, 1, 1)]);
    expect(effectsBetween(a, view([ch('h1', 20, 3, 1)]), 9)).toEqual([]);
    expect(effectsBetween(a, view([ch('h1', 5, 1, 1)], [], { table: { entry: 'b-2' } }), 9)).toEqual([]);   // resume
    expect(effectsBetween(a, view([ch('h1', 5, 1, 1)], [], { scene: { id: 's2' } }), 9)).toEqual([]);
    expect(effectsBetween(null, a, 9)).toEqual([]);
  });

  it('the grid steps aside only for a big event and only when enabled', () => {
    const on = { display: { event_hide_grid: true } };
    expect(bigEvent(view([], [], { pause: { kind: 'narrative' } }))).toBe(true);
    expect(bigEvent(view([], [], { pause: { kind: 'transition' } }))).toBe(true);
    expect(bigEvent(view([], [], { outcome: 'victory' }))).toBe(true);
    expect(bigEvent(view([], [], { pause: { kind: 'dialogue' } }))).toBe(false);
    expect(gridHiddenFor(view([], [], { ...on, pause: { kind: 'narrative' } }))).toBe(true);
    expect(gridHiddenFor(view([], [], { ...on }))).toBe(false);                                  // an ordinary turn
    expect(gridHiddenFor(view([], [], { pause: { kind: 'narrative' } }))).toBe(false);           // off by default
  });
});
