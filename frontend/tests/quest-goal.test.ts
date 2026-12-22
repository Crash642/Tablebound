import { describe, expect, it } from 'vitest';
import { retype } from '../src/workshop/forms/fields';
import type { Kind } from '../src/api/types';

/** 0.3.3 E3: «посетить» with an item for a target was a quest nobody could finish. A goal of another type keeps only
 *  what that type reads; what both types read stays, so a slip of the hand costs nothing. */
const kinds: Record<string, Kind> = { 'item.key': 'item', 'enemy.wolf': 'enemy', 'world_object.well': 'world_object' };
const kindOf = (id: string) => kinds[id];
type Goal = Parameters<typeof retype>[0];
const goal = (g: Partial<Goal>) => ({ type: 'collect', target: null, group: null, count: 1, area: null, flag: null, ...g }) as Goal;

describe('the goal of a quest changes its type', () => {
  it('drops the item, the group and the number a visit does not read', () => {
    expect(retype(goal({ target: 'item.key', group: 'group.keys', count: 3 }), 'visit', kindOf))
      .toMatchObject({ type: 'visit', target: null, group: null, count: 1, area: null });
  });
  it('keeps the item and the number from «collect» to «deliver» and leaves the place to be named', () => {
    expect(retype(goal({ target: 'item.key', count: 3 }), 'deliver', kindOf)).toMatchObject({ type: 'deliver', target: 'item.key', count: 3, area: null });
  });
  it('keeps an object that can be both taken and used, but not a wolf that can only be beaten', () => {
    expect(retype(goal({ target: 'world_object.well' }), 'interact', kindOf).target).toBe('world_object.well');
    expect(retype(goal({ type: 'defeat', target: 'enemy.wolf' }), 'collect', kindOf).target).toBeNull();
  });
  it('does not carry an answer code into a flag', () => {
    expect(retype(goal({ type: 'dialogue', flag: 'o1' }), 'flag', kindOf).flag).toBeNull();
    expect(retype(goal({ type: 'visit', area: 'area.yard' }), 'deliver', kindOf).area).toBe('area.yard');
  });
});
