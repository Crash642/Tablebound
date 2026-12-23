import { describe, expect, it } from 'vitest';
import { t } from '../src/i18n';
import { goalLine, logLine, mayAnswer, questOrder } from '../src/game/panels';
import { buildRecap, currentGoal, underWay } from '../src/game/recap';
import type { ChronicleEntry, DialogueView, GameView, QuestView } from '../src/game/types';
import { contextKey } from '../src/game/useGame';

// 0.3.3 S4 (after a break), U1/U5 (who answers), U5 (an old refusal goes away), U11 (rewards named)
const E = (seq: number, kind: string, data: Record<string, unknown> = {}, scene = 'fair', round = 1): ChronicleEntry => ({ seq, kind, data, scene, round });
const names = (id: string) => ({ name: `<${id}>` } as never);
const Q = (id: string, extra: Partial<QuestView> = {}): QuestView => ({ id, name: id, status: 'active', optional: false, ...extra });
const view = (extra: Partial<GameView> = {}): GameView => ({
  id: 'p', round: 3, scene: { id: 'fair', name: 'Ярмарка' }, turn: { side: 'heroes', active: 'm', order: [], movement_left: 3 }, heroes: [{ id: 'm', name: 'Марта' }], enemies: [], npcs: [],
  objects: [], quests: [], chronicle: [], pause: null, pending: null, outcome: null, combat: false, ...extra,
} as unknown as GameView);
const SAID = { hero: 'm', npc: 'n', npc_name: 'Явдоха', text: 'Спросить о ложке' };

describe('S4: where the party left off', () => {
  it('names the last decision with its check, not the answer that only closed the window', () => {
    const v = view({ chronicle: [E(1, 'dialogue_choice', { ...SAID, text: 'Старый ответ' }), E(2, 'dialogue_choice', SAID), E(3, 'check', { actor: 'm', success: true }),
      E(4, 'dialogue_choice', { ...SAID, text: 'К карте', exit: true })] });
    expect(buildRecap(v, names, t).last).toEqual({ decision: true, where: null, text: 'Марта: «Спросить о ложке» (Явдоха) — проверка удалась' });
  });

  it('a check of the next answer is not credited to this one; another scene is named', () => {
    const v = view({ chronicle: [E(1, 'scene_entered', { scene: 'fair', name: 'Ярмарка' }), E(2, 'dialogue_choice', SAID), E(3, 'scene_entered', { scene: 'hut', name: 'Хата' }, 'hut')],
      scene: { id: 'hut', name: 'Хата' } as never });
    const last = buildRecap(v, names, t).last!;
    expect(last.text).not.toContain('проверка');
    expect(last.where).toBe('Ярмарка');
  });

  it('an old save without the words recalls its last telling event and invents nothing', () => {
    const old = view({ chronicle: [E(1, 'quest_started', { quest: 'q', name: 'Седьмая ложка' }), E(2, 'dialogue_choice', { hero: 'm', option: 'o1' })] });
    expect(buildRecap(old, names, t).last).toEqual({ decision: false, where: null, text: 'Новое задание: Седьмая ложка' });
    expect(buildRecap(view(), names, t).last).toBeNull();
  });

  it('the goal is the newest active main quest; a fresh game has nothing to recall', () => {
    const quests = [Q('a', { status: 'done' }), Q('b'), Q('c', { hint: 'Соберитесь у ворот' }), Q('d', { optional: true })];
    expect(currentGoal(quests)?.id).toBe('c');
    expect(buildRecap(view({ quests }), names, t).goal).toEqual({ name: 'c', progress: null });
    expect(currentGoal([Q('a', { status: 'done' })])).toBeNull();
    expect(underWay(view({ round: 1, chronicle: [E(1, 'started'), E(2, 'scene_entered'), E(3, 'quest_started')] }))).toBe(false);
    expect(underWay(view({ round: 1, chronicle: [E(1, 'interacted', { hero: 'm' })] }))).toBe(true);
  });
});

