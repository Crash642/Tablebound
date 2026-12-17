/**
 * Night task §3: the look of a grid map, drawn from the engine's own geometry only — the theme (from the map's tags,
 * server-side) and the blocked mask as the player may see it (`view.scene.terrain`). Deterministic: the same map and
 * mask always give the same picture (seeded by the map id), painted once into an offscreen canvas and reused by every
 * frame; nothing is drawn that the engine does not treat as a wall, and an unexplored wall is never sent.
 * Themes: field, forest, village, ruins (grass); wood (planks), stone (flagstones), arena (sand).
 */

export interface Terrain { theme: string; walls: string[] }

type Rnd = (x: number, y: number, k: number) => number;

function hashStr(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

/** A stable pseudo-random number in [0, 1) for (cell, channel) of one map. */
function rndOf(seed: number): Rnd {
  return (x, y, k) => {
    let h = seed ^ Math.imul(x + 1, 374761393) ^ Math.imul(y + 1, 668265263) ^ Math.imul(k + 1, 2246822519);
    h = Math.imul(h ^ (h >>> 13), 1274126177);
    h ^= h >>> 16;
    return (h >>> 0) / 4294967296;
  };
}

const pick = <T,>(arr: readonly T[], r: number) => arr[Math.min(arr.length - 1, Math.floor(r * arr.length))];

const GRASS = { field: ['#55703c', '#5b7741', '#4f6a37'], forest: ['#3e5631', '#435c35', '#3a512d'], village: ['#5e7543', '#64794a', '#587040'], ruins: ['#56653f', '#5c6a45', '#515f3b'] } as const;

interface Ctx { g: CanvasRenderingContext2D; C: number; cols: number; rows: number; wall: (x: number, y: number) => boolean; rnd: Rnd }

function grassFloor({ g, C, cols, rows, rnd }: Ctx, palette: readonly string[]) {
  g.fillStyle = palette[0];
  g.fillRect(0, 0, cols * C, rows * C);
  for (let y = 0; y < rows; y++) {
    for (let x = 0; x < cols; x++) {
      for (let i = 0; i < 3; i++) {                 // soft mottling so the cell grid does not show in the ground
        g.fillStyle = pick(palette, rnd(x, y, i));
        g.globalAlpha = 0.55;
        g.beginPath();
        g.arc((x + rnd(x, y, 10 + i)) * C, (y + rnd(x, y, 20 + i)) * C, C * (0.25 + 0.3 * rnd(x, y, 30 + i)), 0, Math.PI * 2);
        g.fill();
      }
      g.globalAlpha = 1;
      g.lineWidth = C * 0.018;
      for (let i = 0; i < 6; i++) {                 // grass blades, each its own angle and length
        const tx = (x + rnd(x, y, 40 + i)) * C, ty = (y + rnd(x, y, 50 + i)) * C;
        const a = -Math.PI / 2 + (rnd(x, y, 70 + i) - 0.5) * 1.2, l = C * (0.05 + 0.06 * rnd(x, y, 80 + i));
        g.strokeStyle = rnd(x, y, 90 + i) < 0.5 ? 'rgba(160, 200, 115, .35)' : 'rgba(30, 50, 20, .35)';
        g.beginPath();
        g.moveTo(tx, ty);
        g.lineTo(tx + Math.cos(a) * l, ty + Math.sin(a) * l);
        g.stroke();
      }
      const r = rnd(x, y, 60);
      if (r < 0.07) {                               // a flower or a pebble now and then
        g.fillStyle = r < 0.035 ? pick(['#e8d36a', '#e6e2f0', '#d98aa8'], rnd(x, y, 61)) : '#8d8a82';
        g.beginPath();
        g.arc((x + 0.2 + 0.6 * rnd(x, y, 62)) * C, (y + 0.2 + 0.6 * rnd(x, y, 63)) * C, C * 0.045, 0, Math.PI * 2);
        g.fill();
      }
    }
  }
}

function plankFloor({ g, C, cols, rows, rnd }: Ctx) {
  const board = C / 3;
  for (let row = 0; row < rows * 3; row++) {
    let x0 = -C * rnd(0, row, 1);
    let i = 0;
    while (x0 < cols * C) {
      const len = C * (1.2 + 1.4 * rnd(i, row, 2));
      g.fillStyle = pick(['#8a6239', '#835c35', '#916840', '#7e5832'], rnd(i, row, 3));
      g.fillRect(x0, row * board, len, board);
      g.strokeStyle = 'rgba(40, 24, 10, .55)';
      g.lineWidth = C * 0.02;
      g.strokeRect(x0, row * board, len, board);
      g.strokeStyle = 'rgba(255, 220, 170, .08)';   // grain
      g.beginPath();
      g.moveTo(x0 + 2, row * board + board * (0.3 + 0.4 * rnd(i, row, 4)));
      g.lineTo(x0 + len - 2, row * board + board * (0.3 + 0.4 * rnd(i, row, 5)));
      g.stroke();
      x0 += len;
      i++;
    }
  }
}

function flagFloor({ g, C, cols, rows, rnd }: Ctx, palette: readonly string[]) {
  g.fillStyle = '#3a3a3e';                           // grout
  g.fillRect(0, 0, cols * C, rows * C);
  // courses of slabs that do not follow the play grid (the grid is drawn on top; a floor that repeats it reads as tiles)
  const h = C * 0.62, gap = C * 0.03;
  for (let row = 0; row * h < rows * C; row++) {
    let x0 = -C * 0.8 * rnd(0, row, 1);
    for (let i = 0; x0 < cols * C; i++) {
      const w = C * (0.55 + 0.65 * rnd(i, row, 2));
      g.fillStyle = pick(palette, rnd(i, row, 3));
      g.fillRect(x0 + gap, row * h + gap, w - 2 * gap, h - 2 * gap);
      g.fillStyle = 'rgba(255,255,255,.06)';
      g.fillRect(x0 + gap, row * h + gap, w - 2 * gap, C * 0.045);
      if (rnd(i, row, 9) < 0.1) {                    // a crack
        g.strokeStyle = 'rgba(20,20,22,.6)';
        g.lineWidth = C * 0.02;
        g.beginPath();
        const sx = x0 + w * (0.2 + 0.4 * rnd(i, row, 10)), sy = row * h + h * 0.2;
        g.moveTo(sx, sy);
        g.lineTo(sx + C * 0.12, sy + h * 0.3);
        g.lineTo(sx + C * 0.08, sy + h * 0.6);
        g.stroke();
      }
      x0 += w;
    }
  }
}

function sandFloor({ g, C, cols, rows, rnd }: Ctx) {
  g.fillStyle = '#b39563';
  g.fillRect(0, 0, cols * C, rows * C);
  g.strokeStyle = 'rgba(120, 90, 50, .22)';
  g.lineWidth = C * 0.025;
  for (let y = 0; y < rows * 2; y++) {               // raked lines
    g.beginPath();
    for (let x = 0; x <= cols; x++) g.lineTo(x * C, (y + 0.5) * C / 2 + Math.sin(x * 1.3 + y) * C * 0.06);
    g.stroke();
  }
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
    if (rnd(x, y, 1) < 0.15) {
      g.fillStyle = '#8f7a55';
      g.beginPath();
      g.arc((x + rnd(x, y, 2)) * C, (y + rnd(x, y, 3)) * C, C * 0.04, 0, Math.PI * 2);
      g.fill();
    }
  }
}

