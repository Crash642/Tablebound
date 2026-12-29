/** B5.1: the seventh blow comes out of the cauldron of the map by one camera. */
import { describe, expect, it } from 'vitest';
import { HILL } from '../src/game/scene/witches/engine/own';

// the cauldron of the map (D10.2: middle, rim) and the painted one of the close picture (measured in the painting)
const MAP = { x: 840, y: 504, rim: 195 }, BIG = { x: 780, y: 568, rim: 420 }, POT = [MAP.x, MAP.y, MAP.rim];
const MARKS = [-26, 15, 62, 116, 164, 211, 269];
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
