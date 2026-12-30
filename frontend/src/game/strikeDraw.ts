/** B5.2: the drawing of the strikes (strikes.ts) out of the campaign's own painted pieces (`strikes/strikes.webp`, tools/scene/witches_strikes.py).
 * One unit is one cell. Everything is counted from the time and the number of the entry, so two screens show the same. */
import sheetInfo from './scene/witches/strikes/strikes.json';
import sheetUrl from './scene/witches/strikes/strikes.webp?url';
import { arrives, lasts, type Strike, type Way } from './strikes';

const AT = sheetInfo.at as unknown as Record<string, [number, number, number, number]>;
let sheet: Promise<ImageBitmap | null> | null = null, art: ImageBitmap | null = null;
/** The sheet once in memory; a lost answer is asked for again with the next deed, the words and the numbers never wait for it. */
export function loadStrikes(): Promise<ImageBitmap | null> {
  sheet ??= fetch(sheetUrl).then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.blob(); }).then((b) => createImageBitmap(b)).then((b) => (art = b))
    .catch(() => { sheet = null; return null; });
  return sheet;
}
export const strikesReady = (): boolean => !!art;

type G = CanvasRenderingContext2D;
const { PI, sin, cos, min, max, hypot, atan2, floor } = Math, TAU = PI * 2;
const cl = (v: number) => max(0, min(1, v)), out = (t: number) => 1 - (1 - cl(t)) ** 3, inn = (t: number) => cl(t) ** 2, bell = (t: number) => sin(PI * cl(t));
const mix = (a: number, b: number, t: number) => a + (b - a) * t;
const chance = (seq: number) => (i: number) => { const v = sin(seq * 12.9898 + i * 78.233) * 43758.5453; return v - floor(v); };

/** On small cells (a whole wood on one table) an arrow of one cell is lost: the pieces grow a little, their places do not move. */
let grow = 1;
export const growOf = (cellPx: number): number => max(1, min(1.45, 56 / max(1, cellPx)));
/** A piece of the sheet with its middle at x, y; `w` in cells. */
function piece(g: G, name: string, x: number, y: number, w: number, a = 1, rot = 0, sx = 1, sy = 1) {
  const p = AT[name];
  if (!art || !p || a <= .004 || w <= 0) return;
  w *= grow;
  const h = w * p[3] / p[2];
  g.save(); g.globalAlpha *= cl(a); g.translate(x, y); if (rot) g.rotate(rot); if (sx !== 1 || sy !== 1) g.scale(sx, sy);
  g.drawImage(art, p[0], p[1], p[2], p[3], -w / 2, -h / 2, w, h); g.restore();
}
/** Light on the ground or in the air, soft to nothing. */
function light(g: G, x: number, y: number, r: number, rgb: string, a: number, flat = 1) {
  if (a <= .004 || r <= 0) return;
  g.save(); g.translate(x, y); g.scale(1, flat);
  const l = g.createRadialGradient(0, 0, 0, 0, 0, r); for (let i = 0; i <= 8; i++) l.addColorStop(i / 8, `rgba(${rgb},${(cl(a) * (1 - (i / 8) ** 2) ** 3 * .8).toFixed(4)})`);
  g.fillStyle = l; g.fillRect(-r, -r, r * 2, r * 2); g.restore();
}
const shade = (g: G, x: number, y: number, r: number, a: number) => light(g, x, y, r, '8,10,14', a, .45);
/** An ember: a drop of light with a short tail along its way. */
function ember(g: G, x: number, y: number, vx: number, vy: number, r: number, a: number, rgb = '255,186,84') {
  if (a <= .01) return;
  r *= grow;
  light(g, x, y, r * 3.2, rgb, a * .5);
  const v = hypot(vx, vy) || 1, nx = -vy / v * r * .5, ny = vx / v * r * .5;
  g.save(); g.globalAlpha *= cl(a); g.fillStyle = `rgb(${rgb})`; g.beginPath(); g.moveTo(x + nx, y + ny); g.lineTo(x - vx * .022, y - vy * .022); g.lineTo(x - nx, y - ny); g.arc(x, y, r * .5, 0, TAU); g.fill();
  g.fillStyle = '#fff6df'; g.beginPath(); g.arc(x, y, r * .3, 0, TAU); g.fill(); g.restore();
}
/** Pieces thrown up from a place: they fly, turn, fall and lie down. */
function shards(g: G, R: (i: number) => number, x: number, y: number, t: number, n: number, names: string[], size: number, power = 1, dir: number | null = null) {
  for (let i = 0; i < n; i++) {
    const life = .55 + R(i) * .45, k = t / life;
    if (k <= 0 || k >= 1) continue;
    const a = dir === null ? R(i + 30) * TAU : dir + (R(i + 30) - .5) * 1.9, v = (.35 + R(i + 60) * .55) * power;
    const up = (.3 + R(i + 90) * .35) * power;
    piece(g, names[floor(R(i + 120) * names.length)], x + cos(a) * v * out(k), y + sin(a) * v * .6 * out(k) - up * 4 * k * (1 - k) + .12 * k, size * (.7 + R(i + 150) * .6), min(1, (1 - k) * 3), R(i + 180) * TAU + (R(i + 210) - .5) * 9 * k);
  }
}
const dust = (g: G, R: (i: number) => number, x: number, y: number, t: number, w = .9, a = .8) => { for (let i = 0; i < 3; i++) { const s = (i - 1) * .26 + (R(i + 7) - .5) * .14; piece(g, 'dust', x + s * (1 + out(t)), y + .3 - .1 * out(t) - R(i) * .06, w * (.35 + .55 * out(t)) * (.8 + R(i + 3) * .4), a * (1 - cl(t)) ** 1.4 * cl(t * 9), R(i + 5) * TAU); } };

