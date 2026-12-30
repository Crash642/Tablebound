import { describe, expect, it } from 'vitest';
import ru from '../src/i18n/ru.json';
import en from '../src/i18n/en.json';
import { answerDue, logLine, mayAnswer, mayGoWithout, ownTalk } from '../src/game/panels';
import { hudState } from '../src/game/PlayerPanel';
import { isContest } from '../src/game/rolls';
import type { DialogueView, GameView, LogEntry, PartyQuestionView } from '../src/game/types';
import { sameAnswer, sameVote } from '../src/game/useGame';

// one question to the whole party: who answers, who waits, and what a repeated command may do
const opt = (id: string) => ({ id, text: id, available: true, risky: false } as never);
const talk = (party?: Partial<PartyQuestionView>): DialogueView => ({ session: 's', step: 4, npc: 'n', hero: 'a', private: false, awaiting_check: false, options: [opt('x')],
  ...(party ? { party: { mode: 'vote', heroes: ['a', 'b'], voted: [], seats: [], ...party } } : {}) });
const view = (d: DialogueView | null): GameView => ({ id: 'p', round: 1, turn: { side: 'heroes', active: 'a', order: [] }, heroes: [{ id: 'a', name: 'Мирон' }, { id: 'b', name: 'Дарко' }],
  enemies: [], npcs: [{ id: 'n', name: 'Катруся' }], world: { narrative: null, dialogue: d, challenges: [] }, pause: null, pending: null, outcome: null } as unknown as GameView);
const t = (k: string, p?: Record<string, string | number>) => `${k}${p ? JSON.stringify(p) : ''}`;

