import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { FRAME_MS, isPair, LAST, lay, lookOf, LOOKS, momentOf } from '../src/game/dice/cast';
import { sheetUrl } from '../src/game/dice/sheets';
import { TUMBLE_MS } from '../src/game/rollStage';
import ref from './fixtures/real-dice.json';

// B5.1: the accepted dice on the card of an open roll. The reference is not made of this code: the numbers were taken by running
// the function of the accepted page itself, the fingerprints of the sheets from the pictures inside that page.
const ART = fileURLToPath(new URL('../src/game/dice/art/', import.meta.url));

describe('the accepted dice', () => {
  it('are all here, byte for byte: 25 moments of every set', () => {
    for (const k of LOOKS) {
      const h = createHash('sha256');
      for (let i = 0; i <= LAST; i++) {
        expect(sheetUrl(k, i), `${k} ${i}`).toBeTruthy();
        h.update(readFileSync(`${ART}${k}${String(i).padStart(2, '0')}.webp`));
      }
      expect(h.digest('hex'), k).toBe(ref.sha[k]);
    }
  });

  it('fly and come to rest where they did on the accepted page', () => {
    for (const k of LOOKS) ref.moments.forEach((m, i) => ([0, 1] as const).forEach((side) => [1, 2, 3, 4, 5, 6].forEach((face) => {
      const d = lay(k, side, face, m), was = ref.lay[k][i][side][face - 1];
      [d.x, d.y, d.floor, d.bounce].forEach((v, n) => expect(v, `${k} ${side} ${face} ${m}`).toBeCloseTo(was[n], 4));
    })));
  });

  it('every ordered pair is drawn from the columns of its own faces, one row for each die', () => {
    for (const k of LOOKS) for (let a = 1; a <= 6; a++) for (let b = 1; b <= 6; b++) {
      const [p, q] = [lay(k, 0, a, LAST), lay(k, 1, b, LAST)];
      expect([p.col + 1, q.col + 1, p.row, q.row]).toEqual([a, b, 0, 1]);
      expect(q.x - p.x).toBeCloseTo(.9, 5);                    // side by side, on the ground
      expect(p.bounce + q.bounce).toBeCloseTo(0, 5);
    }
  });

  it('take as long as the roll is in the air; the last moment is only for a landed roll', () => {
    expect(LAST * FRAME_MS).toBe(TUMBLE_MS);
    expect([momentOf(-5, false), momentOf(0, false), momentOf(26, false), momentOf(599, false), momentOf(9999, false)]).toEqual([0, 0, 1, 23, 23]);
    expect(momentOf(0, true)).toBe(LAST);                      // real dice of the players, reduced motion: the faces at once
  });

  it('are for two d6 and nothing else', () => {
    expect(isPair([1, 6], 6)).toBe(true);
    for (const [faces, sides] of [[[3], 6], [[1, 2, 3], 6], [[17], 20], [[2, 5], 8], [[0, 3], 6], [[7, 1], 6], [[2.5, 1], 6], [[NaN, 1], 6]] as [number[], number][]) expect(isPair(faces, sides)).toBe(false);
  });

  it('are bone unless the computer says otherwise', () => {
    expect([undefined, null, '', 'glass', 'wood', 'magic'].map(lookOf)).toEqual(['bone', 'bone', 'bone', 'bone', 'wood', 'magic']);
  });
});
