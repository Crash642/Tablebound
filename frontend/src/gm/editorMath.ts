/**
 * GM editor math. Editor space (screen px of the GM viewport) NEVER feeds table or
 * projector math: everything the editor sends to the server is in map px.
 */
import type { Vec2 } from '../calibration/geometry';
import type { Grid } from '../shared/protocol';

export interface View {
  /** screen px per map px */
  z: number;
  tx: number;
  ty: number;
}

export const screenToMap = (v: View, p: Vec2): Vec2 => ({ x: (p.x - v.tx) / v.z, y: (p.y - v.ty) / v.z });
export const mapToScreen = (v: View, p: Vec2): Vec2 => ({ x: p.x * v.z + v.tx, y: p.y * v.z + v.ty });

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

/** Centre of the grid cell containing p (square grid). */
export function snapToCell(p: Vec2, g: Pick<Grid, 'map_cell_px' | 'origin_map_px'>): Vec2 {
  const c = g.map_cell_px;
  return {
    x: g.origin_map_px.x + (Math.floor((p.x - g.origin_map_px.x) / c) + 0.5) * c,
    y: g.origin_map_px.y + (Math.floor((p.y - g.origin_map_px.y) / c) + 0.5) * c,
  };
}

export function maybeSnap(p: Vec2, g: Grid): Vec2 {
  return g.kind === 'square' && g.snap ? snapToCell(p, g) : p;
}

export interface Measure {
  cells: number;
  units: number;
  unitName: string;
  /** Physical length on the table; null = the scene is not shown at true scale. */
  mm: number | null;
}

/** Ruler: map distance → grid cells, game units ("5 фт" per cell) and table mm. */
export function measure(a: Vec2, b: Vec2, g: Grid, mmPerMapPx: number, trueScale: boolean): Measure {
  const d = Math.hypot(b.x - a.x, b.y - a.y);
  const cells = d / g.map_cell_px;
  return { cells, units: cells * g.units_per_cell, unitName: g.unit_name, mm: trueScale ? d * mmPerMapPx : null };
}

export function formatMeasure(m: Measure): string {
  const r = (x: number) => (Math.round(x * 10) / 10).toString().replace('.', ',');
  const phys = m.mm === null ? 'не в масштабе' : m.mm >= 1000 ? `${r(m.mm / 1000)} м` : `${r(m.mm / 10)} см`;
  return `${r(m.cells)} кл · ${r(m.units)} ${m.unitName} · ${phys}`;
}

/**
 * Map-grid calibration by dragging across `cells` cells: returns the new cell size and an
 * origin aligned with the drag start (the GM starts at a grid-line crossing). null = too short.
 */
export function gridFromDrag(a: Vec2, b: Vec2, cells: number): { map_cell_px: number; origin_map_px: Vec2 } | null {
  if (!(cells >= 1) || !Number.isFinite(cells)) return null;
  const size = Math.max(Math.abs(b.x - a.x), Math.abs(b.y - a.y)) / cells;
  if (!(size > 2) || size > 2000) return null;
  const mod = (v: number) => ((v % size) + size) % size;
  return { map_cell_px: Math.round(size * 100) / 100, origin_map_px: { x: mod(a.x), y: mod(a.y) } };
}

/** Brush stroke thinning: add a point only when it moved at least a third of the radius. */
export function shouldAddPoint(last: Vec2 | undefined, p: Vec2, radius: number): boolean {
  return !last || Math.hypot(p.x - last.x, p.y - last.y) >= radius / 3;
}

/** Normalised rectangle from two corners. */
export function rectFrom(a: Vec2, b: Vec2) {
  return { x_map_px: Math.min(a.x, b.x), y_map_px: Math.min(a.y, b.y), w_map_px: Math.abs(b.x - a.x), h_map_px: Math.abs(b.y - a.y) };
}