const CHIPS = ['chip0', 'chip1', 'chip2'], ICE = ['ice0', 'ice1', 'ice2'], GREEN = ['leaf1', 'leaf2', 'leaf0', 'leaf1', 'flower0', 'flower3'], PETALS = ['flower0', 'flower1', 'flower2', 'flower3', 'flower4', 'flower5'];

type Draw = (g: G, s: Strike, t: number, k: number, R: (i: number) => number, dir: number) => void;
/** `t` ms since the beginning, `k` ms since it arrived (below 0: still on its way). */
const swing = (name: string, w: number, chips: string[]): Draw => (g, s, t, k, R, dir) => {
  const { x, y } = s.to, go = out(t / 200), a = min(1, t / 40) * (1 - cl((t - 190) / 230)), off = s.hit ? .56 : .98;
  // the arc is drawn round the one who strikes: its edge goes across the figure, a miss ends short of it
  const cx = x - cos(dir) * off, cy = y - sin(dir) * off, big = w * (s.crit ? 1.2 : 1), rot = dir + 1.07 + mix(-1.25, .3, go);
  if (s.holy && k > -60) { light(g, x, y + .05, .95, '255,214,120', .75 * bell((k + 60) / 480)); for (let i = 0; i < 9; i++) { const q = cl(k / (300 + R(i) * 200)); ember(g, x + (R(i + 9) - .5) * .8, y + .2 - q * (.5 + R(i + 4) * .5), 0, -3, .022, bell(q), '255,220,140'); } }
  piece(g, name, cx, cy, big, a, rot); piece(g, name, cx, cy, big * .93, a * .55, rot - .22);
  if (k > 0 && s.hit) { shards(g, R, x, y + .05, k / 460, s.crit ? 9 : 5, chips, .13, .85, dir); dust(g, R, x, y, k / 460, .7, .6); } else if (k > 0) dust(g, R, x - cos(dir) * .4, y + .1, k / 380, .6, .5);
};
/** Something that flies in an arc with its shade on the ground; past the target when it misses. */
const thrown = (paint: (g: G, x: number, y: number, a: number, u: number, s: Strike, t: number, R: (i: number) => number) => void, lift: number, land: Draw): Draw => (g, s, t, k, R, dir) => {
  const T = arrives(s), from = s.from ?? { x: s.to.x - .7, y: s.to.y }, side = (R(1) > .5 ? 1 : -1) * .3, D = hypot(s.to.x - from.x, s.to.y - from.y) || 1;
  const over = s.hit ? 0 : .85, tx = s.to.x + cos(dir) * over - sin(dir) * (s.hit ? 0 : side), ty = s.to.y + sin(dir) * over + cos(dir) * (s.hit ? 0 : side);
  const all = s.hit ? T : T * (1 + over / D), u = t / all;
  if (u < 1) {
    const x = mix(from.x, tx, u), y = mix(from.y, ty, u), h = lift * 4 * u * (1 - u), slope = -lift * 4 * (1 - 2 * u) / D;
    shade(g, x, y + .34, .2, .42 * cl(u * 6)); paint(g, x, y - .06 - h, dir + slope * cos(dir), u, s, t, R);
  } else if (s.hit) land(g, s, t, k, R, dir);
  else { const q = (t - all) / 380; if (q < 1) { dust(g, R, tx, ty, q, .55, .6); g.save(); g.globalAlpha *= 1 - inn(q); paint(g, tx, ty + .16, dir + .5, 2, s, t, R); g.restore(); } }
};
const flames = (g: G, x: number, y: number, w: number, t: number, a: number, n = 0) => piece(g, `fire${floor(t / 42 + n * 7) % 24}`, x, y - w * .5, w, a);

