import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import type { DialogueView, GameView, PartyQuestionView } from '../src/game/types';

vi.mock('../src/i18n', async (real) => {
  const m = await real<typeof import('../src/i18n')>();
  return { ...m, useT: () => m.t };
});
const { DialoguePanel } = await import('../src/game/panels');

// what the open conversation puts on the screens: the shared computer, a phone, an event that speaks by itself
const opt = (id: string) => ({ id, text: id, available: true, risky: false } as never);
const talk = (party?: Partial<PartyQuestionView>): DialogueView => ({ session: 's', step: 4, npc: 'n', hero: 'a', private: false, awaiting_check: false, options: [opt('x')],
  ...(party ? { party: { mode: 'vote', heroes: ['a', 'b'], voted: [], seats: [], ...party } } : {}) });
const view = (d: DialogueView | null): GameView => ({ id: 'p', round: 1, turn: { side: 'heroes', active: 'a', order: [] }, heroes: [{ id: 'a', name: 'Мирон' }, { id: 'b', name: 'Дарко' }],
  enemies: [], npcs: [{ id: 'n', name: 'Катруся' }], world: { narrative: null, dialogue: d, challenges: [] }, pause: null, pending: null, outcome: null } as unknown as GameView);

describe('the open conversation on a screen', () => {
  it('the shared screen says who has answered, never what, and keeps an open list closed until it is asked for', () => {
    const html = (d: DialogueView, more: Record<string, unknown>) => renderToStaticMarkup(createElement(DialoguePanel,
      { view: view(d), logs: [], heroIds: [], cmd: (async () => null) as never, ...more }));
    const list = [{ hero: 'a', options: [{ ...opt('x') as object, text: 'Тайный ответ' } as never], vote: null }];
    const open = html(talk({ seats: list }), { host: true, shared: true });
    expect(open).toContain('party-uncover');
    expect(open).not.toContain('Тайный ответ');
    const given = html(talk({ voted: ['a'], offline: ['b'] }), { host: true, shared: true });
    expect(given).toContain('data-testid="party-voted"');
    expect(given).toContain('data-testid="party-without-b"');                       // by name, and only a question first
    expect(given).not.toContain('party-without-yes');
    expect(html(talk({ voted: ['a'] }), { host: true, shared: true })).not.toContain('party-without');
    expect(html(talk({ seats: list }), { heroIds: ['a'] })).toContain('Тайный ответ');    // the hero's own phone
  });

  it('nobody is offered to walk away from an event that speaks by itself, at none of its lines', () => {
    const html = (d: DialogueView) => renderToStaticMarkup(createElement(DialoguePanel, { view: view(d), logs: [], heroIds: ['a'], cmd: (async () => null) as never }));
    expect(html(talk())).toContain('dlg-leave');
    expect(html({ ...talk(), forced: true })).not.toContain('dlg-leave');
    expect(html({ ...talk({ mode: 'any', seats: [{ hero: 'a', options: [opt('x')], vote: null }] }), forced: true })).not.toContain('dlg-leave');
  });
});
