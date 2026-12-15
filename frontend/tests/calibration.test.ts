/**
 * §3.3 calibration & rendering math, all checkable on one monitor. These are VIRTUAL checks of
 * the math; they do not replace measuring the real projected image with a ruler.
 */
import { describe, expect, it } from 'vitest';
import { apply, distance, homography, mapToTable, validateQuad, type Vec2 } from '../src/calibration/geometry';
import { outputTransform } from '../src/renderer/ProjectionCanvas';
import { sceneMapToTable } from '../src/renderer/renderTable';
import { fitView, screenToMap, zoomAt } from '../src/gm/editorMath';
import type { Grid, Placement, ProjectionProfile } from '../src/shared/protocol';

const full = (w: number, h: number): Vec2[] => [{ x: 0, y: 0 }, { x: w, y: 0 }, { x: w, y: h }, { x: 0, y: h }];

function profile(over: Partial<ProjectionProfile> = {}): ProjectionProfile {
  return {
    id: 'p', name: 'p', table_w_mm: 900, table_h_mm: 500, output_w_px: 1920, output_h_px: 1080,
    corners_px: full(1920, 1080), physically_verified: false, ...over,
  };
}

/** px length of one 25.4 mm cell along x and y around a table point. */
function cellPx(H: NonNullable<ReturnType<typeof outputTransform>['tableToProj']>, at: Vec2, mm = 25.4) {
  const o = apply(H, at), x = apply(H, { x: at.x + mm, y: at.y }), y = apply(H, { x: at.x, y: at.y + mm });
  return { dx: distance(o, x), dy: distance(o, y) };
}

describe('devicePixelRatio', () => {
  it('same device pixels at dpr 1, 1.25, 2 give the identical transform (CSS size is irrelevant)', () => {
    const p = profile();
    const ref = outputTransform(p, 1920, 1080);
    for (const dpr of [1, 1.25, 1.5, 2]) {
      const css = { w: 1920 / dpr, h: 1080 / dpr };
      const t = outputTransform(p, Math.round(css.w * dpr), Math.round(css.h * dpr));
      expect(t.mismatch).toBe(false);
      expect(t.tableToProj).toEqual(ref.tableToProj);
    }
  });

  it('a hi-dpi window with MORE device pixels than the profile is flagged and rescaled uniformly', () => {
    const t = outputTransform(profile(), 3840, 2160);
    expect(t.mismatch).toBe(true);
    const c = cellPx(t.tableToProj!, { x: 450, y: 250 });
    expect(c.dx).toBeCloseTo(2 * (1920 / 900) * 25.4, 6);
  });
});

describe('aspect ratios and window resizing', () => {
  const outputs = [[1920, 1080], [1920, 1200], [1024, 768], [3840, 2160], [1080, 1920], [800, 801], [5000, 300]];
  for (const [w, h] of outputs) {
    it(`output ${w}×${h}: table fully inside, cells keep their aspect, matrix invertible`, () => {
      const p = profile();
      const t = outputTransform(p, w, h);
      expect(t.error).toBeNull();
      for (const c of [{ x: 0, y: 0 }, { x: 900, y: 0 }, { x: 900, y: 500 }, { x: 0, y: 500 }]) {
        const q = apply(t.tableToProj!, c);
        expect(q.x).toBeGreaterThanOrEqual(-1e-6);
        expect(q.x).toBeLessThanOrEqual(w + 1e-6);
        expect(q.y).toBeGreaterThanOrEqual(-1e-6);
        expect(q.y).toBeLessThanOrEqual(h + 1e-6);
      }
      const before = cellPx(outputTransform(p, 1920, 1080).tableToProj!, { x: 450, y: 250 });
      const after = cellPx(t.tableToProj!, { x: 450, y: 250 });
      expect(after.dx / after.dy).toBeCloseTo(before.dx / before.dy, 9);
      const back = apply(t.projToTable!, apply(t.tableToProj!, { x: 123, y: 321 }));
      expect(back.x).toBeCloseTo(123, 6);
      expect(back.y).toBeCloseTo(321, 6);
    });
  }

  it('a sequence of resizes never produces NaN', () => {
    for (let w = 320; w <= 4000; w += 397) for (let h = 240; h <= 3000; h += 311) {
      const t = outputTransform(profile(), w, h);
      expect(t.tableToProj!.every(Number.isFinite)).toBe(true);
    }
  });
});

