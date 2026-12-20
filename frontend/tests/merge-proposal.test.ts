import { describe, expect, it } from 'vitest';
import { mergeProposal } from '../src/workshop/content/balance';

// 0.3.2 §5 «исправление сервера не применяется» / «не потерять отрицательные модификаторы и связи»: the server's
// proposal is merged into the draft field by field; a shallow merge used to replace the whole body/effect.
const thug = {
  id: 'enemy.bandit.thug', kind: 'enemy', name: 'Громила', subtype: 'bandit', role: 'brute', campaign_bound: true,
  media: { icon: 'abc' }, description: 'Текст автора',
  body: {
    stats: { strength: 3, dexterity: 2, intellect: 0, endurance: 2, perception: 2, luck: -1 }, hp: 40,
    attacks: [{ name: 'Удар дубинкой', stat: 'strength', range: 1, damage: 9, accuracy: -1, on_hit: ['effect.stun.minor'] },
      { name: 'Пинок', stat: 'dexterity', range: 1, damage: 1, accuracy: 0, on_hit: [] }],
    abilities: ['ability.taunt'],
  },
};
const proposal = {
  subtype: 'bandit', role: 'minion', campaign_bound: false,
  body: { stats: { strength: 3, dexterity: 2, intellect: 0, endurance: 2, perception: 2, luck: 0 }, hp: 8,
    attacks: [{ name: 'Удар', stat: 'strength', range: 1, damage: 3, accuracy: 0, on_hit: [] }], abilities: [] },
  threat: 0.251,
};

describe('mergeProposal', () => {
  it('applies every proposed number to its own field', () => {
    const m = mergeProposal(thug, proposal) as typeof thug & { threat: number };
    expect(m.body.hp).toBe(8);
    expect(m.body.attacks[0].damage).toBe(3);
    expect(m.body.stats.luck).toBe(0);
    expect(m.threat).toBe(0.251);
    expect(m.role).toBe('minion');          // the role the author asked the proposal for
  });
  it('keeps the links a proposal leaves empty: on-hit effects and abilities', () => {
    const m = mergeProposal(thug, proposal) as typeof thug;
    expect(m.body.attacks[0].on_hit).toEqual(['effect.stun.minor']);
    expect(m.body.abilities).toEqual(['ability.taunt']);
  });
  it('keeps what the proposal does not name: the second attack with its own numbers, attack names', () => {
    const m = mergeProposal(thug, proposal) as typeof thug;
    expect(m.body.attacks).toHaveLength(2);
    expect(m.body.attacks[1]).toEqual(thug.body.attacks[1]);
    expect(m.body.attacks[0].name).toBe('Удар дубинкой');
  });
  it('never changes identity, text or media', () => {
    const m = mergeProposal(thug, proposal) as typeof thug;
    expect(m.id).toBe(thug.id);
    expect(m.campaign_bound).toBe(true);
    expect(m.media).toEqual({ icon: 'abc' });
    expect(m.description).toBe('Текст автора');
  });
  it('a nested correction (effect potency) keeps the rest of the effect — negative modifiers included', () => {
    const eff = { kind: 'effect', id: 'effect.weak', name: 'Слабость', effect: { canonical: 'weak', polarity: 'debuff', modifiers: { strength: -2 }, duration: 2, potency: 5 } };
    const m = mergeProposal(eff, { effect: { potency: 2 } }) as typeof eff;
    expect(m.effect).toEqual({ ...eff.effect, potency: 2 });
    expect(m.effect.modifiers.strength).toBe(-2);
  });
  it('does not mutate the draft', () => {
    const copy = JSON.parse(JSON.stringify(thug));
    mergeProposal(thug, proposal);
    expect(thug).toEqual(copy);
  });
});