const DRAW: Record<Way, Draw> = {
  blade: swing('blade', 1.5, ['chip0', 'chip1', 'leaf1']),
  maul: swing('maul', 1.45, CHIPS),
  sweep: (g, s, t, k, R, dir) => { g.save(); g.translate(s.to.x, s.to.y + .26); g.scale(1, .42); g.translate(-s.to.x, -s.to.y); swing('maul', 1.7, CHIPS)(g, { ...s, holy: false }, t, k, R, dir); g.restore(); if (k > 0) dust(g, R, s.to.x, s.to.y + .1, k / 480, 1.1, .9); },
  claws: (g, s, t, k, R, dir) => {
    const off = s.hit ? 0 : .42, x = s.to.x - cos(dir) * off, y = s.to.y - sin(dir) * off, q = cl(t / 170);
    g.save(); g.beginPath(); g.rect(x - 1, y - 1, 2, .35 + 1.5 * q); g.clip(); piece(g, 'claws', x, y, 1.02 * (s.crit ? 1.2 : 1), min(1, t / 40) * (1 - cl((t - 230) / 240)), 0, cos(dir) < 0 ? 1 : -1); g.restore();
    if (k > 0) { if (s.hit) shards(g, R, x, y, k / 420, 4, ['leaf1', 'chip1'], .11, .7, dir); dust(g, R, x, y, k / 420, .65, .55); }
  },
  bash: (g, s, t, k, R, dir) => {
    const q = out(t / 130), back = k > 0 ? inn(k / 330) : 0, off = s.hit ? .42 : .62, x = s.to.x - cos(dir) * (off + (1 - q) * .5 + back * .3), y = s.to.y - sin(dir) * (off + (1 - q) * .5 + back * .3);
    piece(g, 'shield', x, y, .5, min(1, t / 60) * (1 - cl((k - 120) / 260)), 0, cos(dir) < 0 ? -1 : 1);
    if (k > 0) { if (s.hit) shards(g, R, s.to.x - cos(dir) * .2, s.to.y, k / 440, 6, CHIPS, .12, .8, dir); dust(g, R, s.to.x, s.to.y, k / 440, .8, .7); }
  },
  arrow: thrown((g, x, y, a) => piece(g, 'arrow', x, y, .82, 1, a), .12, (g, s, _t, k, R, dir) => {
    const a = 1 - cl((k - 300) / 200), sh = sin(k / 16) * .1 * (1 - cl(k / 200));
    piece(g, 'arrow', s.to.x - cos(dir) * .34, s.to.y - .02 - sin(dir) * .34, .74, a, dir + sh);
    shards(g, R, s.to.x, s.to.y, k / 420, s.crit ? 8 : 4, ['leaf1', 'chip1', 'chip0'], .11, .7, dir + PI);
    if (s.pin) for (const m of [-1, 1]) piece(g, 'twig', s.to.x + m * .22, s.to.y + .4 - .14 * out(k / 160), .34 * out(k / 160), 1 - cl((k - 330) / 190), m * .35, m);
  }),
  knife: thrown((g, x, y, a, u) => piece(g, 'knife', x, y, .58, 1, u > 1 ? a : a + u * 11), .16, (g, s, _t, k, R, dir) => {
    piece(g, 'knife', s.to.x - cos(dir) * .14, s.to.y - .02 - sin(dir) * .14, .54, 1 - cl((k - 240) / 180), dir + sin(k / 15) * .12 * (1 - cl(k / 180)));
    shards(g, R, s.to.x, s.to.y, k / 420, s.crit ? 8 : 4, ['leaf2', 'chip1', 'chip2'], .11, .7, dir + PI);
  }),
  sparks: thrown((g, x, y, _a, u, _s, t, R) => { for (let i = 0; i < 9; i++) { const w = R(i) * TAU + t / 90; ember(g, x + cos(w) * .16 * (1 + u) - (R(i + 5)) * .3, y + sin(w) * .13 + (R(i + 8) - .5) * .12, 5, 1, .024 + R(i + 2) * .016, .9); } }, .3, (g, s, _t, k, R) => {
    light(g, s.to.x, s.to.y, .7, '255,150,60', .5 * (1 - cl(k / 340)));
    for (let i = 0; i < 14; i++) { const q = cl(k / (260 + R(i) * 240)), w = R(i + 20) * TAU; ember(g, s.to.x + cos(w) * .55 * out(q), s.to.y + sin(w) * .34 * out(q) + .3 * q * q - .1, cos(w) * 4, sin(w) * 3, .024, 1 - q); }
  }),
  fire: thrown((g, x, y, a, u, _s, t, R) => {
    light(g, x, y, .8, '255,140,40', .55);
    for (let i = 5; i >= 0; i--) { const b = i * .085; g.save(); g.translate(x - cos(a) * b, y - sin(a) * b); g.rotate(a - PI / 2); piece(g, `fire${floor(t / 34 + i * 5) % 24}`, 0, 0, .46 * (1 - i * .12), (1 - i * .15) * cl(u * 8)); g.restore(); }
    for (let i = 0; i < 7; i++) { const b = R(i) * .7; ember(g, x - cos(a) * b, y - sin(a) * b + (R(i + 9) - .5) * .24, cos(a) * 5, sin(a) * 5, .02, 1 - b); }
  }, .22, (g, s, t, k, R) => {
    const { x, y } = s.to; light(g, x, y + .1, 1.15, '255,140,44', .7 * (1 - cl(k / 420)));
    for (let i = 0; i < 6; i++) { const w = i / 6 * TAU + R(i), q = out(k / 300); flames(g, x + cos(w) * .36 * q, y + .3 + sin(w) * .16 * q, .5 * bell(k / (430 + R(i + 3) * 160) + .12), t, .95, i); }
    for (let i = 0; i < 12; i++) { const q = cl(k / (380 + R(i) * 300)); ember(g, x + (R(i + 11) - .5) * .9 * out(q), y + .1 - q * (.5 + R(i + 22) * .5), 0, -4, .02, 1 - q); }
    piece(g, 'smoke', x, y - .2 - k / 1600, .5 + k / 900, .8 * bell((k - 120) / 560), k / 1300);
    if (k > 260) flames(g, x + .06, y + .36, .3, t, 1 - cl((k - 480) / 240), 3);                     // it burns on
  }),
  flame: (g, s, t, k, R) => {
    const a = bell(t / 860); light(g, s.to.x, s.to.y + .2, .7, '255,140,44', .45 * a);
    for (let i = 0; i < 3; i++) flames(g, s.to.x + (i - 1) * .2, s.to.y + .38, .32 * (.7 + a * .5), t, a, i);
    for (let i = 0; i < 6; i++) { const q = cl((k - R(i) * 200) / 500); ember(g, s.to.x + (R(i + 6) - .5) * .5, s.to.y + .2 - q * .7, 0, -3, .018, bell(q)); }
  },
  frost: thrown((g, x, y, a, _u, _s, t, R) => {
    light(g, x, y, .6, '150,214,255', .5);
    for (let i = 0; i < 7; i++) { const b = i * .1, w = R(i) * TAU + t / 130; piece(g, ICE[i % 3], x - cos(a) * b + cos(w) * .06, y - sin(a) * b + sin(w) * .06, .17 * (1 - i * .1), 1 - i * .12, w); }
  }, .1, (g, s, _t, k, R) => {
    const { x, y } = s.to, a = 1 - cl((k - 460) / 390); light(g, x, y + .2, .85, '160,216,255', .5 * a, .6);
    piece(g, 'rime', x, y + .32, 1.15 * out(k / 260), a, 0, 1, .42);
    for (let i = 0; i < 9; i++) {                                                                     // ice closes round the feet
      const w = i / 9 * TAU + R(i) * .4, up = out((k - i * 14) / 170), px = x + cos(w) * .4, py = y + .36 + sin(w) * .15;
      piece(g, ICE[i % 3], px, py - .1 * up, .24 * up, a, cos(w) * .5 - .9, .62, 1.35);
    }
  }),
  storm: (g, s, t, k, R, dir) => {
    const from = s.from ?? { x: s.to.x, y: s.to.y - 1.6 }, side = s.hit ? 0 : .55, tx = s.to.x - sin(dir) * side, ty = s.to.y + cos(dir) * side, a = t < 170 ? cl(t / 60) * .55 : 1 - cl(k / 230), D = hypot(tx - from.x, ty - from.y) || 1;
    const seed = floor(t / 45), reach = cl(t / 150), n = max(5, floor(D * 3.4));
    const way: [number, number][] = [[from.x, from.y - .1]];
    for (let i = 1; i <= n && i / n <= reach; i++) { const j = i === n ? 0 : (R(seed * 13 + i) - .5) * .42, u = i / n; way.push([mix(from.x, tx, u) - sin(dir) * j, mix(from.y - .1, ty, u) + cos(dir) * j]); }
    const line = (w: number, st: string, br: boolean) => {
      g.strokeStyle = st; g.lineWidth = w; g.beginPath(); way.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y))); g.stroke();
      if (br) for (let b = 0; b < 3; b++) {                                                      // a branch leaves the stem at one of its own bends, thinner to its end
        let [x, y] = way[floor((.25 + .22 * b) * (way.length - 1))]; const w0 = dir + (b % 2 ? .8 : -.8);
        for (let i = 0; i < 4; i++) { g.lineWidth = w * (.8 - i * .18); g.beginPath(); g.moveTo(x, y); x += cos(w0 + (R(seed + b * 7 + i) - .5) * 1.4) * .15; y += sin(w0 + (R(seed + b * 9 + i) - .5) * 1.4) * .15; g.lineTo(x, y); g.stroke(); }
      }
    };
    if (a > 0) { g.save(); g.globalAlpha *= a; g.lineJoin = g.lineCap = 'round'; line(.2, 'rgba(96,120,255,.16)', false); line(.1, 'rgba(140,170,255,.4)', true); line(.035, 'rgba(244,248,255,.98)', true); g.restore(); light(g, from.x, from.y - .1, .5, '150,176,255', .5 * a); }
    if (k > 0) { light(g, tx, ty + .1, 1.1, '170,190,255', .75 * (1 - cl(k / 300))); shards(g, R, tx, ty, k / 440, 5, CHIPS, .12, .8); piece(g, 'smoke', tx, ty - k / 1400, .4 + k / 900, .8 * bell(k / 520), k / 900); for (let i = 0; i < 9; i++) { const q = cl(k / (220 + R(i) * 260)), w = R(i + 3) * TAU; ember(g, tx + cos(w) * .5 * out(q), ty + sin(w) * .3 * out(q) + .2 * q * q, cos(w) * 4, 0, .018, 1 - q, '190,206,255'); } }
  },
  seal: thrown((g, x, y, _a, u, _s, t) => { light(g, x, y, .62, '255,196,110', .6); piece(g, 'charm', x, y, .4 * (.6 + .4 * cl(u * 4)), cl(u * 6), t / 110); }, .34, (g, s, t, k, R) => {
    const { x, y } = s.to, press = out(k / 190), a = 1 - cl((k - 360) / 380);
    light(g, x, y, .95, '255,190,96', .6 * a); piece(g, 'charm', x, y - .12 * (1 - press), mix(.95, .54, press), .94 * a, mix(t / 110, 0, press));
    for (let i = 0; i < 12; i++) { const q = cl((k - 120) / (330 + R(i) * 200)), w = i / 12 * TAU; ember(g, x + cos(w) * mix(.36, .8, out(q)), y + sin(w) * mix(.36, .7, out(q)), cos(w) * 4, sin(w) * 4, .02, q > 0 ? 1 - q : 0, '255,206,120'); }
  }),
  roots: (g, s, t, k, R, dir) => {
    const x = s.to.x + (s.hit ? 0 : .4) * sin(dir), y = s.to.y + (s.hit ? 0 : .4) * cos(dir);
    if (s.from) for (let i = 1; i < 5; i++) { const u = i / 5; dust(g, R, mix(s.from.x, x, u), mix(s.from.y, y, u) + .06, (t - u * 170) / 420, .45, .7); }
    if (k > -60) { const a = 1 - cl((k - 430) / 260); for (let i = 0; i < 5; i++) { const up = out((k + 60 - i * 26) / 170), m = i % 2 ? 1 : -1, px = x + (i - 2) * .19; g.save(); g.beginPath(); g.rect(px - .5, y - .8, 1, 1.22 + (i % 2) * .05); g.clip(); piece(g, 'twig', px, y + .42 - .36 * up, .36 + R(i) * .12, a, m * (.2 + R(i + 3) * .3), m); g.restore(); } shards(g, R, x, y + .25, (k + 40) / 520, 6, [...CHIPS, 'leaf1'], .12, .8); }
  },
  roar: (g, s, t, k, R, dir) => {
    const from = s.from ?? s.to, D = hypot(s.to.x - from.x, s.to.y - from.y) + (s.hit ? .2 : -.3);
    for (let i = 0; i < 16; i++) { const lag = R(i) * 170, u = cl((t - lag) / 420); if (u <= 0 || u >= 1) continue; const w = dir + (R(i + 9) - .5) * 1.1 * (s.hit ? 1 : 1.7), d = .3 + D * out(u); piece(g, i % 3 ? 'dust' : GREEN[i % 6], from.x + cos(w) * d, from.y + sin(w) * d - .05, i % 3 ? .3 + .5 * u : .16, bell(u) * .9, w + u * 5); }
    if (k > 0 && s.hit) for (let i = 0; i < 3; i++) piece(g, 'smoke', s.to.x + (i - 1) * .22, s.to.y + .1 - k / 2200, .5 + k / 1100, 1.1 * bell(k / 520), i + k / 700);
  },
  mock: thrown((g, x, y, _a, u, _s, t) => { for (let i = 0; i < 4; i++) piece(g, i % 2 ? 'feather' : `flower${i}`, x - i * .11 * (1 - u * .3), y + sin(t / 70 + i * 1.7) * .13, i % 2 ? .26 : .15, 1 - i * .16, t / 160 + i); }, .3, (g, s, _t, k, R) => {
    for (let i = 0; i < 7; i++) { const q = cl(k / (420 + R(i) * 200)), w = R(i + 4) * TAU + q * 5; piece(g, i % 3 ? PETALS[i % 6] : 'feather', s.to.x + cos(w) * .42, s.to.y - .3 + sin(w) * .16 + .4 * q, i % 3 ? .13 : .24, bell(q * .9 + .1), w * 1.5); }
  }),
  song: (g, s, t, k, R) => {
    const from = s.from;
    if (from) for (let i = 0; i < 12; i++) { const u = cl((t - R(i) * 260) / 460); if (u <= 0 || u >= 1) continue; piece(g, PETALS[i % 6], mix(from.x, s.to.x, u) + sin(u * 9 + i) * .1, mix(from.y, s.to.y, u) - .5 * sin(u * PI) + cos(u * 7 + i) * .08, .14, bell(u * .8 + .1), u * 6 + i); }
    if (k > 0) { const a = bell(k / 1050); light(g, s.to.x, s.to.y + .15, .85, '255,214,140', .42 * a, .8); for (let i = 0; i < 9; i++) { const u = cl((k - R(i) * 260) / 760), w = R(i + 6) * TAU + u * 3.6; piece(g, PETALS[i % 6], s.to.x + cos(w) * .42, s.to.y + .36 - u * .85 + sin(w) * .1, .13, bell(u), w); } }
  },
  herbs: (g, s, t, k, R) => {
    const { x, y } = s.to, a = bell(t / 1270); light(g, x, y + .2, .9, '214,240,140', .4 * a, .75);
    if (s.from) for (let i = 0; i < 6; i++) { const u = cl((t - R(i) * 120) / 260); if (u > 0 && u < 1) piece(g, GREEN[i], mix(s.from.x, x, u), mix(s.from.y, y, u) - .4 * sin(u * PI), .15, bell(u * .8 + .1), u * 5 + i); }
    for (let i = 0; i < 13; i++) { const u = cl((k - R(i) * 330) / 780), w = i * 2.4 + u * 4.4, r = .46 * (1 - u * .35); piece(g, GREEN[i % 6], x + cos(w) * r, y + .4 - u * .95 + sin(w) * .13, i % 6 > 3 ? .13 : .17, min(1, u * 6) * (1 - cl((u - .7) / .3)), w + u); }
  },
  gold: (g, s, t, k, R) => {
    const { x, y } = s.to, a = bell(t / 1070); light(g, x, y + .1, .95, '255,204,104', .5 * a);
    if (s.from) for (let i = 0; i < 8; i++) { const u = cl((t - i * 16) / 210); if (u > 0 && u < 1) ember(g, mix(s.from.x, x, u), mix(s.from.y, y, u) - .4 * sin(u * PI), 3, 0, .03, bell(u), '255,214,130'); }
    for (let i = 0; i < 18; i++) { const u = cl((k - R(i) * 380) / 520), w = R(i + 5) * TAU; ember(g, x + cos(w) * .4, y + .42 + sin(w) * .1 - u * (.55 + R(i + 8) * .5), 0, -4, .02 + R(i + 2) * .014, bell(u), '255,214,124'); }
  },
  rage: (g, s, t, _k, R) => {
    const { x, y } = s.to, a = bell(t / 640); light(g, x, y + .1, .95, '224,60,30', .55 * a);
    for (let i = 0; i < 4; i++) flames(g, x + (i - 1.5) * .24, y + .44, .32 * a, t, .8 * a, i);
    for (let i = 0; i < 16; i++) { const u = cl((t - R(i) * 260) / 380), w = R(i + 5) * TAU; ember(g, x + cos(w) * .45 * (1 + u * .4), y + .35 + sin(w) * .1 - u * .9, 0, -5, .024, bell(u), '255,120,60'); }
  },
  ward: (g, s, t, k, R) => {
    const { x, y } = s.to, q = out(t / 190), a = min(1, t / 90) * (1 - cl((k - 470) / 380));
    const px = s.from ? mix(s.from.x, x, q) : x; const py = s.from ? mix(s.from.y, y, q) : y;
    light(g, x, y + .1, .8, '150,190,226', .4 * a); piece(g, 'shield', px + .24, py + .16 - (1 - q) * .25, .4 * mix(1.25, 1, q), .96 * a);
    if (k > 0) { const w = cl(k / 330); g.save(); g.globalAlpha *= .5 * bell(w) * a; g.translate(px + .24, py + .16); g.beginPath(); g.rect(-.12, -.24, .25, .47); g.clip(); light(g, mix(-.3, .3, w), mix(-.3, .22, w), .24, '255,255,250', .95); g.restore(); }
    dust(g, R, x, y + .05, t / 480, .7, .6);
  },
  cleanse: (g, s, t, k, R) => {
    const { x, y } = s.to; light(g, x, y + .1, .9, '232,244,190', .45 * bell((k - 180) / 760));
    for (let i = 0; i < 5; i++) { const u = cl((t - i * 50) / 620), w = i * 1.3 + 1; piece(g, 'smoke', x + cos(w) * .5 * out(u), y + .1 - u * .75, .4 + .4 * u, 1.3 * bell(u * .9 + .08), w + u * 2); }
    for (let i = 0; i < 9; i++) { const u = cl((k - 180 - R(i) * 240) / 560), w = i * 2.4 + u * 3; piece(g, GREEN[i % 6], x + cos(w) * .4, y + .36 - u * .8, .15, bell(u), w); }
  },
  feather: (g, s, t) => {
    const { x, y } = s.to, u = cl(t / 960), a = min(1, t / 140) * (1 - cl((t - 760) / 240));
    light(g, x, y - .1, .7, '222,232,240', .36 * a); piece(g, 'feather', x + sin(u * 8) * .26 * (1 - u * .4), y - .62 + u * .82, .42, a, sin(u * 8 + .8) * .55 + .3);
  },
};

