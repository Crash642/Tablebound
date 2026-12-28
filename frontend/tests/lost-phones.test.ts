import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import type { GameView } from '../src/game/types';
import type { GameHandle } from '../src/game/useGame';

vi.mock('../src/i18n', async (real) => {
  const m = await real<typeof import('../src/i18n')>();
  return { ...m, useT: () => m.t };
});
const { lostPhones, myHeroes, phoneIsBack, withHand } = await import('../src/game/heroes');
const { LostPhones } = await import('../src/game/LostPhones');

const seat = (id: string, connected: boolean, owner_kind: string | null = 'device') => ({ seat: id, connected, owner_kind });
const lobby = (status: string, ...seats: unknown[]) => ({ status, seats }) as never;
const view = (more: object = {}) => ({ id: 'p', mode: 'no_gm', outcome: null, names: { 'cls.a': { name: 'Витязь' } },
  heroes: [{ id: 'h1', name: 'Мирон', by_pc: false, hp: 3 }, { id: 'h2', name: 'Дарко', by_pc: false, hp: 5 }], enemies: [], npcs: [], exits: [{ transition: 'x' }], ...more }) as unknown as GameView;

describe('a phone is gone', () => {
  it('only a hero whose own phone is out of reach is named, never a quiet player who is there', () => {
    expect(lostPhones(lobby('started', seat('h1', false), seat('h2', true)), view())).toEqual(['h1']);
    expect(lostPhones(lobby('started', seat('h1', true), seat('h2', true)), view())).toEqual([]);
    expect(lostPhones(null, view())).toEqual([]);
    expect(lostPhones(lobby('handover', seat('h1', false)), view())).toEqual([]);                       // nobody has the heroes yet
    expect(lostPhones(lobby('started', seat('h1', true, 'pc')), view({ heroes: [{ id: 'h1', name: 'Мирон', by_pc: true }] }))).toEqual([]);
    expect(lostPhones(lobby('started', seat('h1', false)), view({ outcome: 'victory' }))).toEqual([]);
  });

  it('the hero is offered by name and nothing happens before the question is answered', () => {
    const g = { lobby: lobby('started', seat('h1', false), seat('h2', true)) } as unknown as GameHandle;
    const html = renderToStaticMarkup(createElement(LostPhones, { pid: 'p', g, view: view() }));
    expect(html).toContain('data-testid="take-over-h1"');
    expect(html).toContain('Мирон');
    expect(html).not.toContain('take-over-h2');
    expect(html).not.toContain('take-over-yes');
    const calm = { lobby: lobby('started', seat('h1', true), seat('h2', true)) } as unknown as GameHandle;
    expect(renderToStaticMarkup(createElement(LostPhones, { pid: 'p', g: calm, view: view() }))).toBe('');
  });

  it('a hero just given to the computer is not a phone that came back, whichever news comes first', () => {
    expect(phoneIsBack(lobby('started', seat('h1', true), seat('h2', true)), 'h1')).toBe(true);
    expect(phoneIsBack(lobby('started', seat('h1', false, 'pc'), seat('h2', true)), 'h1')).toBe(false);     // the seats are told before the game is
    expect(phoneIsBack(lobby('started', seat('h1', true, 'pc')), 'h1')).toBe(false);
    expect(phoneIsBack(lobby('started', seat('h1', false)), 'h1')).toBe(false);
    expect(phoneIsBack(null, 'h1')).toBe(false);
  });

  it('the panel of a player reads the cards of the heroes given to the computer and nobody else', () => {
    const plain = view();
    expect(withHand(plain)).toBe(plain);
    expect(myHeroes(plain)).toEqual([]);
    const hand = { mine: { h1: { id: 'h1', inventory: ['wrap'] } }, names: { wrap: { name: 'Перевязь' } }, exits: [{ transition: 'x', condition_met_by: { h1: true } }],
      legal_moves_by_hero: { h1: [[1, 2]] }, actions_by_hero: {}, abilities_by_hero: {}, private_talk: { session: 's', hero: 'h1' } };
    const v = withHand(view({ hand }));
    expect(myHeroes(v).map((h) => [h.id, h.name, h.inventory])).toEqual([['h1', 'Мирон', ['wrap']]]);
    expect(v.legal_moves_by_hero).toEqual({ h1: [[1, 2]] });
    expect(v.names).toEqual({ wrap: { name: 'Перевязь' }, 'cls.a': { name: 'Витязь' } });
    expect(v).not.toHaveProperty('private_talk');
    expect(v).not.toHaveProperty('hand');
  });
});
