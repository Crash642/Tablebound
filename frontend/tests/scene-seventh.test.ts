/** B5.1: the seventh blow comes out of the cauldron of the map by one camera; whoever stands before a mark lets it be seen. */
import { describe, expect, it } from 'vitest';
import { HILL } from '../src/game/scene/witches/engine/own';
import { beforeMark, MARK_R, MARKS, openMarks } from '../src/game/scene/witches/paint/field';

// the cauldron of the map (D10.2: middle, rim) and the painted one of the close picture (measured in the painting)
const MAP = { x: 840, y: 504, rim: 195 }, BIG = { x: 780, y: 568, rim: 420 }, POT = [MAP.x, MAP.y, MAP.rim];
const FRAME = 1 / 60, times = Array.from({ length: 37 }, (_, i) => i * FRAME);
/** where a point of the board and a point of the close picture are on the screen at `t` */
const board = (t: number, x: number, y: number) => { const c = HILL.near(t, POT); return [c.x + (x - c.x) * c.k, c.y + (y - c.y) * c.k]; };
const close = (t: number, x: number, y: number) => { const c = HILL.near(t, POT); return [c.x + (x - c.x) * c.z, c.y + (y - c.y) * c.z]; };

describe('the camera of the seventh blow', () => {
  it('begins on the map as it lies', () => {
    const [x, y] = board(0, 100, 200);
    expect([x, y]).toEqual([100, 200]);
    const [mx, my] = close(0, BIG.x, BIG.y);
    expect(Math.hypot(mx - MAP.x, my - MAP.y)).toBeLessThan(.01);
  });
  it('keeps the two rims on each other in every frame: one middle, one radius', () => {
    for (const t of times) {
      const c = HILL.near(t, POT), a = board(t, MAP.x, MAP.y), b = close(t, BIG.x, BIG.y);
      expect(Math.hypot(a[0] - b[0], a[1] - b[1])).toBeLessThan(.01);
      expect(Math.abs(MAP.rim * c.k - BIG.rim * c.z)).toBeLessThan(.01);
    }
  });
  it('has the marks where the map has them, and the mother strikes from above in both', () => {
    const deg = HILL.at.map((a) => Math.round(a * 180 / Math.PI)).sort((p, q) => p - q);
    expect(deg).toEqual([...MARKS].sort((p, q) => p - q));
    expect(Math.round(HILL.at[6] * 180 / Math.PI)).toBe(MARKS[6]);
  });
  it('comes closer without a jump, never back, and goes on into the picture', () => {
    let last = HILL.near(0, POT).z, step = 0;
    for (let t = FRAME; t < 2.3; t += FRAME) {
      const z = HILL.near(t, POT).z, d = z - last;
      expect(d).toBeGreaterThanOrEqual(-1e-9);
      expect(Math.abs(d - step)).toBeLessThan(.006);
      last = z; step = d;
    }
    expect(last).toBeCloseTo(1, 5);
  });
  it('shows one rim after 70 ms: the close picture is there in full, within its rim at least', () => {
    for (const t of times.filter((x) => x >= .07)) {
      const [r, , a] = HILL.lead(t);
      expect(a).toBe(1);
      expect(r).toBeGreaterThan(BIG.rim + 15);
    }
    expect(HILL.lead(0)[2]).toBe(0);
  });
});

describe('a hero before a mark', () => {
  it('lets the sixth blow be seen on (6,3) and is whole again when it is told', () => {
    expect(beforeMark(6, .46, [[6, 3]])).toEqual([{ x: 6, y: 3, a: .26 }]);
    expect(beforeMark(6, 0, [[6, 3]])).toEqual([]);
    expect(beforeMark(6, 1.31, [[6, 3]])).toEqual([]);
  });
  it('leaves the mark itself open for as long as the marks are counted, told or not', () => {
    const [q] = openMarks([[6, 3]]);
    expect(q).toMatchObject({ x: 6, y: 3, a: 1 });
    // the middle of the round place is the middle of the sixth mark
    expect(Math.hypot((6 + q.see![0]) * 112 - (840 + MARK_R * Math.cos(MARKS[5] * Math.PI / 180)), (3 + q.see![1]) * 112 - (504 + MARK_R * Math.sin(MARKS[5] * Math.PI / 180)))).toBeLessThan(.01);
    expect(openMarks([[6, 3]], beforeMark(6, .46, [[6, 3]]))[0].a).toBe(.26);
    // whoever stands on the next cell and reaches over it gives way too; a cell without a mark stays whole
    expect(openMarks([[5, 3]])).toHaveLength(1);
    expect(openMarks([[2, 5]])).toEqual([]);
  });
  it('is asked only where he covers the mark that is struck', () => {
    expect(beforeMark(6, .46, [[8, 5], [6, 5], [7, 5]])).toEqual([]);
    expect(beforeMark(1, .46, [[6, 3]])).toEqual([]);
    for (let n = 1; n <= 7; n++) {
      const a = MARKS[n - 1] * Math.PI / 180, x = 840 + MARK_R * Math.cos(a), y = 504 + MARK_R * Math.sin(a), at: [number, number] = [Math.floor(x / 112), Math.floor(y / 112)];
      const off = Math.hypot((at[0] + .5) * 112 - x, (at[1] + .5) * 112 - y);
      expect(beforeMark(n, .46, [at]).length).toBe(off < 66 ? 1 : 0);
    }
  });
});
