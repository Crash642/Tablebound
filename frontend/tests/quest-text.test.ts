import { describe, expect, it } from 'vitest';
import { questLines, saidIn } from '../src/game/questText';
import type { QuestView } from '../src/game/types';

// 0.3.3 §3: the same words are told once, nothing else is lost, a closed quest gives no orders
const Q = (extra: Partial<QuestView> = {}): QuestView => ({ id: 'q', name: 'Мельница у омута', status: 'active', ...extra });
const GOAL = { type: 'defeat', target: 'Коряга', count: 2, done: 1, instruction: null };

describe('the same thing said twice', () => {
  it('letter case, spaces and punctuation do not count', () => {
    expect(saidIn('Слева лодка и колесо, справа логово.', '  слева лодка  и колесо — справа логово ')).toBe(true);
    expect(saidIn('Договоритесь с хозяином лодки.', 'Договоритесь с хозяином лодки!')).toBe(true);
  });
  it('a whole sentence that is already there is a repeat, a word inside another one is not', () => {
    expect(saidIn('Фёдор ждёт на площади. Ворота справа вверху.', 'Ворота справа вверху')).toBe(true);
    expect(saidIn('Ищите спуск у лестницы.', 'лес')).toBe(false);
    expect(saidIn('Фёдор ждёт на площади.', 'Фёдор ждёт')).toBe(false);
  });
  it('a number, a sign and a «not» are other words', () => {
    expect(saidIn('Доска отнимет 2 ОЗ.', 'Доска отнимет 3 ОЗ.')).toBe(false);
    expect(saidIn('Сила 2', 'Сила −2')).toBe(false);
    expect(saidIn('Открывайте дверь.', 'Не открывайте дверь.')).toBe(false);
  });
});

describe('a quest card', () => {
  it('the description repeated by the hint is told once, as what to do', () => {
    const text = 'Слева лодка и колесо. Освободите петли на жернове.';
    expect(questLines(Q({ description: text, hint: text.toUpperCase() }), '')).toMatchObject({ description: '', hint: text.toUpperCase() });
  });
  it('a longer description keeps every word of its own; different texts both stay', () => {
    expect(questLines(Q({ description: 'Омут глубок. Идите к жернову.', hint: 'Идите к жернову.' }), '')).toMatchObject({ description: 'Омут глубок. Идите к жернову.', hint: '' });
    expect(questLines(Q({ description: 'Идите к жернову.', hint: 'Идите к жернову. Осторожно: 2 ОЗ.' }), '')).toMatchObject({ description: '', hint: 'Идите к жернову. Осторожно: 2 ОЗ.' });
    expect(questLines(Q({ description: 'Омут глубок.', hint: 'Идите к жернову.' }), 'Победить: Коряга')).toMatchObject({ description: 'Омут глубок.', hint: 'Идите к жернову.', goal: 'Победить: Коряга' });
  });
  it('a title told again as text is dropped; the progress outlives the goal\'s words', () => {
    expect(questLines(Q({ name: 'Победить: Коряга', description: 'Победить: коряга.', goal: GOAL }), 'Победить: Коряга'))
      .toMatchObject({ description: '', goal: '', progress: { done: 1, count: 2 } });
    expect(questLines(Q({ goal: { ...GOAL, count: 1 } }), 'x').progress).toBeNull();
  });
  it('a finished one: its outcome, no orders, the old text folded', () => {
    const done = Q({ status: 'done', description: 'Освободите петли.', hint: 'Освободите петли.', done_text: 'Петли пусты.', goal: { ...GOAL, done: 2 } });
    expect(questLines(done, 'Победить: Коряга')).toEqual({ active: false, goal: '', description: '', hint: '', result: 'Петли пусты.', past: 'Освободите петли.', progress: null });
    expect(questLines({ ...done, done_text: undefined }, '')).toMatchObject({ result: '', past: 'Освободите петли.' });
    expect(questLines({ ...done, done_text: 'Освободите петли' }, '')).toMatchObject({ result: 'Освободите петли', past: '' });
  });
  it('a failed or dropped one never shows the outcome of success', () => {
    for (const status of ['failed', 'abandoned']) {
      expect(questLines(Q({ status, description: 'Освободите петли.', hint: 'x', done_text: 'Петли пусты.' }), 'y'))
        .toMatchObject({ active: false, goal: '', hint: '', result: '', past: 'Освободите петли.' });
    }
  });
});
