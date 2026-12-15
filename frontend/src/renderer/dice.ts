/**
 * Dice on the table (spec M1-10). The server has ALREADY decided every value; this file
 * only stages them. Ideas (not code) after Mappadux docs/dice-design.md (MIT): animation
 * is theatre after the result, dice live in table space, fade after a while, reduced
 * motion shows plain tiles, secret rolls never reach the table (enforced server-side).
 */
import type { RollResult } from '../shared/protocol';

export interface ActiveRoll {
  roll: RollResult;
  /** performance.now() when it arrived. */
  start: number;
  animate: boolean;
  durationMs: number;
}

export const TUMBLE_MS = 1100;
export const FADE_MS = 900;
export const DIE_MM = 30;
const GAP_MM = 5;
const MAX_ON_TABLE = 3;

/** Opacity 0..1 of a roll at time `now` (0 = gone and can be dropped). */
export function rollAlpha(r: ActiveRoll, now: number): number {
  const t = now - r.start;
  if (t < 0) return 1;
  if (t >= r.durationMs) return 0;
  return Math.min(1, (r.durationMs - t) / FADE_MS);
}

/** Whether the roll is still tumbling (values shown are decoys, not the result). */
export function isTumbling(r: ActiveRoll, now: number): boolean {
  return r.animate && r.roll.source === 'digital' && now - r.start < TUMBLE_MS;
}

/** The face shown for die `i`. Once settled it is ALWAYS the server value. */
export function shownFace(r: ActiveRoll, i: number, now: number): number {
  const final = r.roll.values[i];
  if (!isTumbling(r, now)) return final;
  const tick = Math.floor((now - r.start) / 70);
  const h = Math.abs(Math.sin((tick + 1) * 12.9898 + i * 78.233) * 43758.5453);
  return 1 + (Math.floor(h) % r.roll.sides);
}

export interface DieBox {
  cx: number;
  cy: number;
  size: number;
}

/**
 * Tray layout in table mm: centred at the bottom edge, wrapping into rows, never outside
 * the table. `slot` 0 = newest roll (closest to the edge), older rolls stack upward.
 */
export function layoutRoll(count: number, slot: number, tableW: number, tableH: number): { dice: DieBox[]; totalAt: { x: number; y: number } } {
  const size = Math.min(DIE_MM, (tableW - 2 * GAP_MM) / Math.min(count, 10) - GAP_MM, tableH / 8);
  const perRow = Math.max(1, Math.floor((tableW - 2 * GAP_MM) / (size + GAP_MM)) - 1);
  const rows = Math.ceil(count / perRow);
  const rollH = rows * (size + GAP_MM) + size * 0.8; // dice rows + the total label above them
  const bottom = tableH - GAP_MM - slot * (rollH + GAP_MM);
  const dice: DieBox[] = [];
  for (let i = 0; i < count; i++) {
    const row = Math.floor(i / perRow), inRow = Math.min(perRow, count - row * perRow);
    const col = i % perRow;
    const rowW = inRow * size + (inRow - 1) * GAP_MM;
    dice.push({
      cx: tableW / 2 - rowW / 2 + col * (size + GAP_MM) + size / 2,
      cy: bottom - (rows - row) * (size + GAP_MM) + size / 2,
      size,
    });
  }
  return { dice, totalAt: { x: tableW / 2, y: bottom - rows * (size + GAP_MM) - 1 } };
}

function polygon(sides: number): number[][] {
  switch (sides) {
    case 4: return reg(3, -90);
    case 6: return reg(4, 45);
    case 8: return reg(4, 0);
    case 10:
    case 100: return [[0, -1], [0.85, -0.15], [0, 1], [-0.85, -0.15]];
    case 12: return reg(5, -90);
    default: return reg(6, 0);
  }
}

function reg(n: number, rotDeg: number): number[][] {
  return Array.from({ length: n }, (_, i) => {
    const a = ((rotDeg + (360 / n) * i) * Math.PI) / 180;
    return [Math.cos(a), Math.sin(a)];
  });
}

/** Draws visible rolls into a context already set to TABLE mm units. Returns whether anything is visible. */
export function drawDice(ctx: CanvasRenderingContext2D, rolls: ActiveRoll[], now: number, tableW: number, tableH: number): boolean {
  const visible = rolls.filter((r) => rollAlpha(r, now) > 0).slice(-MAX_ON_TABLE).reverse();
  visible.forEach((r, slot) => {
    const alpha = rollAlpha(r, now);
    const { dice, totalAt } = layoutRoll(r.roll.count, slot, tableW, tableH);
    ctx.save();
    ctx.globalAlpha = alpha;
    dice.forEach((d, i) => {
      const tumbling = isTumbling(r, now);
      const p = tumbling ? (now - r.start) / TUMBLE_MS : 1;
      const wobble = tumbling ? (1 - p) * (1 - p) : 0;
      const dy = -wobble * d.size * 1.6 * Math.abs(Math.cos(p * Math.PI * 3 + i));
      const rot = wobble * (i % 2 ? 1 : -1) * 4;
      ctx.save();
      ctx.translate(d.cx, d.cy + dy);
      ctx.rotate(rot);
      const pts = polygon(r.roll.sides);
      ctx.beginPath();
      pts.forEach(([x, y], j) => (j ? ctx.lineTo((x * d.size) / 2, (y * d.size) / 2) : ctx.moveTo((x * d.size) / 2, (y * d.size) / 2)));
      ctx.closePath();
      const face = shownFace(r, i, now);
      const crit = !tumbling && r.roll.sides === 20 ? (face === 20 ? '#2e9e5b' : face === 1 ? '#b03a3a' : null) : null;
      ctx.fillStyle = crit ?? (r.roll.source === 'manual' ? '#5b4a8a' : '#e9e2cf');
      ctx.fill();
      ctx.lineWidth = Math.max(0.6, d.size * 0.05);
      ctx.strokeStyle = '#1d1a14';
      ctx.stroke();
      ctx.rotate(-rot);
      ctx.fillStyle = crit || r.roll.source === 'manual' ? '#fff' : '#1d1a14';
      ctx.font = `bold ${d.size * (face >= 100 ? 0.32 : 0.42)}px sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(String(face), 0, r.roll.sides === 4 ? d.size * 0.1 : 0);
      ctx.restore();
    });
    if (!isTumbling(r, now)) {
      const label = r.roll.label ? `${r.roll.label}: ` : '';
      const mod = r.roll.modifier ? ` (${r.roll.modifier > 0 ? '+' : ''}${r.roll.modifier})` : '';
      ctx.font = `bold ${Math.max(6, dice[0].size * 0.45)}px sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'bottom';
      ctx.lineWidth = 1.2;
      ctx.strokeStyle = '#000';
      ctx.fillStyle = '#fff';
      const text = `${label}${r.roll.total}${mod}`;
      ctx.strokeText(text, totalAt.x, totalAt.y);
      ctx.fillText(text, totalAt.x, totalAt.y);
    }
    ctx.restore();
  });
  return visible.length > 0;
}
