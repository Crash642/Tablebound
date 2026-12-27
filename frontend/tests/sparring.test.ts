import { describe, expect, it } from 'vitest';
import ru from '../src/i18n/ru.json';
import en from '../src/i18n/en.json';
import { foesOf, holdPick, rivalOf } from '../src/game/combat';
import { logLine } from '../src/game/panels';
import { hudState } from '../src/game/PlayerPanel';
import type { GameView, LogEntry, SparView } from '../src/game/types';

// a training fight: the rival is a target, the one who watches is not, and the journal tells who was left standing
const hero = (id: string, name: string, x: number) => ({ id, name, side: 'hero', alive: true, pos: { scene: 's', x, y: 1 } });
const view = (spar: SparView | null, active = 'b'): GameView => ({ id: 'p', round: 1, combat: !!spar, turn: { side: 'heroes', active, order: [] }, scene: { id: 's' },
  heroes: [hero('a', 'Мирон', 1), hero('b', 'Дарко', 2), hero('c', 'Ждан', 3)], enemies: [], npcs: [],
  actions_by_hero: { b: { objects: {}, abilities: {}, characters: { a: [{ type: 'attack', available: true, reason: null }] } } },
  world: { narrative: null, dialogue: null, challenges: [], spar }, pause: null, pending: null, outcome: null } as unknown as GameView);
const t = (k: string, p?: Record<string, string | number>) => `${k}${p ? JSON.stringify(p) : ''}`;
const PAIR: SparView = { fighters: ['b', 'a'], foe: null, bout: 1, bouts: 2 };

describe('a training fight', () => {
  it('makes the companion across the ring a target, and nobody else', () => {
    const g = view(PAIR);
    expect([rivalOf(g, 'a'), rivalOf(g, 'b'), rivalOf(g, 'c')]).toEqual(['b', 'a', null]);
    expect(foesOf(g, 'b').map((e) => e.id)).toEqual(['a']);
    expect(foesOf(g, 'c')).toEqual([]);
    expect(holdPick(g, 'b', null)).toEqual({ id: 'a', note: 'single' });
    expect(foesOf(view(null), 'b')).toEqual([]);                             // outside the ring they are companions again
  });

  it('tells the third one who fights and when it is their time', () => {
    expect(hudState(view(PAIR), ['c'], 'c', 'live', t)).toMatchObject({ key: 'spar_watch', sub: 'spar.watch_next' });
    expect(hudState(view({ ...PAIR, fighters: ['c'], foe: 'x', bout: 2 }, 'c'), ['a'], 'a', 'live', t)).toMatchObject({ key: 'spar_watch', sub: 'spar.watch_sub' });
    expect(hudState(view(PAIR), ['a'], 'a', 'live', t).key).toBe('other');
  });

  it('keeps the names of those who left the table with the bout, in both languages', () => {
    const line = (kind: string, data: Record<string, unknown>, d: Record<string, string>) => logLine(view(null), { seq: 1, kind, data } as unknown as LogEntry, ((x: string) => ({ name: x })) as never,
      ((k: string, p?: Record<string, string | number>) => d[k].replace(/\{(\w+)\}/g, (_, x) => String(p?.[x]))) as never);
    for (const d of [ru, en] as unknown as Record<string, string>[]) {
      expect(line('spar_started', { heroes: ['c'], foe: 'gone', who_names: { gone: 'Тарас' } }, d)).toContain('Тарас');
      expect(line('spar_over', { winner: 'gone', loser: 'c', who_names: { gone: 'Тарас' } }, d)).toContain('Тарас');
      expect(line('spar_over', { winner: null, loser: null }, d)).toBe(d['log.spar_draw']);
    }
  });
});
