/** B5: the keys of the mill go from hand to hand. Every hand is named by the line itself (`from`, `to`, `via`); a picture of
 * the next delivery takes the place of these three when it comes. Drawn out of the accepted portraits. */
import type { Images } from '../bank';
import { smooth } from '../engine/pose';

type Who = 'cat' | 'fed' | 'pool';
const s = (a: number, b: number, t: number) => smooth((t - a) / (b - a));
const mix = (a: number, b: number, k: number) => a + (b - a) * k;

function soft(g: CanvasRenderingContext2D, x: number, y: number, r: number, a: number, h = r): void {
  g.save();
  g.translate(x, y);
  g.scale(1, h / r);
  const l = g.createRadialGradient(0, 0, 0, 0, 0, r);
  l.addColorStop(0, `rgba(8,18,28,${a})`);
  l.addColorStop(.62, `rgba(8,18,28,${a * .82})`);
  l.addColorStop(1, 'rgba(8,18,28,0)');
  g.fillStyle = l;
  g.fillRect(-r, -r, 2 * r, 2 * r);
  g.restore();
}
function face(g: CanvasRenderingContext2D, im: ImageBitmap | undefined, x: number, y: number, w: number, a: number): void {
  if (!im || a <= .002) return;
  g.save();
  g.globalAlpha *= a;
  g.drawImage(im, x - w / 2, y - (w * im.height) / im.width / 2, w, (w * im.height) / im.width);
  g.restore();
}
function ring(g: CanvasRenderingContext2D, bank: Images, x: number, y: number, w: number, turn: number, a = 1): void {
  g.save();
  g.globalAlpha *= a;
  g.translate(x, y);
  soft(g, 6, 26, w * .9, .62, w * .5);
  g.rotate(turn);
  // three keys hang under the ring, as in the hand of the Water Man
  for (const [i, k] of [-.34, .05, .42].entries()) {
    g.save();
    g.translate(Math.sin(k) * w * .34, Math.cos(k) * w * .34);
    g.rotate(-k * .8 - turn * .7);
    const im = bank.ward, h = w * (.98 - i * .06);
    g.drawImage(im, (-h * im.width) / im.height / 2, 0, (h * im.width) / im.height, h);
    g.restore();
  }
  g.drawImage(bank.keyring, -w / 2, -w * .45, w, w * .9);
  g.restore();
}
/** A point of a throwless way: down out of one palm, up into the other. */
const way = (from: [number, number], to: [number, number], k: number, dip: number): [number, number] => [mix(from[0], to[0], k), mix(from[1], to[1], k) + dip * Math.sin(Math.PI * k)];

/** `id`: keysFirst (the Water Man gives them to Katrusya), keysDirect (Katrusya to Fedor), keysVia (through the Water Man), keysDoor. */
export function drawKeys(g: CanvasRenderingContext2D, bank: Images, id: string, t: number, d: number): void {
  const a = s(0, .32, t) * (1 - s(d - .36, d, t));
  if (a <= 0) return;
  g.save();
  g.globalAlpha = a;
  soft(g, 784, 560, 900, .9, 560);
  const at: Record<Who, [number, number]> = id === 'keysVia' ? { cat: [392, 520], pool: [784, 486], fed: [1178, 520] } : { cat: [id === 'keysFirst' ? 1070 : 492, 520], pool: [470, 520], fed: [1078, 520] };
  const palm = (w: Who): [number, number] => [at[w][0] + (w === 'cat' ? 34 : w === 'fed' ? -34 : 0), at[w][1] + 236];
  const sway = .07 * Math.sin(t * 3.1);
  if (id === 'keysFirst') {
    const k = s(1.05, 2.25, t);
    face(g, bank.keys, at.pool[0], at.pool[1], 660, 1 - .35 * k);
    face(g, bank.katAir, at.cat[0], at.cat[1], 600, .55 + .45 * s(.5, 1.5, t));
    const [x, y] = way([at.pool[0] + 40, 690], palm('cat'), k, 40);
    ring(g, bank, x, y, 150, sway + .5 * Math.sin(Math.PI * k), s(.75, 1.05, t));
  } else if (id === 'keysDirect') {
    const k = s(.95, 2.15, t);
    face(g, bank.katAir, at.cat[0], at.cat[1], 620, 1 - .3 * k);
    face(g, k > .5 ? bank.fedEase : bank.fedAir, at.fed[0], at.fed[1], 620, .6 + .4 * k);
    const [x, y] = way(palm('cat'), palm('fed'), k, 34);
    ring(g, bank, x, y, 150, sway - .4 * Math.sin(Math.PI * k), s(.3, .6, t));
  } else if (id === 'keysVia') {
    const one = s(.9, 1.95, t), two = s(2.75, 3.85, t);
    face(g, bank.katAir, at.cat[0], at.cat[1], 520, 1 - .45 * one);
    face(g, bank.fedAir, at.fed[0], at.fed[1], 520, .35 + .65 * two);
    face(g, bank.waterman, at.pool[0], at.pool[1], 640, .4 + .6 * one - .4 * two);
    const p = two > 0 ? way(palm('pool'), palm('fed'), two, 30) : way(palm('cat'), palm('pool'), one, 30);
    ring(g, bank, p[0], p[1], 140, sway + .35 * Math.sin(Math.PI * (one + two)), s(.3, .6, t));
  } else {
    const k = s(.6, 1.3, t), turn = s(1.45, 2.1, t);
    face(g, bank.katAir, 470, 520, 600, 1);
    face(g, bank.gateClose, 1070, 540, 640, 1);
    const [x, y] = way([504, 756], [1000, 600], k, 26);
    ring(g, bank, x, y, 140, sway * (1 - k) - 1.5 * turn, s(.25, .5, t));
  }
  g.restore();
}

/** The same in small on the map, for the screens that have no picture over it. */
export function drawKeysSmall(g: CanvasRenderingContext2D, bank: Images, age: number, d: number, points: [number, number][]): void {
  if (!points.length) return;
  const k = Math.min(1, Math.max(0, age / d - .2) / .6) * (points.length - 1), i = Math.min(points.length - 2, Math.floor(k));
  const [x, y] = points.length === 1 ? points[0] : way(points[i], points[i + 1], smooth(k - i), 10);
  g.save();
  ring(g, bank, x, y, 34, .1 * Math.sin(age * 3), s(0, .3, age) * (1 - s(d - .3, d, age)));
  g.restore();
}
