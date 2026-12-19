// C-FTS-20: rows of the workshop list editors keep their React key when an earlier row is removed
import { describe, expect, it } from 'vitest';
import { createRowKeys } from '../src/workshop/forms/fields';

describe('createRowKeys', () => {
  it('keeps the keys of the rows after a removed one', () => {
    const rk = createRowKeys();
    const [a, b, c] = rk.keys('ops', 3);
    rk.drop('ops', 1);
    expect(rk.keys('ops', 2)).toEqual([a, c]);
    expect(b).not.toBe(c);
  });

  it('gives a new row a key never used before, also after a removal', () => {
    const rk = createRowKeys();
    const first = [...rk.keys('ops', 2)];
    rk.drop('ops', 0);
    const after = rk.keys('ops', 2);
    expect(after[0]).toBe(first[1]);
    expect(first).not.toContain(after[1]);
  });

  it('keeps separate lists apart', () => {
    const rk = createRowKeys();
    const nodes = [...rk.keys('nodes', 2)];
    const opts = rk.keys(`options:${nodes[0]}`, 2);
    expect(opts.some((k) => nodes.includes(k))).toBe(false);
    rk.drop('nodes', 0);
    expect(rk.keys('nodes', 1)).toEqual([nodes[1]]);
    expect(rk.keys(`options:${nodes[0]}`, 2)).toEqual(opts);
  });
});