/** Clip to the wall cells (so wall art never spills onto a floor the engine lets you walk on). */
function clipWalls({ g, C, cols, rows, wall }: Ctx) {
  g.beginPath();
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) if (wall(x, y)) g.rect(x * C, y * C, C, C);
  g.clip();
}

function trees(c: Ctx, ground: string, leaves: readonly string[]) {
  const { g, C, cols, rows, wall, rnd } = c;
  g.save();
  clipWalls(c);
  g.fillStyle = ground;
  g.fillRect(0, 0, cols * C, rows * C);
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
    if (!wall(x, y)) continue;
    const n = rnd(x, y, 1) < 0.5 ? 1 : 2;
    for (let i = 0; i < n; i++) {
      const cx = (x + 0.5 + (rnd(x, y, 2 + i) - 0.5) * 0.35) * C, cy = (y + 0.5 + (rnd(x, y, 4 + i) - 0.5) * 0.35) * C;
      const r = C * (n === 1 ? 0.55 : 0.42) * (0.9 + 0.2 * rnd(x, y, 6 + i));
      g.fillStyle = 'rgba(0,0,0,.35)';
      g.beginPath();
      g.arc(cx + C * 0.06, cy + C * 0.08, r, 0, Math.PI * 2);
      g.fill();
      g.fillStyle = pick(leaves, rnd(x, y, 8 + i));
      g.beginPath();
      for (let k = 0; k < 7; k++) {                  // a lobed crown
        const a = (k / 7) * Math.PI * 2 + rnd(x, y, 12) * 2;
        g.arc(cx + Math.cos(a) * r * 0.45, cy + Math.sin(a) * r * 0.45, r * 0.6, 0, Math.PI * 2);
      }
      g.fill();
      g.fillStyle = 'rgba(255,255,220,.12)';
      g.beginPath();
      g.arc(cx - r * 0.25, cy - r * 0.25, r * 0.35, 0, Math.PI * 2);
      g.fill();
    }
  }
  g.restore();
}

