import { describe, expect, it } from 'vitest';
import fixture from '../../shared/fixtures/geometry_cases.json';
import {
  apply, distance, homography, invert, mul, projectionMatrices,
  rescaleForOutput, translate, validateQuad,
} from '../src/calibration/geometry';

describe('projection (table mm → projector px)', () => {
  for (const c of fixture.projection_valid) {
    it(`maps points: ${c.name}`, () => {
      const m = projectionMatrices(c);
      if ('error' in m) throw new Error(m.error);
      for (const p of c.points) {
        const out = apply(m.tableToProjector, p.table);
        expect(out.x).toBeCloseTo(p.px.x, 6);
        expect(out.y).toBeCloseTo(p.px.y, 6);
        const back = apply(m.projectorToTable, out);
        expect(distance(back, p.table)).toBeLessThan(1e-6);
      }
    });
  }

  for (const c of fixture.projection_invalid) {
    it(`rejects ${c.name} with ${c.error}`, () => {
      const m = projectionMatrices({ table_w_mm: 900, table_h_mm: 500, output_w_px: 1920, output_h_px: 1080, corners_px: c.corners_px });
      expect('error' in m && m.error).toBe(c.error);
    });
  }

  it('rejects NaN corners', () => {
    expect(validateQuad([{ x: 0, y: 0 }, { x: NaN, y: 0 }, { x: 1, y: 1 }, { x: 0, y: 1 }], { w: 10, h: 10 }).error).toBe('non_finite');
  });

  it('returns null for a singular system', () => {
    expect(homography(Array(4).fill({ x: 0, y: 0 }), [{ x: 0, y: 0 }, { x: 1, y: 0 }, { x: 1, y: 1 }, { x: 0, y: 1 }])).toBeNull();
  });

  it('rescale keeps corners proportional for 1280×720 output', () => {
    const c = fixture.projection_valid[1];
    const m = projectionMatrices(c);
    if ('error' in m) throw new Error(m.error);
    const H = rescaleForOutput(m.tableToProjector, c, { w: 1280, h: 720 });
    const p = apply(H, { x: 900, y: 500 });
    expect(p.x).toBeCloseTo((1820 * 2) / 3, 6);
    expect(p.y).toBeCloseTo((1030 * 2) / 3, 6);
  });

  it('rescale to an odd window aspect is uniform and centred (cells stay square)', () => {
    const c = fixture.projection_valid[0];
    const m = projectionMatrices(c);
    if ('error' in m) throw new Error(m.error);
    const ratio = (M: typeof m.tableToProjector) => {
      const a = apply(M, { x: 0, y: 0 }), b = apply(M, { x: 25.4, y: 0 }), d = apply(M, { x: 0, y: 25.4 });
      return distance(a, b) / distance(a, d);
    };
    const H = rescaleForOutput(m.tableToProjector, c, { w: 1000, h: 1000 });
    expect(ratio(H)).toBeCloseTo(ratio(m.tableToProjector), 9); // cell aspect preserved
    const a = apply(H, { x: 0, y: 0 });
    expect(a.y).toBeCloseTo((1000 - 1080 * (1000 / 1920)) / 2, 6);
  });
});
