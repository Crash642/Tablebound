/**
 * Map editor view maths (Workshop → Maps). Editor space (screen px of the viewport) NEVER feeds table or
 * projector math: everything the editor sends to the server is in map cells.
 */
import type { Vec2 } from '../../calibration/geometry';

export interface View {
  /** screen px per map px */
  z: number;
  tx: number;
  ty: number;
}

export const screenToMap = (v: View, p: Vec2): Vec2 => ({ x: (p.x - v.tx) / v.z, y: (p.y - v.ty) / v.z });

export const MIN_Z = 0.02;
export const MAX_Z = 16;

/** Zoom by `factor` keeping the map point under `at` (screen px) fixed. */
export function zoomAt(v: View, at: Vec2, factor: number): View {
  const z = Math.min(MAX_Z, Math.max(MIN_Z, v.z * factor));
  const m = screenToMap(v, at);
  return { z, tx: at.x - m.x * z, ty: at.y - m.y * z };
}

/** View that shows the whole map centred in a w×h viewport with a margin. */
export function fitView(mapW: number, mapH: number, w: number, h: number, margin = 24): View {
  const z = Math.max(MIN_Z, Math.min((w - 2 * margin) / mapW, (h - 2 * margin) / mapH));
  return { z, tx: (w - mapW * z) / 2, ty: (h - mapH * z) / 2 };
}