function masonry(c: Ctx, base: string, line: string, top: string, broken = false) {
  const { g, C, cols, rows, wall, rnd } = c;
  g.save();
  clipWalls(c);
  g.fillStyle = base;
  g.fillRect(0, 0, cols * C, rows * C);
  g.strokeStyle = line;
  g.lineWidth = C * 0.03;
  const h = C / 4;
  for (let r = 0; r < rows * 4; r++) {               // brick courses
    g.beginPath();
    g.moveTo(0, r * h);
    g.lineTo(cols * C, r * h);
    g.stroke();
    for (let x = (r % 2) * C * 0.25; x < cols * C; x += C * 0.5) {
      g.beginPath();
      g.moveTo(x, r * h);
      g.lineTo(x, (r + 1) * h);
      g.stroke();
    }
  }
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
    if (!wall(x, y)) continue;
    if (y + 1 < rows && !wall(x, y + 1)) {           // the lit top edge facing the room
      g.fillStyle = top;
      g.fillRect(x * C, (y + 1) * C - C * 0.12, C, C * 0.12);
    }
    if (broken && rnd(x, y, 1) < 0.5) {              // ruins: a chunk missing, moss
      g.fillStyle = 'rgba(30, 40, 25, .55)';
      g.beginPath();
      g.moveTo((x + rnd(x, y, 2)) * C, y * C);
      g.lineTo((x + 1) * C, (y + rnd(x, y, 3) * 0.6) * C);
      g.lineTo((x + 1) * C, y * C);
      g.fill();
      g.fillStyle = '#5f7a3c';
      g.beginPath();
      g.arc((x + rnd(x, y, 4)) * C, (y + rnd(x, y, 5)) * C, C * 0.09, 0, Math.PI * 2);
      g.fill();
    }
  }
  g.restore();
}

function timber(c: Ctx) {
  const { g, C, cols, rows, wall } = c;
  g.save();
  clipWalls(c);
  g.fillStyle = '#3a2a1c';
  g.fillRect(0, 0, cols * C, rows * C);
  g.strokeStyle = 'rgba(15, 8, 3, .7)';
  g.lineWidth = C * 0.03;
  for (let x = 0; x <= cols * 2; x++) {
    g.beginPath();
    g.moveTo(x * C / 2, 0);
    g.lineTo(x * C / 2, rows * C);
    g.stroke();
  }
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
    if (wall(x, y) && y + 1 < rows && !wall(x, y + 1)) {
      g.fillStyle = '#6b4b2e';
      g.fillRect(x * C, (y + 1) * C - C * 0.14, C, C * 0.14);
    }
  }
  g.restore();
}

