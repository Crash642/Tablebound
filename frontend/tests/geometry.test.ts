import { describe, expect, it } from 'vitest';
import fixture from '../../shared/fixtures/geometry_cases.json';
import {
  apply, distance, fitScale, homography, invert, mapToTable, mul, projectionMatrices,
  rescaleForOutput, translate, validateQuad, type MapPlacement, type Rotation,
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

describe('map placement (map px → table mm)', () => {
  for (const c of fixture.map_placement) {
    it(c.name, () => {
      const M = mapToTable(c.placement as MapPlacement);
      for (const p of c.points) {
        const t = apply(M, p.map);
        expect(t.x).toBeCloseTo(p.table.x, 6);
        expect(t.y).toBeCloseTo(p.table.y, 6);
      }
    });
  }

  it('pan does not change physical cell size (scale invariant)', () => {
    const base: MapPlacement = { map_cell_px: 140, cell_mm: 25.4, rotation: 0, center_mm: { x: 450, y: 250 }, anchor_map_px: { x: 700, y: 500 } };
    for (const rot of [0, 90, 180, 270] as Rotation[]) {
      for (const center of [{ x: 0, y: 0 }, { x: 333, y: -50 }]) {
        const M = mapToTable({ ...base, rotation: rot, center_mm: center });
        expect(distance(apply(M, { x: 100, y: 100 }), apply(M, { x: 240, y: 100 }))).toBeCloseTo(25.4, 9);
      }
    }
  });

  it('fit scale respects rotation', () => {
    expect(fitScale(2000, 1000, 0, 900, 500)).toBeCloseTo(0.45);
    expect(fitScale(2000, 1000, 90, 900, 500)).toBeCloseTo(0.25);
  });

  it('matrix inverse round trip', () => {
    const M = mul(mapToTable({ map_cell_px: 70, cell_mm: 32, rotation: 270, center_mm: { x: 10, y: 20 }, anchor_map_px: { x: 5, y: 7 } }), translate(3, 4));
    const Mi = invert(M)!;
    const p = { x: 123.4, y: -56.7 };
    expect(distance(apply(Mi, apply(M, p)), p)).toBeLessThan(1e-9);
  });
});
