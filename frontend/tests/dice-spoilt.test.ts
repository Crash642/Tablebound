/** B5.2: a sheet of the dice that comes with 200 and cannot be read. The roll goes on with the drawn dice; the next one has the real ones. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Pair } from '../src/game/dice/sheets';

type Sheets = typeof import('../src/game/dice/sheets');
let sheets: Sheets, asked: { url: string; how?: RequestInit }[], broken: (url: string, n: number) => boolean, times: Map<string, number>, open: number;
const LAST = 24;

beforeEach(async () => {
  vi.resetModules();
  asked = [];
  times = new Map();
  open = 0;
  broken = () => false;
  vi.stubGlobal('fetch', async (url: string, how?: RequestInit) => {
    const n = (times.get(url) ?? 0) + 1;
    times.set(url, n);
    asked.push({ url, how });
    return { ok: true, status: 200, blob: async () => ({ url, bad: broken(url, n) }) };
  });
  vi.stubGlobal('createImageBitmap', async (from: { bad?: boolean }) => {
    if (from.bad) throw new DOMException('The source image could not be decoded.', 'InvalidStateError');
    open++;
    return { close: () => { open--; } };
  });
  sheets = await import('../src/game/dice/sheets');
});
afterEach(() => vi.unstubAllGlobals());

const rest = async () => { for (let i = 0; i < 400; i++) await Promise.resolve(); };
const roll = async (still = false): Promise<Pair> => { const p = sheets.unpack('bone', [3, 5], still, () => {}); await rest(); return p; };
const last = (url: string) => url.includes(`bone${LAST}`);

describe('a broken sheet of the dice', () => {
  it('the roll that meets it is told, the two after it have the whole set, without a new page', async () => {
    broken = (url, n) => last(url) && n === 1;
    await sheets.prepare('bone');
    expect(sheets.isReady('bone')).toBe(true);
    expect((await roll()).failed).toBe(true);
    expect(sheets.isReady('bone')).toBe(true);
    for (const _ of [2, 3]) {
      const p = await roll();
      expect(p.failed).toBe(false);
      expect(p.cells.filter(Boolean)).toHaveLength(LAST + 1);
      p.close();
    }
    expect(asked).toHaveLength(2 * (LAST + 1));
    expect(asked.slice(LAST + 1).every((a) => a.how?.cache === 'reload')).toBe(true);      // not the broken copy of the browser
  });

  it('a sheet that stays broken is asked for once with every roll and never in a circle', async () => {
    broken = last;
    await sheets.prepare('bone');
    for (const k of [1, 2, 3]) {
      expect((await roll()).failed).toBe(true);
      expect(times.get([...times.keys()].find(last)!)).toBe(k + 1);
      await rest();
      expect(times.get([...times.keys()].find(last)!)).toBe(k + 1);
    }
  });

  it('two cards that meet it at once ask for one new set', async () => {
    broken = (url, n) => last(url) && n === 1;
    await sheets.prepare('bone');
    const [a, b] = [sheets.unpack('bone', [1, 1], false, () => {}), sheets.unpack('bone', [2, 6], true, () => {})];
    await rest();
    expect([a.failed, b.failed]).toEqual([true, true]);
    expect(times.get([...times.keys()].find(last)!)).toBe(2);
  });

  it('a card that is gone meanwhile still lets the broken set go', async () => {
    broken = (url, n) => last(url) && n === 1;
    await sheets.prepare('bone');
    const p = sheets.unpack('bone', [4, 4], false, () => {});
    p.close();
    await rest();
    expect(open).toBe(0);
    const next = await roll();
    expect(next.failed).toBe(false);
    next.close();
    expect(open).toBe(0);
  });

  it('one broken moment on the way does not stop the flight; the numbers of the end are there', async () => {
    broken = (url, n) => url.includes('bone10') && n === 1;
    await sheets.prepare('bone');
    const p = await roll();
    expect(p.failed).toBe(false);
    expect(p.cells[10]).toBeUndefined();
    expect(p.cells[LAST]).toBeDefined();
    expect((await roll()).cells[10]).toBeDefined();
  });

  it('only the set that broke is let go', async () => {
    broken = (url, n) => last(url) && n === 1;
    await Promise.all([sheets.prepare('bone'), sheets.prepare('magic')]);
    await roll();
    expect(asked.filter((a) => a.url.includes('magic'))).toHaveLength(LAST + 1);
  });
});
