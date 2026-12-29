/** The teller's words at the lower edge of the shared screens, and the plane they lie in on a calibrated table. */
import { describe, expect, it } from 'vitest';
import { apply, projectionMatrices } from '../src/calibration/geometry';
import { planeTransform } from '../src/game/CalibratedTable';
import { eventText, pageMs, stripPlace, type StripPlace } from '../src/game/Subtitles';
import type { GameView } from '../src/game/types';

const t = (k: string, p?: Record<string, string | number>) => k + (p ? JSON.stringify(p) : '');
const view = (o: Record<string, unknown>) => ({ pause: null, outcome: null, world: {}, ...o }) as unknown as GameView;

describe('the words of a big event', () => {
  it('are the narration, the question of a transition or the end, and never a talk', () => {
    expect(eventText(view({ pause: { kind: 'narrative', text: 'Удар.' } }), t)).toBe('Удар.');
    expect(eventText(view({ pause: { kind: 'narrative' }, world: { narrative: { text: 'Точка.' } } }), t)).toBe('Точка.');
    expect(eventText(view({ pause: { kind: 'transition', to_scene_name: 'Мельница' } }), t)).toBe('play.pause.to_scene{"name":"Мельница"}');
    expect(eventText(view({ outcome: 'victory' }), t)).toBe('play.outcome.victory');
    expect(eventText(view({ world: { dialogue: { text: 'Личное слово' } } }), t)).toBeNull();
  });
  it('stay as long as they are read aloud, and no page is a flash', () => {
    expect(pageMs(280, 4, 0)).toBe(10000);
    expect(pageMs(10, 1, 0)).toBe(2600);
  });
  it('a page of two lines out of three is given two thirds of the time, and all the pages together the whole', () => {
    expect([0, 1].map((p) => pageMs(420, 3, p))).toEqual([20000, 10000]);
    for (const lines of [2, 3, 5, 8]) expect(Array.from({ length: Math.ceil(lines / 2) }, (_, p) => pageMs(1400, lines, p)).reduce((a, b) => a + b)).toBe(100000);
  });
});

describe('the place of the words', () => {
  // the table of 900 × 600 mm with the hill (14 × 10) on it: the numbers of the stand
  const w = 1350, h = 900, em = 22.5, cell = 88.4, box = { w, h, em }, at = (x: number, y: number) => ({ x: (w - 14 * cell) / 2 + x * cell, y: (h - 10 * cell) / 2 + y * cell, w: cell, h: cell });
  const hides = (p: StripPlace, f: { x: number; y: number; w: number; h: number }) => f.x < p.x1 * w && f.x + f.w > p.x0 * w && (p.edge === 'bottom' ? f.y + f.h > h - 9 - 3.4 * em : f.y < 9 + 3.4 * em);
  const wide = (p: StripPlace) => (p.x1 - p.x0) * w / em;
  const usual = stripPlace(box, [at(5, 7), at(6, 8)]);

  it('is the middle of the lower edge while nobody stands there', () => {
    expect([usual.edge, +((usual.x0 + usual.x1) / 2).toFixed(6), Math.round(wide(usual))]).toEqual(['bottom', .5, 46]);
  });

  it('gives way to a figure in the lowest row and stays at the same edge, wherever it stands', () => {
    for (let x = 0; x < 14; x++) {
      const p = stripPlace(box, [at(x, 9), at(5, 8)]);
      expect([x, p.edge, hides(p, at(x, 9)), wide(p) >= 20, p.x0 >= 0 && p.x1 <= 1]).toEqual([x, 'bottom', false, true, true]);
    }
    const both = stripPlace(box, [at(5, 9), at(6, 9), at(7, 9)]);
    expect([both.edge, both.x0 * w > at(7, 9).x + cell, wide(both) > 20]).toEqual(['bottom', true, true]);
  });

  it('goes to the upper edge only when the lower one is full', () => {
    const row = [2, 5, 8, 11].map((x) => at(x, 9)), p = stripPlace(box, row);
    expect([p.edge, Math.round(wide(p))]).toEqual(['top', 46]);
    const crowd = [...row, ...[2, 5, 8, 11].map((x) => at(x, 0))], q = stripPlace(box, crowd);
    expect([q, stripPlace(box, crowd)]).toEqual([usual, usual]);        // nowhere to go: the usual place, over somebody
  });

  it('is kept for the next telling while it is free, and left when somebody has come there', () => {
    const p = stripPlace(box, [at(6, 9)]);
    expect(stripPlace(box, [], p)).toEqual(p);
    expect(stripPlace(box, [at(10, 9)], p)).not.toEqual(p);
  });
});

describe('the plane of a calibrated table', () => {
  // the browser's own reading of matrix3d: columns, then the division by w
  const css = (m: string, [x, y]: [number, number]) => { const v = m.slice(9, -1).split(',').map(Number), w = v[3] * x + v[7] * y + v[15]; return [(v[0] * x + v[4] * y + v[12]) / w, (v[1] * x + v[5] * y + v[13]) / w]; };
  const corners = [[212, 96], [1748, 138], [1866, 1010], [88, 958]].map(([x, y]) => ({ x, y }));
  for (const [name, c] of [['0°', corners], ['180°', [...corners.slice(2), ...corners.slice(0, 2)]]] as const) for (const dpr of [1, 1.5]) {
    it(`lies on the table exactly like the board: ${name}, ${dpr} px in a CSS pixel`, () => {
      const table = { w: 900, h: 600 }, box = { w: 1333, h: 889 };
      const m = projectionMatrices({ table_w_mm: 900, table_h_mm: 600, output_w_px: 1920, output_h_px: 1080, corners_px: c } as never);
      if ('error' in m) throw new Error(String(m.error));
      const plane = planeTransform(m.tableToProjector, table, box, dpr);
      for (const [u, v] of [[0, 0], [1, 0], [1, 1], [0, 1], [.5, .97]]) {
        const p = apply(m.tableToProjector, { x: u * table.w, y: v * table.h }), [x, y] = css(plane, [u * box.w, v * box.h]);
        expect(Math.hypot(x - p.x / dpr, y - p.y / dpr)).toBeLessThan(.01);
      }
    });
  }
});
