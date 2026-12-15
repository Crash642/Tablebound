import { describe, expect, it } from 'vitest';
import { outputTransform } from '../src/renderer/ProjectionCanvas';
import { flatProfile } from '../src/play/flat';
import type { ProjectionProfile } from '../src/shared/protocol';

const calibrated: ProjectionProfile = {
  id: 'p', name: 'стол', table_w_mm: 900, table_h_mm: 500, output_w_px: 1920, output_h_px: 1080,
  corners_px: [{ x: 120, y: 60 }, { x: 1800, y: 90 }, { x: 1760, y: 1040 }, { x: 150, y: 1000 }],
  physically_verified: true,
} as ProjectionProfile;

describe('single-monitor flat profile (G1.4)', () => {
  it('keeps the table, fills the frame with the table aspect and leaves the calibration object untouched', () => {
    const f = flatProfile(calibrated, 1600);
    expect(f.output_w_px).toBe(1600);
    expect(f.output_h_px).toBe(Math.round((1600 * 500) / 900));
    expect(f.table_w_mm).toBe(900);
    expect(f.corners_px).toEqual([{ x: 0, y: 0 }, { x: 1600, y: 0 }, { x: 1600, y: 889 }, { x: 0, y: 889 }]);
    expect(calibrated.corners_px[0]).toEqual({ x: 120, y: 60 });
  });

  it('maps table corners exactly onto the frame corners (no keystone on the monitor)', () => {
    const f = flatProfile(calibrated, 1600);
    const t = outputTransform(f, f.output_w_px, f.output_h_px);
    expect(t.error).toBeNull();
    const H = t.tableToProj!;
    const apply = (x: number, y: number) => {
      const w = H[6] * x + H[7] * y + H[8];
      return [(H[0] * x + H[1] * y + H[2]) / w, (H[3] * x + H[4] * y + H[5]) / w];
    };
    for (const [[x, y], [u, v]] of [[[0, 0], [0, 0]], [[900, 0], [1600, 0]], [[900, 500], [1600, 889]], [[450, 250], [800, 444.5]]] as const) {
      const [pu, pv] = apply(x, y);
      expect(pu).toBeCloseTo(u, 6);
      expect(pv).toBeCloseTo(v, 6);
    }
  });
});
