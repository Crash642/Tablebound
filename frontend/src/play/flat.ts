import type { ProjectionProfile, PublicState } from '../shared/protocol';

/**
 * Single-monitor play: the SAME production renderer, fed a virtual straight output whose
 * corners are the full frame and whose aspect equals the table. The real calibration
 * stays untouched on the server; this is only how the table is drawn in the play window.
 */
export function flatProfile(p: ProjectionProfile, outW: number): ProjectionProfile {
  const w = Math.max(320, Math.round(outW));
  const h = Math.max(240, Math.round((w * p.table_h_mm) / p.table_w_mm));
  return {
    ...p,
    output_w_px: w,
    output_h_px: h,
    corners_px: [{ x: 0, y: 0 }, { x: w, y: 0 }, { x: w, y: h }, { x: 0, y: h }],
  };
}

export function flatTable(t: PublicState | null, outW: number): PublicState | null {
  return t && { ...t, projection: flatProfile(t.projection, outW) };
}
