/**
 * Coordinate model (see docs/ARCHITECTURE.md §3):
 *   map space       — source image pixels (map px)
 *   table space     — physical table plane in millimetres, origin = top-left of the measured rectangle
 *   projector space — physical output pixels (device px) of the display surface
 *   editor space    — GM viewport; never feeds into table/projector math
 *
 * Pure functions only: no DOM, no React. Mirrored in backend/app/domain/geometry.py;
 * both are checked against shared/fixtures/geometry_cases.json.
 */

export interface Vec2 {
  x: number;
  y: number;
}

/** Row-major 3×3 matrix [a,b,c, d,e,f, g,h,i]; maps (x,y,1) column vectors. */
export type Mat3 = readonly [number, number, number, number, number, number, number, number, number];

export const IDENTITY: Mat3 = [1, 0, 0, 0, 1, 0, 0, 0, 1];

export function mul(a: Mat3, b: Mat3): Mat3 {
  const r: number[] = new Array(9).fill(0);
  for (let i = 0; i < 3; i++)
    for (let j = 0; j < 3; j++)
      for (let k = 0; k < 3; k++) r[i * 3 + j] += a[i * 3 + k] * b[k * 3 + j];
  return r as unknown as Mat3;
}

export function det(m: Mat3): number {
  const [a, b, c, d, e, f, g, h, i] = m;
  return a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g);
}

export function invert(m: Mat3): Mat3 | null {
  const [a, b, c, d, e, f, g, h, i] = m;
  const D = det(m);
  if (!Number.isFinite(D) || Math.abs(D) < 1e-12) return null;
  const inv = [
    e * i - f * h, c * h - b * i, b * f - c * e,
    f * g - d * i, a * i - c * g, c * d - a * f,
    d * h - e * g, b * g - a * h, a * e - b * d,
  ].map((v) => v / D);
  return inv.every(Number.isFinite) ? (inv as unknown as Mat3) : null;
}

export function apply(m: Mat3, p: Vec2): Vec2 {
  const w = m[6] * p.x + m[7] * p.y + m[8];
  return { x: (m[0] * p.x + m[1] * p.y + m[2]) / w, y: (m[3] * p.x + m[4] * p.y + m[5]) / w };
}

export const translate = (tx: number, ty: number): Mat3 => [1, 0, tx, 0, 1, ty, 0, 0, 1];
export const scale = (sx: number, sy = sx): Mat3 => [sx, 0, 0, 0, sy, 0, 0, 0, 1];

/** Rotation by a multiple of 90° (exact, no float drift). Positive = clockwise on screen (y down). */
export function rotateQuarter(deg: 0 | 90 | 180 | 270): Mat3 {
  const [c, s] = { 0: [1, 0], 90: [0, 1], 180: [-1, 0], 270: [0, -1] }[deg];
  return [c, -s, 0, s, c, 0, 0, 0, 1];
}

/**
 * Homography mapping src[i] → dst[i] for four point pairs (DLT with h33 = 1,
 * Gaussian elimination with partial pivoting). Returns null when singular.
 */
export function homography(src: readonly Vec2[], dst: readonly Vec2[]): Mat3 | null {
  if (src.length !== 4 || dst.length !== 4) return null;
  const A: number[][] = [];
  for (let k = 0; k < 4; k++) {
    const { x, y } = src[k];
    const { x: u, y: v } = dst[k];
    A.push([x, y, 1, 0, 0, 0, -u * x, -u * y, u]);
    A.push([0, 0, 0, x, y, 1, -v * x, -v * y, v]);
  }
  const n = 8;
  for (let col = 0; col < n; col++) {
    let piv = col;
    for (let r = col + 1; r < n; r++) if (Math.abs(A[r][col]) > Math.abs(A[piv][col])) piv = r;
    if (Math.abs(A[piv][col]) < 1e-12) return null;
    [A[col], A[piv]] = [A[piv], A[col]];
    for (let r = 0; r < n; r++) {
      if (r === col) continue;
      const f = A[r][col] / A[col][col];
      for (let c = col; c <= n; c++) A[r][c] -= f * A[col][c];
    }
  }
  const h = A.map((row, i) => row[n] / row[i]);
  const m = [...h, 1];
  return m.every(Number.isFinite) ? (m as unknown as Mat3) : null;
}

// ---------------------------------------------------------------------------
// Quad validation (calibration corners)
// ---------------------------------------------------------------------------

export type QuadError =
  | 'not_four_points'
  | 'non_finite'
  | 'out_of_range'
  | 'degenerate'
  | 'self_intersecting'
  | 'not_convex'
  | 'wrong_order'
  | 'singular';

export interface QuadCheck {
  ok: boolean;
  error?: QuadError;
}

const cross = (o: Vec2, a: Vec2, b: Vec2) => (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);

function segmentsIntersect(p1: Vec2, p2: Vec2, p3: Vec2, p4: Vec2): boolean {
  const d1 = cross(p3, p4, p1), d2 = cross(p3, p4, p2), d3 = cross(p1, p2, p3), d4 = cross(p1, p2, p4);
  return d1 * d2 < 0 && d3 * d4 < 0;
}

/**
 * Corners must be ordered TL, TR, BR, BL of the table rectangle, i.e. clockwise
 * on a y-down screen (positive signed area). `bounds` limits coordinates to a
 * generous margin around the output so typos (e.g. 19200) are rejected.
 */
