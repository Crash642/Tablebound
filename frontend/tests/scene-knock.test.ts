/** B5.4: the knock of the watch is one and the same everywhere it is seen and heard: two blows 264 ms apart, the answer 715 ms after the second. */
import { readFileSync } from 'node:fs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { rooms9 } from '../src/game/scene/witches/engine/rooms';
import { settings9 } from '../src/game/scene/witches/engine/pose';
import { draw as dawn } from '../src/game/scene/witches/d10/dawn.mjs';

const pen = (): unknown => new Proxy({ canvas: { width: 1568, height: 1120 }, getTransform: () => ({ a: 1, b: 0, c: 0, d: 1, e: 0, f: 0 }), measureText: () => ({ width: 10 }), getImageData: () => ({ data: new Uint8ClampedArray(4) }) } as Record<string, unknown>, {
  get: (t, k: string) => t[k] ?? (/^create/.test(k) ? () => ({ addColorStop() {}, setTransform() {} }) : () => undefined),
  set: (t, k: string, v) => { t[k] = v; return true; },
});
const sheet = () => ({ width: 1568, height: 1120, getContext: () => pen() });
const bank = new Proxy({}, { get: (_, name) => ({ name: String(name), width: 100, height: 100 }), has: () => true });
beforeEach(() => { vi.stubGlobal('document', { createElement: sheet }); vi.stubGlobal('OffscreenCanvas', class { getContext() { return pen(); } }); vi.stubGlobal('Path2D', class {}); });
afterEach(() => { vi.unstubAllGlobals(); });

type Row = { code?: string; phase?: string; at: number };
const said = (JSON.parse(readFileSync(new URL('../../tools/scene/stage/witches_spoon/sounds.json', import.meta.url), 'utf8')) as { lines: Record<string, Row[]> }).lines;
const heard = (line: string, ...phases: string[]) => phases.map((p) => said[line].find((r) => r.phase === p)!.at);

/** The moments of the blows a small picture on the board makes, ms. */
const seen = (card: string, v: number, d: number): number[] => {
  const paint = rooms9(sheet() as unknown as HTMLCanvasElement, bank as never), beats = new Set<number>();
  for (let t = 0; t < d; t += .02) {
    const f = paint({ card, v, d, id: `${card}/${v}` } as never, t, { ...settings9({ publicOnly: true, order: [], env: false, particles: false, sheet: 'ground' } as never), go: true, now: {}, T: t, who: () => true } as never) as unknown as { events: [string, number][] };
    for (const [what, at] of f.events) if (what === 'knock') beats.add(Math.round(at * d * 1000));
  }
  return [...beats].sort((a, b) => a - b);
};

describe('the knock of the watch', () => {
  it.each([
    ['d:sp.dlg.h.fed#guard_0', 'HA09', 0, 6.1, ['guard1', 'guard2', 'HA09_0_reply']],
    ['d:sp.dlg.h.fed#guard_1', 'HA09', 1, 6.1, ['guard1', 'guard2']],
    ['d:sp.dlg.h.fed#shake_0', 'HA12', 0, 5.2, ['guard1', 'guard2']],
  ] as const)('%s: the picture and the sound strike together', (line, card, v, d, phases) => {
    const hit = seen(card, v, d), at = heard(line, ...phases);
    expect(hit).toHaveLength(phases.length);
    hit.forEach((ms, i) => { expect(Math.abs(ms - at[i])).toBeLessThanOrEqual(2); });
  });
  it.each([
    ['d:sp.dlg.c1.fed#knock_0', 'rim1', 'rim2', 'heel'], ['d:sp.dlg.h.fed#guard_0', 'guard1', 'guard2', 'HA09_0_reply'], ['d:sp.dlg.h.fed#shake_0', 'guard1', 'guard2', ''], ['o:sp.dlg.g.pot#on/knock#0', 'first', 'second', 'left'],
    ['o:sp.dlg.g.pot#on/knock#0', 'right1', 'right2', ''], ['d:sp.dlg.w.grove#ribbon_0', 'first', 'second', 'far1'], ['t:late/e_fin3#2', 'first', 'second', ''], ['t:late/e_fin4#3', 'first', 'second', ''],
    ['t:late/e_fin8#1', 'first', 'second', 'farAnswer'], ['t:late/e_fin9#1', 'spring1', 'spring2', 'behind'],
  ])('%s keeps its rhythm', (line, one, two, answer) => {
    const [a, b] = heard(line, one, two);
    expect(Math.abs(b - a - 264)).toBeLessThanOrEqual(2);
    if (answer) expect(Math.abs(heard(line, answer)[0] - b - 715)).toBeLessThanOrEqual(2);
  });
  it('the last winter of the eighth ending is told, not knocked', () => {
    expect(said['t:late/e_fin8#3'].some((r) => r.code)).toBe(false);
    const reply = (variant: string, ageMs: number) => (dawn(pen() as never, { variant, ageMs, nowMs: ageMs, still: false, assets: bank } as never) as unknown as { reply: number }).reply;
    expect(reply('fin8.1', 1500)).toBe(0);
    expect(reply('fin8.1', 1755)).toBeGreaterThan(.9);
    expect(reply('fin8.3', 1755)).toBe(0);
  });
});
