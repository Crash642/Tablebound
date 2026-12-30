import { describe, expect, it } from 'vitest';
import { begin, begun, beginAlone, forget, recorded } from '../src/game/voiceOnce';

// B5.3 §3: one line is begun once in the room, whoever gets the packet and however often.
const note = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) }; };

describe('a line is begun once in the room', () => {
  it('the second window, the packet that comes again and the continued game stay silent', () => {
    const s = note();
    expect(begin('g', 'pause:p1:x', s)).toBe(true);
    expect(begin('g', 'pause:p1:x', s)).toBe(false);
    expect(begun('g', 'pause:p1:x', s)).toBe(true);
    expect(begin('g', 'pause:p2:y', s)).toBe(true);            // the next line
    expect(begin('other', 'pause:p2:y', s)).toBe(true);        // another game knows nothing of it
  });
  it('a line that could not be begun may be said by another window; a newer one is not taken off by it', () => {
    const s = note();
    begin('g', 'a', s);
    forget('g', 'a', s);
    expect(begin('g', 'a', s)).toBe(true);
    begin('g', 'b', s);
    forget('g', 'a', s);
    expect(begun('g', 'b', s)).toBe(true);
  });
  it('an earlier save says its own lines again', () => {
    const s = note();
    begin('g', 'a', s); begin('g', 'b', s);
    expect(begin('g', 'a', s)).toBe(true);
  });
  it('without a store every window speaks for itself', async () => {
    expect(begin('g', 'a', null)).toBe(true);
    expect(begun('g', 'a', null)).toBe(false);
    expect(await beginAlone('g', 'a')).toBe(true);
  });
  it('only recordings of lines are counted', () => {
    expect(['sp.v.c1', 'vt.0011', 'sp.s.fair', 'icon.x'].map(recorded)).toEqual([true, true, false, false]);
  });
});
