import { describe, expect, it } from 'vitest';
import { standingWords } from '../src/game/panels';
import { voiceState } from '../src/api/v2';
import type { GameView, LogEntry } from '../src/game/types';

const at = (image: string) => ({ scene: { image } }) as unknown as GameView;
const log = (...kinds: string[]) => kinds.map((kind, seq) => ({ seq, kind, data: { text: `${kind} ${seq}` } }) as LogEntry);

describe('the words left under the map', () => {
  it('forgets the barrel once Fedor has been spoken to', () => {
    expect(standingWords(at('sp.map.fair.n33.bg'), log('narrative'))).toBe('narrative 0');
    expect(standingWords(at('sp.map.fair.n33.bg'), log('narrative', 'dialogue_started', 'dialogue_ended'))).toBeNull();
    expect(standingWords(at('sp.map.fair.n33.bg'), log('narrative', 'dialogue_started', 'narrative'))).toBe('narrative 2');
  });
  it('leaves the other campaigns as they were', () => {
    expect(standingWords(at('sk.map.gate'), log('narrative', 'dialogue_started', 'dialogue_ended'))).toBe('narrative 0');
  });
});

describe('the voiceover of the start form', () => {
  it('tells none, a part and all of it apart, also of an older server', () => {
    expect([undefined, { voiced: 0, points: 9 }, { voiced: 4, points: 9 }, { voiced: 9, points: 9 }, { voiced: 4, points: 9, state: 'partial' as const }].map(voiceState))
      .toEqual(['none', 'none', 'partial', 'full', 'partial']);
  });
});
