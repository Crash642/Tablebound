/** B5.2: a hero on the board as a person in its cell: the ground under the feet, the figure, its health at the feet and the
 * small mark of the player. The cell, the clicks, the choice and the turn stay with the board. */
import { drawIcon, heroColor, type IconName } from './icons';
import type { HeroLook } from './heroLook';

/** Six marks that differ by shape as well as by colour. The order is the order of the heroes, as everywhere. */
export const MARKS = ['diamond', 'triangle', 'circle', 'square', 'hexagon', 'star'] as const;
export type Mark = (typeof MARKS)[number];
export const markOf = (index: number): Mark => MARKS[((index % MARKS.length) + MARKS.length) % MARKS.length];

/** The outline of a mark round (0, 0) with the radius 1. */
export function markPoints(m: Mark): [number, number][] {
  const n = { diamond: 4, triangle: 3, circle: 28, square: 4, hexagon: 6, star: 10 }[m];
  return Array.from({ length: n }, (_, i) => {
    const a = (Math.PI * 2 * i) / n + (m === 'square' ? Math.PI / 4 : 0), r = m === 'star' && i % 2 ? 0.48 : 1;
    return [r * Math.sin(a), -r * Math.cos(a)];
  });
}

export function drawMark(g: CanvasRenderingContext2D, index: number, x: number, y: number, r: number): void {
  g.beginPath();
  for (const [u, v] of markPoints(markOf(index))) g.lineTo(x + u * r, y + v * r);
  g.closePath();
  g.lineJoin = 'round';
  g.strokeStyle = '#140f1c';
  g.lineWidth = r * 0.95;
  g.stroke();
  g.strokeStyle = '#fff6df';
  g.lineWidth = r * 0.42;
  g.stroke();
  g.fillStyle = heroColor(index);
  g.fill();
}

export interface HeroSpot {
  /** the middle of the cell and its size, in the units of the canvas */
  x: number; y: number; cell: number;
  /** pixels of the canvas in one unit: which of the halves is taken */
  px: number;
  look: HeroLook; span: number; index: number;
  hp: number; max: number; alive: boolean; own: boolean; glyph: IconName | null;
}

/** The long side of the visible figure is `span` of the cell on both kinds of maps. */
export function heroBox(look: { w: number; h: number }, cell: number, span: number): { w: number; h: number } {
  const z = (cell * span) / Math.max(look.w, look.h);
  return { w: look.w * z, h: look.h * z };
}

export function drawHero(g: CanvasRenderingContext2D, s: HeroSpot): void {
  const { x, cell, look } = s, { w, h } = heroBox(look, cell, s.span);
  // the figure stands a little higher than the middle: its health lies at the feet and still within the cell
  const y = s.y - cell * 0.04, feet = y + h / 2 - cell * 0.045, a0 = g.globalAlpha;
  // the ground: the figure parts from any map and stands on it
  const r = cell * 0.62, halo = g.createRadialGradient(x, y + cell * 0.05, 0, x, y + cell * 0.05, r);
  halo.addColorStop(0, 'rgba(7, 12, 22, .74)');
  halo.addColorStop(0.55, 'rgba(6, 11, 20, .5)');
  halo.addColorStop(1, 'rgba(6, 11, 16, 0)');
  g.fillStyle = halo;
  g.fillRect(x - r, y + cell * 0.05 - r, 2 * r, 2 * r);
  g.fillStyle = 'rgba(4, 7, 12, .62)';
  g.beginPath();
  g.ellipse(x, s.alive ? feet : y + cell * 0.1, Math.max(w * 0.42, cell * 0.22), cell * 0.085, 0, 0, Math.PI * 2);
  g.fill();
  if (s.own) {
    g.strokeStyle = '#f5c542';
    g.lineWidth = cell * 0.045;
    g.beginPath();
    g.ellipse(x, feet - cell * 0.015, cell * 0.45, cell * 0.135, 0, 0, Math.PI * 2);
    g.stroke();
  }
  if (look.state === 'ok') {
    g.imageSmoothingEnabled = true;
    g.imageSmoothingQuality = 'high';
    if (s.alive) {
      const need = Math.max(w, h) * s.px;
      let im = look.mips[0];
      for (const m of look.mips) if (Math.max(m.width, m.height) >= need) im = m;
      g.drawImage(im, x - w / 2, y - h / 2, w, h);
    } else if (look.fallen) {
      g.save();
      g.translate(x, y + cell * 0.04);
      g.rotate(-Math.PI / 2);
      g.globalAlpha = a0 * 0.92;
      g.drawImage(look.fallen, -w * 0.41, -h * 0.41, w * 0.82, h * 0.82);
      g.restore();
    }
  } else if (look.state === 'lost') {
    // the stand-in: grey stone with a broken rim and a question, nobody takes it for a painted hero or for the old token
    g.fillStyle = '#4b5058';
    g.beginPath();
    g.arc(x, y, cell * 0.33, 0, Math.PI * 2);
    g.fill();
    g.strokeStyle = '#d9d4c4';
    g.lineWidth = cell * 0.045;
    g.setLineDash([cell * 0.1, cell * 0.075]);
    g.stroke();
    g.setLineDash([]);
    if (s.glyph) drawIcon(g, s.glyph, x, y, cell * 0.36, { cc: '#e9e4d6', bg: '#4b5058' });
    g.fillStyle = '#ffdf8a';
    g.font = `bold ${cell * 0.24}px sans-serif`;
    g.textAlign = 'center';
    g.textBaseline = 'middle';
    g.fillText('?', x + cell * 0.31, y - cell * 0.3);
  }
  if (s.alive && s.max > 0) {
    // the health lies in front of the feet: a full arc is a whole hero, a short warm one asks for help
    const part = Math.max(0, Math.min(1, s.hp / s.max)), from = Math.PI * 0.94, to = Math.PI * 0.2;
    const base = s.y + cell * 0.37;
    const arc = (k: number) => { g.beginPath(); g.ellipse(x, base, cell * 0.41, cell * 0.085, 0, from, from + (to - from) * k, true); };
    g.lineCap = 'round';
    arc(1);
    g.strokeStyle = 'rgba(8, 10, 16, .86)';
    g.lineWidth = cell * 0.082;
    g.stroke();
    if (part > 0) {
      arc(part);
      g.strokeStyle = part <= 0.34 ? '#ff7d5c' : part <= 0.67 ? '#ffd36b' : '#f3efe2';
      g.lineWidth = cell * 0.042;
      g.stroke();
    }
    g.lineCap = 'butt';
  }
  if (!s.alive) drawIcon(g, 'skull', x - cell * 0.32, y - cell * 0.3, cell * 0.24, { cc: '#f1ece0', bg: '#2a2530' });
  drawMark(g, s.index, x + cell * 0.36, y + cell * 0.345, cell * 0.085);
}
