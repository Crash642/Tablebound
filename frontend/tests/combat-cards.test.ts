import { describe, expect, it } from 'vitest';
import { attackOf, holdPick, visibleEnemies } from '../src/game/combat';
import type { CharAction, CharView, GameView } from '../src/game/types';

// 0.3.2 D2 «Бой — отдельный режим»: the cards show the enemies this player sees; the experimental hold only SELECTS a
// target the server says is attackable (or reachable by an approach), never a hidden or fallen one, and says when the
// remembered target is lost instead of silently switching.
const foe = (id: string, x: number, extra: Partial<CharView> = {}): CharView => ({
  id, side: 'enemy', name: id, ref: 'enemy.bandit.thug', hp: 7, max_hp: 7, alive: true, pos: { scene: 's1', x, y: 1 }, statuses: [], ...extra,
});
const atk = (available: boolean, extra: Partial<CharAction> = {}): CharAction => ({ type: 'attack', available, reason: available ? null : 'out_of_range', ...extra });
const view = (enemies: CharView[], acts: Record<string, CharAction[]>): GameView => ({
  scene: { id: 's1' }, combat: true, enemies, heroes: [], npcs: [],
  actions_by_hero: { h1: { hero: 'h1', blocked: null, objects: {}, characters: acts, exits: {} } },
} as unknown as GameView);

describe('visibleEnemies', () => {
  it('only living, shown enemies of the current scene with a cell', () => {
    const v = view([foe('a', 1), foe('b', 2, { alive: false }), foe('c', 3, { hidden: true }), foe('d', 4, { pos: { scene: 's2', x: 1, y: 1 } }), foe('e', 5, { pos: { scene: 's1', x: null, y: null } })], {});
    expect(visibleEnemies(v).map((e) => e.id)).toEqual(['a']);
  });
});

describe('attackOf', () => {
  it('prefers an available attack, then one with an approach; ignores talk', () => {
    const v = view([foe('a', 1)], { a: [{ type: 'talk', available: true, reason: null }, atk(false), atk(true, { type: 'unarmed' })] });
    expect(attackOf(v, 'h1', 'a')?.type).toBe('unarmed');
    const w = view([foe('a', 1)], { a: [atk(false), atk(false, { approach: [2, 1] })] });
    expect(attackOf(w, 'h1', 'a')?.approach).toEqual([2, 1]);
    expect(attackOf(w, null, 'a')).toBeNull();
  });
});

describe('holdPick (experimental, off by default)', () => {
  it('two attackable enemies and no memory: nothing is preselected', () => {
    const v = view([foe('a', 1), foe('b', 2)], { a: [atk(true)], b: [atk(true)] });
    expect(holdPick(v, 'h1', null)).toEqual({ id: null, note: null });
  });
  it('keeps the remembered target while it is still attackable', () => {
    const v = view([foe('a', 1), foe('b', 2)], { a: [atk(true)], b: [atk(true)] });
    expect(holdPick(v, 'h1', 'b')).toEqual({ id: 'b', note: 'held' });
  });
  it('2 → 1: the remembered target fell, the player is asked to choose — the one left is not chosen for them (U8)', () => {
    const v = view([foe('a', 1), foe('b', 2, { alive: false })], { a: [atk(true)] });
    expect(holdPick(v, 'h1', 'b')).toEqual({ id: null, note: 'lost' });
  });
  it('out of reach: the remembered target is dropped, not swapped for a non-attackable one', () => {
    const v = view([foe('a', 1), foe('b', 2)], { a: [atk(false)], b: [atk(false)] });
    expect(holdPick(v, 'h1', 'b')).toEqual({ id: null, note: 'lost' });
  });
  it('1 → 0: nothing to select once the fight is empty', () => {
    const v = view([foe('a', 1, { alive: false })], {});
    expect(holdPick(v, 'h1', 'a')).toEqual({ id: null, note: 'lost' });
    expect(holdPick(v, 'h1', null)).toEqual({ id: null, note: null });
  });
  it('never selects a hidden enemy even if an action list names it', () => {
    const v = view([foe('a', 1, { hidden: true })], { a: [atk(true)] });
    expect(holdPick(v, 'h1', null)).toEqual({ id: null, note: null });
  });
  it('a single enemy reachable by an approach is preselected (selection only — the attack stays a tap)', () => {
    const v = view([foe('a', 1)], { a: [atk(false, { approach: [2, 1] })] });
    expect(holdPick(v, 'h1', null)).toEqual({ id: 'a', note: 'single' });
  });
});