function palisade(c: Ctx) {
  const { g, C, cols, rows, wall } = c;
  g.save();
  clipWalls(c);
  g.fillStyle = '#4a3420';
  g.fillRect(0, 0, cols * C, rows * C);
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
    if (!wall(x, y)) continue;
    for (let i = 0; i < 3; i++) {
      g.fillStyle = i % 2 ? '#7a5530' : '#86603a';
      g.beginPath();
      g.arc((x + (i + 0.5) / 3) * C, (y + 0.5) * C, C * 0.15, 0, Math.PI * 2);
      g.fill();
      g.strokeStyle = '#2b1d10';
      g.lineWidth = C * 0.025;
      g.stroke();
    }
  }
  g.restore();
}

/** Village: a block of walls inside the map is a house seen from above (a roof with a ridge); the border is a hedge. */
function houses(c: Ctx) {
  const { g, C, cols, rows, wall, rnd } = c;
  const seen = new Set<string>();
  const border: [number, number][] = [];
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
    if (!wall(x, y) || seen.has(`${x},${y}`)) continue;
    const comp: [number, number][] = [];
    const stack: [number, number][] = [[x, y]];
    seen.add(`${x},${y}`);
    let edge = false;
    while (stack.length) {
      const [cx, cy] = stack.pop()!;
      comp.push([cx, cy]);
      if (cx === 0 || cy === 0 || cx === cols - 1 || cy === rows - 1) edge = true;
      for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
        const nx = cx + dx, ny = cy + dy;
        if (nx >= 0 && ny >= 0 && nx < cols && ny < rows && wall(nx, ny) && !seen.has(`${nx},${ny}`)) {
          seen.add(`${nx},${ny}`);
          stack.push([nx, ny]);
        }
      }
    }
    if (edge) {
      border.push(...comp);
      continue;
    }
    const xs = comp.map((p) => p[0]), ys = comp.map((p) => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs) + 1, y0 = Math.min(...ys), y1 = Math.max(...ys) + 1;
    const roof = pick(['#8a3b2e', '#7a4a30', '#6e5a3c', '#8c5a2a'], rnd(x0, y0, 7));
    const wide = x1 - x0 >= y1 - y0;
    g.save();
    g.beginPath();
    for (const [px, py] of comp) g.rect(px * C, py * C, C, C);
    g.clip();
    g.fillStyle = roof;
    g.fillRect(x0 * C, y0 * C, (x1 - x0) * C, (y1 - y0) * C);
    g.fillStyle = 'rgba(0,0,0,.22)';                 // the shaded slope
    if (wide) g.fillRect(x0 * C, ((y0 + y1) / 2) * C, (x1 - x0) * C, ((y1 - y0) / 2) * C);
    else g.fillRect(((x0 + x1) / 2) * C, y0 * C, ((x1 - x0) / 2) * C, (y1 - y0) * C);
    g.strokeStyle = 'rgba(30, 12, 6, .45)';           // tile courses
    g.lineWidth = C * 0.025;
    const step = C / 4;
    if (wide) for (let yy = y0 * C; yy < y1 * C; yy += step) { g.beginPath(); g.moveTo(x0 * C, yy); g.lineTo(x1 * C, yy); g.stroke(); }
    else for (let xx = x0 * C; xx < x1 * C; xx += step) { g.beginPath(); g.moveTo(xx, y0 * C); g.lineTo(xx, y1 * C); g.stroke(); }
    g.strokeStyle = 'rgba(255, 230, 200, .35)';       // ridge
    g.lineWidth = C * 0.06;
    g.beginPath();
    if (wide) { g.moveTo(x0 * C, ((y0 + y1) / 2) * C); g.lineTo(x1 * C, ((y0 + y1) / 2) * C); }
    else { g.moveTo(((x0 + x1) / 2) * C, y0 * C); g.lineTo(((x0 + x1) / 2) * C, y1 * C); }
    g.stroke();
    g.strokeStyle = 'rgba(20, 8, 4, .8)';             // eaves
    g.lineWidth = C * 0.06;
    g.strokeRect(x0 * C, y0 * C, (x1 - x0) * C, (y1 - y0) * C);
    g.restore();
  }
  if (border.length) {
    const set = new Set(border.map(([x, y]) => `${x},${y}`));
    trees({ ...c, wall: (x, y) => set.has(`${x},${y}`) }, '#2f4426', ['#3f6b34', '#46733a', '#36602e']);
  }
}

