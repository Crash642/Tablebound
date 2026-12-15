/**
 * Pass 1: draw everything in TABLE SPACE (mm) onto a 2D canvas at k px/mm.
 * Pass 2 (warp.ts) maps that texture onto projector pixels via the calibration homography.
 * Nothing here knows about the projector, the GM viewport or CSS sizes.
 */
import { apply, fitScale, mapToTable, type Mat3 } from '../calibration/geometry';
import type { ProjectionProfile, PublicScene, PublicState } from '../shared/protocol';

const MAX_TEX = 4096;

/** Table-canvas resolution: ~1 texel per output pixel, capped to a safe texture size. */
export function tablePxPerMm(p: ProjectionProfile): number {
  const k = Math.max(p.output_w_px / p.table_w_mm, p.output_h_px / p.table_h_mm);
  return Math.min(k, MAX_TEX / p.table_w_mm, MAX_TEX / p.table_h_mm);
}

/** map px → table mm for a scene; "fit" mode replaces the physical cell scale (not true scale!). */
export function sceneMapToTable(scene: Pick<PublicScene, 'placement' | 'grid' | 'map_w_px' | 'map_h_px'>, p: ProjectionProfile): Mat3 {
  const pl = scene.placement;
  if (pl.scale_mode === 'fit') {
    const s = fitScale(scene.map_w_px, scene.map_h_px, pl.rotation, p.table_w_mm, p.table_h_mm);
    return mapToTable({ ...pl, map_cell_px: 1, cell_mm: s });
  }
  return mapToTable({ ...pl, map_cell_px: scene.grid.map_cell_px });
}

function setMat(ctx: CanvasRenderingContext2D, k: number, m: Mat3) {
  // canvas setTransform(a,b,c,d,e,f): x' = a·x + c·y + e ; y' = b·x + d·y + f (map→table is affine)
  ctx.setTransform(k * m[0], k * m[3], k * m[1], k * m[4], k * m[2], k * m[5]);
}

export interface TableImages {
  map: HTMLImageElement | null;
  /** RGBA fog overlay for the CURRENT fog version (opaque = hidden); null = not loaded yet. */
  fog: HTMLImageElement | null;
}

/** Static table layer. The map is never drawn while its fog is enabled but not loaded (no flash of hidden areas). */
export function renderTable(canvas: HTMLCanvasElement, state: PublicState | null, images: TableImages): void {
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.fillStyle = '#000';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  if (!state || state.blackout) return;
  const p = state.projection;
  const k = canvas.width / p.table_w_mm;
  const sc = state.scene;
  if (sc && images.map && (!sc.fog.enabled || images.fog)) drawScene(ctx, k, sc, p, images.map, sc.fog.enabled ? images.fog : null);
  if (state.test_pattern) drawTestPattern(ctx, k, p);
  ctx.setTransform(1, 0, 0, 1, 0, 0);
}

function drawScene(ctx: CanvasRenderingContext2D, k: number, scene: PublicScene, p: ProjectionProfile, img: HTMLImageElement, fog: HTMLImageElement | null) {
  const M = sceneMapToTable(scene, p);
  setMat(ctx, k, M);
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(img, 0, 0, scene.map_w_px, scene.map_h_px);

  const g = scene.grid;
  if (g.kind === 'square' && g.opacity > 0) {
    drawGrid(ctx, scene, 0.5 / Math.hypot(M[0], M[3])); // 0.5 mm physical line width
  }
  if (fog) {
    ctx.imageSmoothingEnabled = true; // the mask is lower-res: smooth edges instead of blocks
    ctx.drawImage(fog, 0, 0, scene.map_w_px, scene.map_h_px);
  }
  ctx.setTransform(k, 0, 0, k, 0, 0); // tokens: physical size in table mm regardless of map scale
  for (const t of scene.tokens) {
    const c = apply(M, t.pos_map_px);
    drawToken(ctx, c.x, c.y, t.size_mm, t.color, t.label);
  }
}

/** Grid lines in MAP space; `lineWidth` in map px. Shared by the projector and the GM editor. */
export function drawGrid(ctx: CanvasRenderingContext2D, scene: Pick<PublicScene, 'grid' | 'map_w_px' | 'map_h_px'>, lineWidth: number) {
  const g = scene.grid;
  if (g.kind !== 'square' || g.opacity <= 0) return;
  ctx.save();
  ctx.globalAlpha = g.opacity;
  ctx.strokeStyle = g.color;
  ctx.lineWidth = lineWidth;
  ctx.beginPath();
  const c = g.map_cell_px;
  const x0 = g.origin_map_px.x - Math.floor(g.origin_map_px.x / c) * c;
  const y0 = g.origin_map_px.y - Math.floor(g.origin_map_px.y / c) * c;
  for (let x = x0; x <= scene.map_w_px + 1e-6; x += c) {
    ctx.moveTo(x, 0);
    ctx.lineTo(x, scene.map_h_px);
  }
  for (let y = y0; y <= scene.map_h_px + 1e-6; y += c) {
    ctx.moveTo(0, y);
    ctx.lineTo(scene.map_w_px, y);
  }
  ctx.stroke();
  ctx.restore();
}

