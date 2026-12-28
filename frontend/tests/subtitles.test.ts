/** The teller's words at the lower edge of the shared screens, and the plane they lie in on a calibrated table. */
import { describe, expect, it } from 'vitest';
import { apply, projectionMatrices } from '../src/calibration/geometry';
import { planeTransform } from '../src/game/CalibratedTable';
import { eventText, pageMs } from '../src/game/Subtitles';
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
    expect(pageMs(280, 2)).toBe(10000);
    expect(pageMs(10, 1)).toBe(2600);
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
