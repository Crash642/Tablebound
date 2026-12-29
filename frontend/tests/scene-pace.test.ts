/** B5.1: an even pace on a weak card, the full one elsewhere. */
import { beforeEach, describe, expect, it } from 'vitest';
import { pace } from '../src/game/scene/witches/pace';

const run = (gaps: number[]) => { let t = 1000; pace.seen(t); for (const g of gaps) pace.seen(t += g); return pace.fps; };

describe('the pace of a large picture', () => {
  beforeEach(() => pace.reset());
  it('is 60 frames a second while they come in time', () => { expect(run(Array(60).fill(16.7))).toBe(60); });
  it('forgives a slow frame or two', () => { expect(run([16.7, 60, 16.7, 16.7, 45, ...Array(20).fill(16.7), 60])).toBe(60); });
  it('becomes even when frames come in bursts', () => { expect(run(Array(16).fill([5.6, 5.6, 5.6, 61]).flat())).toBe(34.6); });
  it('knows a weak card by the price of a scene', () => { pace.price(1); expect(pace.fps).toBe(60); pace.price(8); expect(pace.fps).toBe(34.6); });
  it('takes a rest for a rest, not for a slow frame', () => { expect(run(Array(12).fill(4000))).toBe(60); });
  it('is a whole number of refreshes on common screens, 33.4 ms at most', () => {
    const least = 1000 / 34.6 - 4;                      // SLACK_MS of the host
    for (const hz of [60, 75, 90, 120, 144, 165, 180, 240]) expect(Math.ceil(least / (1000 / hz) - 1e-6) * 1000 / hz).toBeLessThan(33.4);
  });
});