describe('§3: the recap reminds and gives nothing away', () => {
  it('the goal is the one taken last, whatever its code or the technical «optional»; a private motive comes after the party\'s', () => {
    const quests = [Q('z.first'), Q('m.stage', { optional: true, hint: 'У котла серебрится игла' }), Q('a.motive', { optional: undefined, secret: true })];
    const chronicle = [E(1, 'quest_started', { quest: 'z.first' }), E(5, 'quest_started', { quest: 'm.stage' }), E(9, 'quest_started', { quest: 'a.motive' })];
    expect(currentGoal(quests, chronicle)?.id).toBe('m.stage');
    expect(currentGoal([quests[2]], chronicle)?.id).toBe('a.motive');
    expect(JSON.stringify(buildRecap(view({ quests, chronicle }), names, t))).not.toContain('игла');
  });

  it('a foe or a find still ahead is not named by the goal; the progress is', () => {
    const goal = { type: 'defeat', target: 'Хозяин омута', count: 2, done: 1, instruction: null };
    expect(buildRecap(view({ quests: [Q('q', { goal })] }), names, t).goal).toEqual({ name: 'q', progress: { done: 1, count: 2 } });
  });

  it('whose bag a thing is in is told to its hero only: not to the shared map, not to another phone', () => {
    const chronicle = [E(1, 'quest_started', { quest: 'q', name: 'Долг' }), E(2, 'item_taken', { hero: 'm', items: ['bread'], item_names: { bread: 'Хлеб' }, object_name: 'Лавка' }),
      E(3, 'item_removed', { hero: 'm', item: 'bread', item_name: 'Хлеб' })];
    const text = (extra: Partial<GameView>) => buildRecap(view({ chronicle, ...extra }), names, t).last!.text;
    expect(text({ viewer: 'm' })).toContain('Хлеб');
    expect(text({})).toBe('Новое задание: Долг');
    expect(text({ viewer: 'b', actions_by_hero: { b: {} } as never })).toBe('Новое задание: Долг');
    expect(text({ actions_by_hero: { m: {}, b: {} } as never })).toContain('Хлеб');         // one screen for both heroes
  });
});

describe('S4: quests and journal lines', () => {
  it('what is still to be done comes first, otherwise the order stays', () => {
    expect(questOrder([Q('a', { status: 'done' }), Q('b'), Q('c', { status: 'failed' }), Q('d')]).map((q) => q.id)).toEqual(['b', 'd', 'a', 'c']);
  });

  it('a goal that says nothing by itself gives way to the hint', () => {
    const goal = { type: 'flag', target: null, count: 1, done: 0, instruction: null };
    expect(goalLine(Q('a', { goal, hint: 'Спросите мельника' }), t)).toBe('');
    expect(goalLine(Q('a', { goal }), t)).toBe('Найти способ завершить');
    expect(goalLine(Q('a', { goal: { ...goal, type: 'collect', target: 'Ложка', count: 7 }, hint: 'x' }), t)).toBe('Собрать: Ложка ×7');
  });

  it('a gain is named by the server, with what it was for; flags are no reward to announce', () => {
    const line = (kind: string, data: Record<string, unknown>) => logLine(view(), E(1, kind, data), names, t);
    expect(line('item_gained', { hero: 'm', item: 'sp.item.sleep', item_name: 'Сон-трава' })).toBe('Марта получает: Сон-трава');
    expect(line('item_gained', { hero: 'm', item: 'x', item_name: 'Кольцо', quest: 'q', quest_name: 'Долг' })).toBe('Марта получает за задание «Долг»: Кольцо');
    expect(line('quest_rewarded', { quest: 'q', quest_name: 'Долг', hero: 'm', given: 0 })).toBe('');
    expect(line('quest_rewarded', { quest: 'q', quest_name: 'Долг', hero: 'm', given: 2 })).toBe('Награду за задание «Долг» получает Марта');
    expect(line('quest_rewarded', { quest: 'q' })).toBe('Награда за задание «Задание» получена');        // an older save: never a raw id
    expect(line('dialogue_choice', { ...SAID, exit: true })).toBe('');
    expect(line('dialogue_ended', { reason: 'end' })).toBe('');
    expect(line('quest_progress', { quest: 'q', quest_name: 'Долг', progress: 1, count: 2 })).toContain('1 из 2');
    expect(line('quest_progress', { quest: 'q', quest_name: 'Долг', progress: 2, count: 2 })).toBe('');            // «done» says it
    expect(line('death', { character: 'm' })).toBe('Марта погибает');
  });
});

describe('U5: who may answer', () => {
  const d = { hero: 'm', private: false } as DialogueView;
  it('the speaking hero\'s own device; the GM in an open talk, never a secret answer', () => {
    expect(mayAnswer(d, ['m'], false)).toBe(true);
    expect(mayAnswer(d, ['b'], false)).toBe(false);
    expect(mayAnswer(d, [], true)).toBe(true);
    expect(mayAnswer({ ...d, private: true }, [], true)).toBe(false);
    expect(mayAnswer(d, [], true, { id: 'o', text: 'o', secret: true })).toBe(false);
    expect(mayAnswer(d, ['m'], false, { id: 'o', text: 'o', secret: true })).toBe(true);
  });

  it('a refusal lives as long as its circumstances', () => {
    const key = contextKey(view());
    expect(contextKey(view({ quests: [Q('new')] }))).toBe(key);
    for (const next of [view({ round: 4 }), view({ turn: { side: 'enemies', active: 'e' } as never }), view({ combat: true }),
      view({ world: { dialogue: { session: 'd1', step: 0 } } as never }), view({ outcome: 'victory' as never }), view({ scene: { id: 'hut' } as never })]) {
      expect(contextKey(next)).not.toBe(key);
    }
    expect(contextKey(view({ world: { dialogue: { session: 'd1', step: 0 } } as never }))).not.toBe(contextKey(view({ world: { dialogue: { session: 'd1', step: 1 } } as never })));
  });
});
