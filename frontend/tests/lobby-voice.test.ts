/** P0 of the first evening with 0.4.0: a lobby that saw no recordings wrote «text» into the game, and it stayed silent for good. */
import { describe, expect, it } from 'vitest';
import { voiceChoice } from '../src/game/Lobby';
import { voicedIn } from '../src/game/sound/useGameSound';
import type { GameView } from '../src/game/types';

const game = (voice: string | undefined, sound: unknown) => ({ id: 'p', table: { voice }, sound }) as unknown as GameView;

describe('the choice between the voice and the text', () => {
  it('is kept only where there is something to choose', () => {
    expect(voiceChoice('voice', { voiced: 1331, points: 1331 })).toBe('voice');
    expect(voiceChoice('text', { voiced: 1331, points: 1331 })).toBe('text');
    expect(voiceChoice('text', { voiced: 0, points: 1331 })).toBeUndefined();
    expect(voiceChoice('text')).toBeUndefined();
  });
  it('left open follows the recordings; a chosen text stays a text', () => {
    expect(voicedIn(game(undefined, { pack: 'a' }), 'solo', 'p')).toBe(true);
    expect(voicedIn(game(undefined, { pack: 'a', silent: true }), 'solo', 'p')).toBe(false);
    expect(voicedIn(game('text', { pack: 'a' }), 'solo', 'p')).toBe(false);
    expect(voicedIn(game(undefined, { pack: 'a' }), 'gm', 'p')).toBe(false);
  });
});