describe('extreme perspective', () => {
  const keystone: Vec2[] = [{ x: 672, y: 80 }, { x: 1248, y: 80 }, { x: 1900, y: 1060 }, { x: 20, y: 1060 }];

  it('a strong keystone (top edge 30% of bottom) is valid and maps corners exactly', () => {
    expect(validateQuad(keystone, { w: 1920, h: 1080 }).ok).toBe(true);
    const t = outputTransform(profile({ corners_px: keystone }), 1920, 1080);
    const tbl = [{ x: 0, y: 0 }, { x: 900, y: 0 }, { x: 900, y: 500 }, { x: 0, y: 500 }];
    tbl.forEach((c, i) => {
      const q = apply(t.tableToProj!, c);
      expect(q.x).toBeCloseTo(keystone[i].x, 6);
      expect(q.y).toBeCloseTo(keystone[i].y, 6);
    });
  });

  it('straight table lines stay straight (homography preserves collinearity)', () => {
    const H = homography([{ x: 0, y: 0 }, { x: 900, y: 0 }, { x: 900, y: 500 }, { x: 0, y: 500 }], keystone)!;
    const pts = [0, 0.25, 0.5, 0.75, 1].map((s) => apply(H, { x: 900 * s, y: 250 }));
    const [a, b] = [pts[0], pts[4]];
    for (const p of pts) {
      const cross = (b.x - a.x) * (p.y - a.y) - (b.y - a.y) * (p.x - a.x);
      expect(Math.abs(cross) / distance(a, b)).toBeLessThan(1e-6);
    }
  });

  it('near-degenerate (almost a line) and bow-tie profiles are rejected, not rendered', () => {
    const flat = [{ x: 0, y: 500 }, { x: 1920, y: 500 }, { x: 1920, y: 500.01 }, { x: 0, y: 500.02 }];
    expect(outputTransform(profile({ corners_px: flat }), 1920, 1080).error).not.toBeNull();
    const bow = [keystone[0], keystone[1], keystone[3], keystone[2]];
    expect(outputTransform(profile({ corners_px: bow }), 1920, 1080).error).toBe('self_intersecting');
  });
});

describe('invalid profiles', () => {
  const cases: [string, Partial<ProjectionProfile>][] = [
    ['NaN corner', { corners_px: [{ x: NaN, y: 0 }, ...full(1920, 1080).slice(1)] }],
    ['three corners', { corners_px: full(1920, 1080).slice(0, 3) }],
    ['counter-clockwise order', { corners_px: [...full(1920, 1080)].reverse() }],
    ['huge coordinates', { corners_px: [{ x: -1e9, y: 0 }, ...full(1920, 1080).slice(1)] }],
  ];
  for (const [name, over] of cases) {
    it(`${name} → error, no matrix`, () => {
      const t = outputTransform(profile(over), 1920, 1080);
      expect(t.error).not.toBeNull();
      expect(t.tableToProj).toBeNull();
    });
  }
});

describe('physical scale under pan / zoom / rotation', () => {
  const grid: Grid = { kind: 'square', map_cell_px: 70, origin_map_px: { x: 0, y: 0 }, opacity: 0.5, color: '#000000', snap: true, units_per_cell: 5, unit_name: 'фт' };
  const base: Placement = { scale_mode: 'true', cell_mm: 25.4, rotation: 0, center_mm: { x: 450, y: 250 }, anchor_map_px: { x: 1050, y: 700 } };
  const scene = (pl: Placement) => ({ placement: pl, grid, map_w_px: 2100, map_h_px: 1400 });

  for (const rotation of [0, 90, 180, 270] as const) {
    for (const center of [{ x: 450, y: 250 }, { x: -300, y: 1200 }]) {
      it(`one cell = 25.4 mm at rotation ${rotation}°, centre ${center.x},${center.y}`, () => {
        const M = sceneMapToTable(scene({ ...base, rotation, center_mm: center }), profile());
        const a = apply(M, { x: 700, y: 700 }), b = apply(M, { x: 770, y: 700 }), c = apply(M, { x: 700, y: 770 });
        expect(distance(a, b)).toBeCloseTo(25.4, 9);
        expect(distance(a, c)).toBeCloseTo(25.4, 9);
      });
    }
  }

  it('GM editor zoom/pan never changes the table transform', () => {
    const pl = { ...base };
    const before = sceneMapToTable(scene(pl), profile());
    let v = fitView(2100, 1400, 1200, 800);
    const anchor = { x: 400, y: 300 };
    const m0 = screenToMap(v, anchor);
    v = zoomAt(zoomAt(v, anchor, 3), anchor, 0.7);
    const m1 = screenToMap(v, anchor);
    expect(m1.x).toBeCloseTo(m0.x, 9); // zoom keeps the point under the cursor
    expect(m1.y).toBeCloseTo(m0.y, 9);
    expect(sceneMapToTable(scene(pl), profile())).toEqual(before);
  });

  it('a different table size changes nothing about true-scale cells', () => {
    const M = sceneMapToTable(scene(base), profile({ table_w_mm: 1500, table_h_mm: 900 }));
    expect(distance(apply(M, { x: 0, y: 0 }), apply(M, { x: 70, y: 0 }))).toBeCloseTo(25.4, 9);
    expect(mapToTable({ ...base, map_cell_px: 70 })).toEqual(sceneMapToTable(scene(base), profile()));
  });

  it('fit mode is NOT true scale (and the UI must say so)', () => {
    const M = sceneMapToTable(scene({ ...base, scale_mode: 'fit' }), profile());
    expect(distance(apply(M, { x: 0, y: 0 }), apply(M, { x: 70, y: 0 }))).not.toBeCloseTo(25.4, 1);
  });
});