describe('a question to the whole party', () => {
  it('belongs to every hero who is asked, and is due until the own voice is given', () => {
    const d = talk({ voted: ['a'], seats: [{ hero: 'a', options: [opt('x')], vote: 'x' }] });
    expect([ownTalk(d, ['a']), ownTalk(d, ['b']), ownTalk(d, [])]).toEqual([true, true, false]);
    expect([answerDue(d, ['a']), answerDue(d, ['b']), answerDue(d, ['a', 'b'])]).toEqual([false, true, true]);
    expect(answerDue({ ...d, party: { ...d.party!, dispute: ['a', 'b'] } }, ['b'])).toBe(false);
    expect(mayAnswer(d, ['a'], false)).toBe(true);
    expect(mayAnswer(talk({}), [], true)).toBe(false);                       // a shared screen or the GM: nobody's list
    expect([ownTalk(talk(), ['a']), ownTalk(talk(), ['b'])]).toEqual([true, false]);      // an ordinary talk is as it was
  });

  it('the head of the screen asks for a voice, then names only those who are awaited', () => {
    const g = view(talk({ voted: ['a'] }));
    expect(hudState(g, ['b'], 'b', 'live', t as never).key).toBe('dialogue');
    const waits = hudState(g, ['a'], 'a', 'live', t as never);
    expect(waits.key).toBe('dialogue_wait');
    expect(waits.title).toContain('Дарко');
  });

  it('only a voice to the very same open question is sent again after somebody else was faster', () => {
    const p = { session: 's', step: 4, option: 'x', hero: 'b' };
    expect(sameVote(view(talk({ voted: ['a'] })), 'dialogue_choose', p)).toBe(true);
    expect(sameVote(view(talk({ voted: ['a'] })), 'dialogue_choose', { ...p, step: 3 })).toBe(false);
    expect(sameVote(view(talk({ mode: 'any' })), 'dialogue_choose', p)).toBe(false);
    expect(sameVote(view(talk()), 'dialogue_choose', p)).toBe(false);
    expect(sameVote(view(null), 'dialogue_choose', p)).toBe(false);
    expect(sameVote(view(talk({})), 'end_turn', p)).toBe(false);
  });

  it('«read» said by two phones at the same moment counts for both, and is never carried over to the next words', () => {
    const open = (more: object = {}) => ({ ...view(null), pause: { kind: 'narrative', id: 'p7', awaiting: ['b'], ...more } }) as GameView;
    const p = { hero: 'b', accept: true, pause: 'p7' };
    expect(sameAnswer(open(), 'ack', p)).toBe(true);
    expect(sameAnswer(open({ id: 'p8' }), 'ack', p)).toBe(false);                          // others went on: these words nobody here has read
    expect(sameAnswer(open({ awaiting: ['a'] }), 'ack', p)).toBe(false);                   // this answer is already there
    expect(sameAnswer(view(null), 'ack', p)).toBe(false);
    expect(sameAnswer(open(), 'ack', { hero: 'b', accept: true })).toBe(false);            // an answer that does not name its pause
    expect(sameAnswer(open({ awaiting: ['gm'] }), 'ack', { accept: true, pause: 'p7' })).toBe(true);
    expect(sameAnswer(open(), 'narrative_skip_wait', {})).toBe(false);
  });

  it('an answer to a call to go on is sent again only to the very same proposal', () => {
    const open = (proposal: string, awaiting = ['b']) => ({ ...view(null), pause: { kind: 'transition', id: 'p7', awaiting, proposal } }) as GameView;
    const p = { hero: 'b', accept: true, pause: 'p7', proposal: 'tr-2' };
    expect(sameAnswer(open('tr-2'), 'ack', p)).toBe(true);
    expect(sameAnswer(open('tr-3'), 'ack', p)).toBe(false);
    expect(sameAnswer(open('tr-2'), 'ack', { ...p, accept: false })).toBe(true);
    expect(sameAnswer(open('tr-2', ['a']), 'ack', p)).toBe(false);
    expect(sameAnswer(view(talk({ voted: ['a'] })), 'dialogue_choose', { session: 's', step: 4, option: 'x', hero: 'b' })).toBe(true);
  });

  it('goes on without one lost phone at a time, and never without everybody', () => {
    const p = (more: Partial<PartyQuestionView>) => talk({ heroes: ['a', 'b', 'c'], ...more }).party!;
    expect(mayGoWithout(p({ voted: ['a'] }))).toEqual([]);                          // everybody is connected
    expect(mayGoWithout(p({ voted: ['a'], offline: ['c'] }))).toEqual(['c']);
    expect(mayGoWithout(p({ voted: ['a', 'c'], offline: ['c'] }))).toEqual([]);     // the answer came meanwhile
    expect(mayGoWithout(p({ offline: ['c'], dispute: ['a', 'b'] }))).toEqual([]);
    expect(mayGoWithout(p({ heroes: ['c'], offline: ['c'] }))).toEqual([]);         // nobody else is left to decide
    expect(mayGoWithout(p({ mode: 'any', offline: ['c'] }))).toEqual([]);
    const out = talk({ heroes: ['a'], left_out: ['b'], seats: [{ hero: 'b', options: [opt('x')], vote: null }] });
    expect([ownTalk(out, ['b']), answerDue(out, ['b'])]).toEqual([true, true]);     // the phone that came back may answer
  });

  it('the journal tells the decision once, with one pair of quotes, and never as passed or failed', () => {
    const line = (kind: string, data: Record<string, unknown>) => logLine(view(null), { seq: 1, kind, data } as LogEntry, ((x: string) => ({ name: x })) as never, t as never);
    expect(line('dialogue_choice', { hero: 'a', text: '«Мы решили»' })).toBe('log.dialogue_said{"hero":"Мирон","text":"Мы решили"}');
    expect(line('dialogue_choice', { hero: 'a', text: 'Идти', party: 'majority' })).toContain('log.party_majority');
    expect(line('dialogue_dispute', { heroes: ['a', 'b'] })).toContain('Мирон, Дарко');
    expect(line('dialogue_vote', { hero: 'a', option: 'x' })).toBe('');
    expect([isContest({ kind: 'dispute' }), isContest({ kind: 'dialogue' })]).toEqual([true, false]);
    for (const c of [ru, en] as Record<string, string>[]) for (const how of ['agreed', 'majority', 'dispute']) expect(c[`log.party_${how}`]).toContain('{text}');
  });
});
