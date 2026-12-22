import { describe, expect, it } from 'vitest';
import type { Campaign, Issue, MapDef } from '../src/api/types';
import { issueName, named } from '../src/workshop/campaigns/issueName';

/** W28: «Переход t2: …», «Ловушка world_object.obval_soli.vzb4 …» tell a newcomer nothing; the author gave these things names. */
const c = {
  scenes: [
    { id: 'scene1', map_id: 'm', map_version: 1, name: 'Трактир Марфы', placements: [{ id: 'p1', ref: 'npc.marfa' }], narrative: [{ id: 'point1', name: 'У стойки', area: [], text_id: 'x' }] },
    { id: 'scene2', map_id: 'm', map_version: 1, name: 'Штольня', placements: [{ id: 'p1', ref: 'obj.trap.vzb4' }] },
  ],
  transitions: [{ id: 't2', from_scene: 'scene1', from_point: 'exit1', to_scene: 'scene2', to_point: 'entry1' }],
} as unknown as Campaign;
const cards: Record<string, string> = { 'npc.marfa': 'Марфа', 'obj.trap.vzb4': 'Обвал соли', 'obj.door': 'Дверь' };
const map = { objects: [{ id: 'o7', ref: 'obj.door' }] } as unknown as MapDef;
const name = (i: Partial<Issue>) => issueName(c, { level: 'warning', code: 'x', message: '', ...i } as Issue, (id) => cards[id], () => map);

describe('names in the check', () => {
  it('finds the name of a passage, a scene, a card, a placed thing and a story point', () => {
    expect(name({ ref: 't2' })).toBe('Трактир Марфы → Штольня');
    expect(name({ ref: 'scene2' })).toBe('Штольня');
    expect(name({ ref: 'obj.trap.vzb4' })).toBe('Обвал соли');
    expect(name({ ref: 'p1', scene: 'scene2' })).toBe('Обвал соли');       // the same placement id lives in two scenes
    expect(name({ ref: 'p1', scene: 'scene1' })).toBe('Марфа');
    expect(name({ ref: 'o7', scene: 'scene1' })).toBe('Дверь');
    expect(name({ ref: 'point1' })).toBe('У стойки');
    expect(name({ ref: 'flag.unknown' })).toBeNull();
    expect(name({})).toBeNull();
  });

  it('puts the name where the code stood, or gives it back when the text names nothing', () => {
    expect(named('Переход t2: его условие никогда не выполняется', 't2', 'А → Б').text).toBe('Переход «А → Б»: его условие никогда не выполняется');
    expect(named("door 'obj.door' never opens", 'obj.door', 'Дверь').text).toBe('door «Дверь» never opens');
    expect(named('Объект t22 и t2.', 't2', 'Б').text).toBe('Объект t22 и «Б».');
    expect(named('Название уже занято', 'npc.marfa', 'Марфа')).toEqual({ text: 'Название уже занято', rest: 'Марфа' });
    expect(named('Название уже занято', 'npc.marfa', null)).toEqual({ text: 'Название уже занято', rest: null });
  });
});
