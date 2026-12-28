/** What the shared computer draws when it plays a hero whose phone is gone. The sample is what the service really sends
 * (`backend/tests/play/test_private_roll.py` keeps `shared/fixtures/private_roll.json` equal to it). */
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import sample from '../../shared/fixtures/private_roll.json';
import type { GameView } from '../src/game/types';

vi.mock('../src/i18n', async (real) => {
  const m = await real<typeof import('../src/i18n')>();
  return { ...m, useT: () => m.t };
});
const { myHeroes, withHand } = await import('../src/game/heroes');
const { PhysicalRoll } = await import('../src/game/rolls');

const words = (html: string) => html.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
const form = (view: GameView, heroIds = ['ann']) => renderToStaticMarkup(createElement(PhysicalRoll, { view, heroIds, cmd: async () => null }));
const count = (html: string, re: RegExp) => (html.match(re) ?? []).length;
const at = (family: keyof typeof sample, i: 0 | 1) => sample[family][i] as unknown as GameView;

describe('a secret answer thrown on the shared computer', () => {
  it.each([['2d6', 2, 6], ['3d6', 3, 6], ['d20', 1, 20]] as const)('%s: exactly the dice of the rules, no number of its own', (family, n, sides) => {
    const view = withHand(at(family, 0));
    const html = form(view), text = words(html);
    expect(text).not.toMatch(/undefined|NaN|null/);
    expect(text).toContain(n === 1 ? 'Бросьте кубик (d20).' : `Бросьте ${n} кубика (d6).`);
    expect(text).toContain('сложность и бонус на общем экране не показаны');
    expect(text).not.toMatch(/Нужно|бонус героя|Интеллект|разговор/i);
    expect(count(html, /class="face-pick"/g)).toBe(n);
    expect(count(html, sides === 6 ? /data-testid="face-\d+-\d+"/g : /<input[^>]*max="20"/g)).toBe(sides === 6 ? n * 6 : 1);
    expect(words(form(view, ['bob']))).not.toMatch(/undefined|NaN|Бросьте/);        // nobody else throws them
  });

  it('an ordinary check still names the number to reach and the bonus', () => {
    const view = { pending: { check: 'c', hero: 'ann', kind: 'dialogue', stat: 'intellect', target: 8, modifier: -1, dice: '2d6' }, names: {}, heroes: [{ id: 'ann', name: 'Анна' }], enemies: [], npcs: [] } as unknown as GameView;
    expect(words(form(view))).toContain('Нужно 8, бонус героя −1.');
    const own = { ...view, my_pending: { check: 'c', kind: 'dialogue', stat: 'intellect', target: 9, modifier: 2, dice_count: 3, dice_sides: 6 }, pending: { check: 'c', hero: 'ann', private: true } } as unknown as GameView;
    expect(words(form(own))).toContain('Бросьте 3 кубика (d6). Нужно 9, бонус героя +2.');       // the phone of the owner knows all
  });

  it('after the throw the bag names the ordinary flask once and says nothing of the other', () => {
    for (const family of ['2d6', '3d6', 'd20'] as const) {
      const v = withHand(at(family, 1));
      expect(v.pending).toBeNull();
      expect(v.my_pending).toBeUndefined();
      expect(form(v)).toBe('');
      expect(myHeroes(v).map((h) => h.inventory)).toEqual([['pot.heal']]);
      expect(myHeroes(v)[0].item_options!.carried.map((e) => [e.item, e.count])).toEqual([['pot.heal', 1]]);
    }
  });
});