/** One strike at `t` ms of its own time; false when it is over. */
export function drawStrike(g: G, s: Strike, t: number, cellPx = 56): boolean {
  if (t >= lasts(s)) return false;
  grow = growOf(cellPx);
  if (t >= 0) {
    const dir = s.from && (s.from.x !== s.to.x || s.from.y !== s.to.y) ? atan2(s.to.y - s.from.y, s.to.x - s.from.x) : 0;
    g.save(); DRAW[s.way](g, s, t, t - arrives(s), chance(s.seq), dir); g.restore();
  }
  return true;
}

/** Every kind of strike at three moments of its way, and the longest this may take, ms. */
const REHEARSED = [.3, .6, .85], REHEARSE_MS = 900;
let rehearsal: Promise<void> | null = null;
/**
 * The graphics card builds its programs at the first drawing of a light, a line or a turned piece. A browser that had never
 * shown a strike did so when the first one landed, and both screens stood still for 150 ms. Now every kind is drawn once on a
 * spare sheet while the map opens, once for the page.
 */
export function rehearseStrikes(cellPx: number): Promise<void> {
  rehearsal ??= loadStrikes().then(async (sheet) => {
    const c = document.createElement('canvas'), g = sheet && c.getContext('2d'), size = max(24, min(120, cellPx)), until = performance.now() + REHEARSE_MS;
    if (!g) { rehearsal = null; return; }
    c.width = c.height = Math.ceil(size * 5);
    try {
      for (const k of REHEARSED) for (const way of Object.keys(DRAW) as Way[]) {
        if (performance.now() > until) return;
        const s: Strike = { seq: 1, way, from: { x: -1.6, y: -.3 }, to: { x: .4, y: .2 }, hit: true, crit: false, holy: way === 'blade', pin: way === 'arrow' };
        g.setTransform(1, 0, 0, 1, 0, 0);
        g.clearRect(0, 0, c.width, c.height);
        g.setTransform(size, 0, 0, size, c.width / 2, c.height / 2);
        drawStrike(g, s, lasts(s) * k, size);
        (await createImageBitmap(c, 0, 0, 1, 1)).close();      // the drawing is really done now, and nothing is read back
      }
    } finally {
      c.width = c.height = 0;
    }
  }).catch(() => undefined);
  return rehearsal;
}
