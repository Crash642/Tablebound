import { describe, expect, it } from 'vitest';
import { sfxFor, sfxVolume } from '../src/game/sfx';

const e = (kind: string, data: Record<string, unknown> = {}) => ({ seq: 1, kind, data });

describe('§8 game sound effects', () => {
  it('follow only server-confirmed results', () => {
    expect(sfxFor(e('check', { success: true }))).toBe('roll');
    expect(sfxFor(e('check', { success: true, crit: true }))).toBe('success');
    expect(sfxFor(e('check', { success: false }))).toBe('fail');
    expect(sfxFor(e('damage'))).toBe('hit');
    expect(sfxFor(e('heal'))).toBe('heal');
    expect(sfxFor(e('heal', { amount: 2 }))).toBe('heal');
    expect(sfxFor(e('heal', { amount: 0 }))).toBeNull();          // B5.3: nobody was healed, nothing rings
    expect(sfxFor(e('item_gained'))).toBe('item');
    expect(sfxFor(e('quest_done'))).toBe('quest');
    expect(sfxFor(e('outcome', { outcome: 'defeat' }))).toBe('defeat');
    expect(sfxFor(e('outcome', { outcome: 'victory' }))).toBe('victory');
    expect(sfxFor(e('move'))).toBeNull();
    expect(sfxFor(e('narrate'))).toBeNull();          // speech has its own channel
  });
  it('play at master × «Эффекты», silent when muted', () => {
    expect(sfxVolume({ master: 0.5, sfx: 0.5 })).toBeCloseTo(0.25);
    expect(sfxVolume({ master: 1, sfx: 1, muted: true })).toBe(0);
    expect(sfxVolume({ master: 0, sfx: 1 })).toBe(0);
    expect(sfxVolume({ master: 3, sfx: 3 })).toBe(1);
  });
});