export function validateQuad(q: readonly Vec2[], bounds: { w: number; h: number }, minArea = 100): QuadCheck {
  if (q.length !== 4) return { ok: false, error: 'not_four_points' };
  if (!q.every((p) => Number.isFinite(p.x) && Number.isFinite(p.y))) return { ok: false, error: 'non_finite' };
  const mx = bounds.w * 2, my = bounds.h * 2;
  if (!q.every((p) => p.x >= -mx && p.x <= bounds.w + mx && p.y >= -my && p.y <= bounds.h + my))
    return { ok: false, error: 'out_of_range' };
  // Self-intersection first: a symmetric "bow tie" (swapped corners) has zero signed
  // area and would otherwise be reported as merely degenerate.
  if (segmentsIntersect(q[0], q[1], q[2], q[3]) || segmentsIntersect(q[1], q[2], q[3], q[0]))
    return { ok: false, error: 'self_intersecting' };
  let area2 = 0;
  for (let i = 0; i < 4; i++) {
    const a = q[i], b = q[(i + 1) % 4];
    area2 += a.x * b.y - b.x * a.y;
  }
  if (Math.abs(area2 / 2) < minArea) return { ok: false, error: 'degenerate' };
  const signs = [0, 1, 2, 3].map((i) => Math.sign(cross(q[i], q[(i + 1) % 4], q[(i + 2) % 4])));
  if (signs.some((s) => s === 0) || !signs.every((s) => s === signs[0])) return { ok: false, error: 'not_convex' };
  if (signs[0] < 0) return { ok: false, error: 'wrong_order' };
  return { ok: true };
}

// ---------------------------------------------------------------------------
// Projection profile: table (mm) → projector (device px)
// ---------------------------------------------------------------------------

export interface ProjectionGeometry {
  /** Measured physical rectangle on the table, mm. */
  table_w_mm: number;
  table_h_mm: number;
  /** Output surface resolution in device pixels. */
  output_w_px: number;
  output_h_px: number;
  /** Where the table rectangle corners TL, TR, BR, BL appear, in output device px. */
  corners_px: Vec2[];
}

export function tableCorners(g: { table_w_mm: number; table_h_mm: number }): Vec2[] {
  return [
    { x: 0, y: 0 },
    { x: g.table_w_mm, y: 0 },
    { x: g.table_w_mm, y: g.table_h_mm },
    { x: 0, y: g.table_h_mm },
  ];
}

export interface ProjectionMatrices {
  tableToProjector: Mat3;
  projectorToTable: Mat3;
}

export function projectionMatrices(g: ProjectionGeometry): ProjectionMatrices | { error: QuadError } {
  const check = validateQuad(g.corners_px, { w: g.output_w_px, h: g.output_h_px });
  if (!check.ok) return { error: check.error! };
  const H = homography(tableCorners(g), g.corners_px);
  const Hi = H && invert(H);
  if (!H || !Hi) return { error: 'singular' };
  return { tableToProjector: H, projectorToTable: Hi };
}

/**
 * When the real output size differs from the profile's, fit the profile frame into
 * the actual output with a UNIFORM scale, centred (letterbox), so shapes and cell
 * squareness survive an odd window aspect. The profile is then flagged "needs
 * verification" because physical scale is no longer guaranteed.
 */
export function rescaleForOutput(H: Mat3, profile: { output_w_px: number; output_h_px: number }, actual: { w: number; h: number }): Mat3 {
  const s = Math.min(actual.w / profile.output_w_px, actual.h / profile.output_h_px);
  const ox = (actual.w - profile.output_w_px * s) / 2, oy = (actual.h - profile.output_h_px * s) / 2;
  return mul(translate(ox, oy), mul(scale(s), H));
}

// ---------------------------------------------------------------------------
// Map placement: map (px) → table (mm)
// ---------------------------------------------------------------------------

export type Rotation = 0 | 90 | 180 | 270;

export interface MapPlacement {
  /** Map pixel size of one grid cell (from map calibration). */
  map_cell_px: number;
  /** Physical size of one cell on the table (true scale), mm. */
  cell_mm: number;
  rotation: Rotation;
  /** Table position (mm) of the map point `anchor_map_px`. Panning changes this. */
  center_mm: Vec2;
  /** Map point that sits at center_mm, usually the image centre. */
  anchor_map_px: Vec2;
}

export function mmPerMapPx(p: Pick<MapPlacement, 'map_cell_px' | 'cell_mm'>): number {
  return p.cell_mm / p.map_cell_px;
}

export function mapToTable(p: MapPlacement): Mat3 {
  return mul(
    translate(p.center_mm.x, p.center_mm.y),
    mul(mul(rotateQuarter(p.rotation), scale(mmPerMapPx(p))), translate(-p.anchor_map_px.x, -p.anchor_map_px.y)),
  );
}

/** Scale (mm per map px) that fits a rotated map entirely into the table — "fit to table" mode, NOT true scale. */
export function fitScale(mapW: number, mapH: number, rotation: Rotation, tableW: number, tableH: number): number {
  const [w, h] = rotation % 180 === 0 ? [mapW, mapH] : [mapH, mapW];
  return Math.min(tableW / w, tableH / h);
}

export function distance(a: Vec2, b: Vec2): number {
  return Math.hypot(a.x - b.x, a.y - b.y);
}

export const MM_PER_INCH = 25.4;