/** Light falls from the top-left: a soft shadow on the floor along a wall above or to the left. */
function wallShadows({ g, C, cols, rows, wall }: Ctx) {
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
    if (wall(x, y)) continue;
    if (y > 0 && wall(x, y - 1)) {
      const gr = g.createLinearGradient(0, y * C, 0, y * C + C * 0.28);
      gr.addColorStop(0, 'rgba(0,0,0,.38)');
      gr.addColorStop(1, 'rgba(0,0,0,0)');
      g.fillStyle = gr;
      g.fillRect(x * C, y * C, C, C * 0.28);
    }
    if (x > 0 && wall(x - 1, y)) {
      const gr = g.createLinearGradient(x * C, 0, x * C + C * 0.22, 0);
      gr.addColorStop(0, 'rgba(0,0,0,.3)');
      gr.addColorStop(1, 'rgba(0,0,0,0)');
      g.fillStyle = gr;
      g.fillRect(x * C, y * C, C * 0.22, C);
    }
  }
}

export function paintTerrain(canvas: HTMLCanvasElement, seedKey: string, t: Terrain, cols: number, rows: number, C: number) {
  const g = canvas.getContext('2d');
  if (!g) return;
  const wall = (x: number, y: number) => t.walls[y]?.[x] === '#';
  const c: Ctx = { g, C, cols, rows, wall, rnd: rndOf(hashStr(seedKey)) };
  switch (t.theme) {
    case 'wood': plankFloor(c); break;
    case 'stone': flagFloor(c, ['#5d5e63', '#56575c', '#636468', '#515257']); break;
    case 'arena': sandFloor(c); break;
    default: grassFloor(c, GRASS[t.theme as keyof typeof GRASS] ?? GRASS.field);
  }
  wallShadows(c);
  switch (t.theme) {
    case 'wood': timber(c); break;
    case 'stone': masonry(c, '#2e2d31', '#202024', '#4b4a52'); break;
    case 'ruins': masonry(c, '#6d6a64', '#4d4a45', '#8a867e', true); break;
    case 'arena': palisade(c); break;
    case 'village': houses(c); break;
    case 'forest': trees(c, '#26381f', ['#2f5a2a', '#356330', '#2a5226', '#3b6a33']); break;
    default: trees(c, '#2f4426', ['#3f6b34', '#46733a', '#36602e', '#4a7a3c']);
  }
}

const cache = new Map<string, HTMLCanvasElement>();

/** The painted map at `px` canvas pixels per cell, cached by (map, theme, visible walls). At most 3 kept. */
export function terrainImage(mapKey: string, t: Terrain, cols: number, rows: number, px: number): HTMLCanvasElement {
  const key = `${mapKey}|${t.theme}|${px}|${t.walls.join('/')}`;
  let c = cache.get(key);
  if (!c) {
    c = document.createElement('canvas');
    c.width = cols * px;
    c.height = rows * px;
    paintTerrain(c, mapKey, t, cols, rows, px);
    cache.set(key, c);
    if (cache.size > 3) cache.delete(cache.keys().next().value!);
  }
  return c;
}
