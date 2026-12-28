/** A line that only the one who plays the hero answers (`own`): the Game Master hears it like everybody else. */
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import type { DialogueView, GameView } from '../src/game/types';

vi.mock('../src/i18n', async (real) => {
  const m = await real<typeof import('../src/i18n')>();
  return { ...m, useT: () => m.t };
});
const { DialoguePanel, mayAnswer } = await import('../src/game/panels');

const words = (html: string) => html.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
const count = (html: string, re: RegExp) => (html.match(re) ?? []).length;

describe('the hero\'s own word', () => {
  const o = (id: string, text: string) => ({ id, text, available: true, risky: false });
  const talk = (more: Partial<DialogueView> = {}) => ({ session: 's', step: 4, npc: 'n', hero: 'a', private: false, awaiting_check: false, forced: true, speaker: 'Чёрный', text: 'Он ждёт.',
    options: [o('strike', 'Ударить'), o('lower', 'Опустить оружие')], ...more }) as DialogueView;
  const view = (d: DialogueView) => ({ id: 'p', mode: 'gm', heroes: [{ id: 'a', name: 'Мирон' }, { id: 'b', name: 'Дарко' }], enemies: [], npcs: [{ id: 'n', name: 'Чёрный', ref: 'x' }], names: {},
    world: { narrative: null, dialogue: d, challenges: [] }, pause: null, pending: null, outcome: null }) as unknown as GameView;
  const panel = (d: DialogueView, heroIds: string[], gm: boolean) => renderToStaticMarkup(createElement(DialoguePanel, { view: view(d), logs: [], heroIds, gm, cmd: async () => null }));

  it('the Game Master reads the question and has nothing to press until the hero is handed over', () => {
    const own = talk({ own: true });
    expect([mayAnswer(own, [], true), mayAnswer(own, ['a'], true), mayAnswer(own, ['a'], false), mayAnswer(own, ['b'], false)]).toEqual([false, true, true, false]);
    const asked = panel(own, [], true);
    expect(asked).not.toContain('<button');
    expect(words(asked)).toMatch(/Ударить.*Опустить оружие/);
    expect(words(asked)).toContain('Мирон');
    expect(count(panel(own, ['a'], true), /<button/g)).toBe(2);
    expect(count(panel(own, ['a'], false), /<button/g)).toBe(2);
    expect(panel(own, ['b'], false)).not.toContain('<button');
  });

  it('every other open talk is answered by the Game Master as before', () => {
    expect(count(panel(talk(), [], true), /<button/g)).toBe(2);
    expect(mayAnswer(talk({ private: true }), [], true)).toBe(false);
  });
});
