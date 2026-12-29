/** B5: the people of the ritual stand round the large pot, a little beside the cells the rules know them in. */
import { describe, expect, it } from 'vitest';
import { aimed, crowded, type Spot } from '../src/game/scene/spots';
import { Look } from '../src/game/scene/witches/look';
import { spotsOf } from '../src/game/scene/witches/paint/field';
import type { SceneState } from '../src/game/scene/api';

const HILL: Record<string, [number, number]> = { yav: [9, 3], w1: [10, 5], w2: [9, 7], w3: [5, 7], w4: [4, 5], w5: [4, 3], mom: [7, 2], kat: [8, 2], pot: [7, 4], bucket: [9, 6] };
const look = (gone: string[] = []) => new Look({ scene: { id: 'hill', map: 'm', look: [], ambience: [], stage: { params: {}, pieces: [] } }, explored: [], combat: false, heroes: [], enemies: [], objects: [], exits: [],
  npcs: Object.entries(HILL).filter(([k]) => !gone.includes(k)).map(([k, [x, y]]) => ({ id: `hill.${k}`, ref: `sp.npc.g.${k}`, x, y, alive: true })) } as SceneState);
const own = (x: number, y: number) => Object.values(HILL).some(([a, b]) => a === x && b === y) || (x === 7 && y === 1) || (x === 6 && y === 6);

describe('a press on a figure that is drawn beside its cell', () => {
  const spots = spotsOf(look());
  it('the middle of every drawn body gives the cell of that very one', () => {
    for (const { id, box: [l, t, r, b] } of spots) {
      const x = (l + r) / 2, y = (t + b) / 2, at = aimed(spots, x, y, own), want = HILL[id.slice(5)];
      // where another one has the cell for himself, that cell stays his: the way out by Mother, the bucket by the dancer
      const other = own(Math.floor(x), Math.floor(y)) && (Math.floor(x) !== want[0] || Math.floor(y) !== want[1]);
      expect([id, at.x, at.y]).toEqual(other ? [id, Math.floor(x), Math.floor(y)] : [id, ...want]);
    }
  });
  it('a free place, the pot and a cell with somebody in it stay themselves, and nobody is aimed at who is not there', () => {
    expect(aimed(spots, 8.5, 3.5, own)).toEqual({ x: 8, y: 3 });
    expect(aimed(spots, 7.5, 4.5, own)).toEqual({ x: 7, y: 4 });
    expect(aimed(spots, 9.5, 6.5, own)).toEqual({ x: 9, y: 6 });
    expect(aimed(spotsOf(look(['w5'])), 5.2, 3.3, own)).toEqual({ x: 5, y: 3 });
    expect(aimed(undefined, 5.2, 3.3, own)).toEqual({ x: 5, y: 3 });
  });
  it('the signs of both ways out leave the faces free only while somebody is there', () => {
    expect([crowded(spots, 7, 1), crowded(spots, 6, 6), crowded(spots, 5, 9)]).toEqual([true, true, false]);
    expect([crowded(spotsOf(look(['mom'])), 7, 1), crowded(undefined, 6, 6)]).toEqual([false, false]);
  });
});
