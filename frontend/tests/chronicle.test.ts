import { describe, expect, it } from 'vitest';
import { logLine } from '../src/game/panels';
import type { GameView, LogEntry } from '../src/game/types';

// D23: journal lines are human text; internal kinds never surface as raw identifiers
const view = {
  heroes: [{ id: 's1.h1', name: 'Ари' }], enemies: [], npcs: [{ id: 's1.npc', name: 'Страж' }], objects: [],
  quests: [{ id: 'q1', title: 'Найти ключ' }],
} as unknown as GameView;
const t = (k: string, p?: Record<string, string | number>) => `${k}${p ? JSON.stringify(p) : ''}`;
const nameOf = (ref: string) => ({ name: ref }) as never;
const line = (kind: string, data: Record<string, unknown>) => logLine(view, { seq: 1, kind, data } as LogEntry, nameOf, t);

describe('chronicle lines', () => {
  it('hides unknown kinds instead of printing them', () => {
    expect(line('ability_cooldown_tick', {})).toBe('');
  });
  it('shows the narrated words, not their id', () => {
    expect(line('narrative', { text_id: 'intro', text: 'Туман сгущается.' })).toBe('Туман сгущается.');
    expect(line('narrate', { text_id: 'x' })).toBe('');
  });
  it('names quests and characters', () => {
    expect(line('quest_progress', { quest: 'q1', progress: 1, count: 3 })).toBe('log.quest_progress{"name":"Найти ключ","n":1,"of":3}');
    expect(line('dialogue_started', { hero: 's1.h1', npc: 's1.npc' })).toContain('"npc":"Страж"');
  });
});

// audit-2 P2: every answer to a pause names that pause; a transition answer names its exact proposal
describe('ackBinding', () => {
  it('binds a transition answer to the proposal shown (hero view or GM data)', async () => {
    const { ackBinding } = await import('../src/game/panels');
    expect(ackBinding({ id: 't1', kind: 'transition', proposal: 'tr-2' })).toEqual({ pause: 't1', proposal: 'tr-2' });
    expect(ackBinding({ id: 't1', kind: 'transition', data: { proposal: 'tr-3' } })).toEqual({ pause: 't1', proposal: 'tr-3' });
    expect(ackBinding({ id: 'n.intro', kind: 'narrative' })).toEqual({ pause: 'n.intro' });
  });
});

// audit-2 follow-up: resting at full health has its own journal line; the dialogue line needs no grammatical case
describe('journal wording', () => {
  it('a heal that did nothing says health is already full', () => {
    expect(line('interaction_result', { hero: 's1.h1', object: 'campfire', changed: [], effects: [], hp_full: ['s1.h1'] }))
      .toBe('log.result_hp_full{"who":"Ари"}');
  });
  it('the Russian dialogue line does not inflect the NPC name', async () => {
    const ru = (await import('../src/i18n/ru.json')).default as Record<string, string>;
    expect(ru['log.dialogue_started']).not.toMatch(/ с \{npc\}/);
    expect(ru['log.dialogue_started'].replace('{hero}', 'Ари').replace('{npc}', 'Механический ворон'))
      .toBe('Разговор: Ари — Механический ворон');
  });
});

// night task §2: a roll card names what the check was about — an adversary, an ally it was made on, the partner
describe('checkTitle', () => {
  it('names the adversary, the ally and the conversation partner', async () => {
    const { checkTitle } = await import('../src/game/rolls');
    const tr = (k: string) => `«${k.split('.').pop()}»`;
    expect(checkTitle(view, { kind: 'attack', against: 's1.npc' }, tr)).toBe('«attack»: Страж');
    expect(checkTitle(view, { kind: 'revive', on: 's1.h1', who_names: { 's1.h1': 'Ари' } }, tr)).toBe('«revive»: Ари');
    expect(checkTitle(view, { kind: 'dialogue', npc: 's1.npc', npc_name: 'Страж' }, tr)).toBe('«dialogue»: Страж');
  });
});
