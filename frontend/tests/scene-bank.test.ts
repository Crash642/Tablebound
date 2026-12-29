/** The lists of pictures a scene holds. A turn told by a row of numbered pictures (the lid of the casket, the key in its lock) is
 * asked for by the share of the way it has gone, so any of the row may be wanted: one that is left out is an empty place on that frame. */
import { describe, expect, it } from 'vitest';
import art from '../src/game/scene/witches/art.json';

const use = art.use as Record<string, string[]>, banks = art.banks as Record<string, Record<string, string>>;
/** The rows of a list by their heads: `Kcap` → 0, 1, 2 … */
const rows = (names: string[]) => {
  const out: Record<string, number[]> = {};
  for (const k of names) { const m = /^(.*\D)(\d\d)$/.exec(k); if (m) (out[m[1]!] ??= []).push(+m[2]!); }
  return Object.entries(out).map(([head, n]) => ({ head, n: n.sort((a, b) => a - b) }));
};

describe('the lists of pictures', () => {
  it('hold every row of numbered pictures whole', () => {
    for (const [list, names] of Object.entries(use)) {
      for (const { head, n } of rows(names)) expect(n, `${list} ${head}`).toEqual(Array.from({ length: n.length }, (_, i) => n[0]! + i));
    }
  });
  it('hold the whole turn of the lid and of the key', () => {
    const below = rows(use['rooms/below']!);
    expect(below.find((r) => r.head === 'Kcap')!.n).toHaveLength(73);
    expect(below.find((r) => r.head === 'Kbit')!.n).toHaveLength(25);
  });
  it('hold the wolf Fedir\'s mother turns into at the mill', () => expect(use['field/mill']).toContain('wolf'));
  it('name only pictures their engine has', () => {
    for (const [list, names] of Object.entries(use)) expect(names.filter((k) => !banks[list.split('/')[0]!]![k]), list).toEqual([]);
  });
});