/** A token disc of `diameter` units in the current transform (mm on the table). */
export function drawToken(ctx: CanvasRenderingContext2D, x: number, y: number, diameter: number, color: string, label: string, dashed = false) {
  const r = diameter / 2;
  ctx.save();
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fillStyle = color;
  ctx.globalAlpha = dashed ? 0.5 : 1;
  ctx.fill();
  ctx.globalAlpha = 1;
  ctx.lineWidth = Math.max(0.6, diameter * 0.06);
  ctx.strokeStyle = '#fff';
  if (dashed) ctx.setLineDash([diameter * 0.15, diameter * 0.1]);
  ctx.stroke();
  if (label) {
    ctx.setLineDash([]);
    ctx.font = `bold ${Math.max(3.5, diameter * 0.22)}px sans-serif`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    ctx.lineWidth = Math.max(0.5, diameter * 0.05);
    ctx.strokeStyle = '#000';
    ctx.fillStyle = '#fff';
    ctx.strokeText(label, x, y + r + diameter * 0.06);
    ctx.fillText(label, x, y + r + diameter * 0.06);
  }
  ctx.restore();
}

const CORNER_COLORS = ['#ff4d4d', '#4dff6a', '#4d8cff', '#ffd84d'];
export const CORNER_LABELS = ['1 ЛВ', '2 ПВ', '3 ПН', '4 ЛН'];
export { CORNER_COLORS };

/** Calibration pattern in mm: 10/50 mm grid, numbered corners, 100 mm ruler, 5 × 25.4 mm cells. */
export function drawTestPattern(ctx: CanvasRenderingContext2D, k: number, p: ProjectionProfile) {
  const W = p.table_w_mm, H = p.table_h_mm;
  ctx.setTransform(k, 0, 0, k, 0, 0);

  ctx.lineWidth = 0.25;
  ctx.strokeStyle = 'rgba(255,255,255,0.25)';
  ctx.beginPath();
  for (let x = 10; x < W; x += 10) if (x % 50) { ctx.moveTo(x, 0); ctx.lineTo(x, H); }
  for (let y = 10; y < H; y += 10) if (y % 50) { ctx.moveTo(0, y); ctx.lineTo(W, y); }
  ctx.stroke();
  ctx.lineWidth = 0.6;
  ctx.strokeStyle = 'rgba(255,255,255,0.6)';
  ctx.beginPath();
  for (let x = 50; x < W; x += 50) { ctx.moveTo(x, 0); ctx.lineTo(x, H); }
  for (let y = 50; y < H; y += 50) { ctx.moveTo(0, y); ctx.lineTo(W, y); }
  ctx.stroke();

  ctx.lineWidth = 1.5;
  ctx.strokeStyle = '#fff';
  ctx.strokeRect(0.75, 0.75, W - 1.5, H - 1.5);

  const L = 30;
  const corners = [[0, 0, 1, 1], [W, 0, -1, 1], [W, H, -1, -1], [0, H, 1, -1]];
  ctx.font = '8px sans-serif';
  corners.forEach(([x, y, dx, dy], i) => {
    ctx.strokeStyle = ctx.fillStyle = CORNER_COLORS[i];
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(x + dx * L, y + dy * 1.5);
    ctx.lineTo(x + dx * 1.5, y + dy * 1.5);
    ctx.lineTo(x + dx * 1.5, y + dy * L);
    ctx.stroke();
    ctx.textAlign = dx > 0 ? 'left' : 'right';
    ctx.textBaseline = dy > 0 ? 'top' : 'bottom';
    ctx.fillText(CORNER_LABELS[i], x + dx * 6, y + dy * 6);
  });

  ctx.strokeStyle = '#fff';
  ctx.lineWidth = 0.6;
  ctx.beginPath();
  ctx.moveTo(W / 2 - 10, H / 2); ctx.lineTo(W / 2 + 10, H / 2);
  ctx.moveTo(W / 2, H / 2 - 10); ctx.lineTo(W / 2, H / 2 + 10);
  ctx.stroke();

  // 100 mm ruler with 10 mm ticks
  const rx = W / 2 - 50, ry = H * 0.3;
  ctx.fillStyle = '#fff';
  ctx.fillRect(rx, ry - 0.5, 100, 1);
  for (let i = 0; i <= 10; i++) ctx.fillRect(rx + i * 10 - 0.3, ry - (i % 5 ? 3 : 6), 0.6, i % 5 ? 3 : 6);
  ctx.textAlign = 'center';
  ctx.textBaseline = 'top';
  ctx.font = '6px sans-serif';
  ctx.fillText('100 мм', W / 2, ry + 3);

  // five 1-inch cells
  const c = 25.4, cx = W / 2 - 2.5 * c, cy = H * 0.55;
  for (let i = 0; i < 5; i++) {
    ctx.fillStyle = i % 2 ? '#e8e8e8' : '#3a7bd5';
    ctx.fillRect(cx + i * c, cy, c, c);
  }
  ctx.strokeStyle = '#fff';
  ctx.lineWidth = 0.4;
  ctx.strokeRect(cx, cy, 5 * c, c);
  ctx.fillStyle = '#fff';
  ctx.fillText('5 × 25,4 мм = 127 мм', W / 2, cy + c + 3);

  ctx.textAlign = 'right';
  ctx.textBaseline = 'bottom';
  ctx.fillText(`${W} × ${H} мм`, W - 8, H - 8);
}
