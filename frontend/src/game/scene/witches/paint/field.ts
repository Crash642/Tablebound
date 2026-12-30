/** B5: Bald Mountain and the mill: the pose comes out of the open look, the gestures have the names D4 gave them. */
import type { Bank } from '../bank';
import { fieldRenderer8, type FieldAsk, type FieldPose } from '../engine/field';
import { publicPose, ramp, settings9, smooth } from '../engine/pose';
import { ageOf, D4, type Gesture } from '../gesture';
import type { Look } from '../look';
import { CONTRACT, FOOTING } from '../slots';
import type { Drawn as Said } from '../d10';
import type { Spot } from '../../spots';
import { canvas, enemies, partTime, quietGesture, wasThere, type Drawn, type Moment, type Painter, type Slots, type Thin } from './painter';

const HILL: Record<string, string> = { 'hill.thread': 'HG', 'hill.wash': 'HW', 'hill.jerk': 'jerk', 'hill.knock': 'knock' };
/** The people a gesture is about, when the data has already taken them away. */
const GONE: Record<string, RegExp> = { H01: /^(guard|pole\d)$/, 'hill.call': /^boy\d$/, 'enemy.wolf': /^mom$/ };
const TOUCH = .46, TURN = 2.86;
/** The circle of a blow: who and what a hand-over draws in the place of the map's own. */
const RITE: readonly string[] = ['yav', 'w1', 'w2', 'w3', 'w4', 'w5', 'mom', 'kat', 'pot', 'bucket'];
/** A blow, s, and how fast one picture of the circle goes over into the next: at rest, in a blow, flying away, falling. */
const BLOW = 1.31, SOFT = .14;
/** The pot is as wide as three cells: a hero in one of the eight round its middle stands on boards, never in the water. */
const POT = [7, 4], BOARDS_MS = 260;
/** Where the ritual at its one size has its people: the angle of the shoulder round the pot, the shoulder in the figure, the height. */
const CIRCLE: Record<string, readonly [number, number, number, number]> = {
  yav: [-26, -19, -23, 157], w1: [15, -16, -23, 157], w2: [62, -37, -11, 127], w3: [116, 17, -21, 126], w4: [164, 21, -21, 157], w5: [211, 12, -17, 177], mom: [269, 10, -16, 156],
};
/** The people of the circle as they stand there, in cells, with the cells the rules know them in. */
export function spotsOf(look: Look, away: readonly string[] = []): Spot[] {
  return Object.entries(CIRCLE).flatMap(([k, [deg, sx, sy, h]]) => {
    const n = away.includes(k) ? undefined : look.get(k), a = deg * Math.PI / 180, x = 840 + 291 * Math.cos(a) - sx, y = 504 + 291 * Math.sin(a) - sy;
    return n ? [{ id: n.id, cell: [n.x, n.y] as const, box: [(x - 38) / 112, (y - h * .48) / 112, (x + 38) / 112, (y + h * .48) / 112] as const }] : [];
  });
}
/** Where the seven spoons meet the rim, clockwise from the right, and how far from the middle. */
export const MARKS = [-26, 15, 62, 116, 164, 211, 269], MARK_R = 184;
/** What is left of a token that stands before the mark of a blow, while the blow is told: it comes back when the ring has gone over the water. */
const THIN = .26;
export function beforeMark(n: number, age: number, cells: readonly (readonly [number, number])[]): Thin[] {
  const deg = MARKS[n - 1], u = smooth((age - .1) / .2) * (1 - smooth((age - .98) / .32));
  if (deg === undefined || u <= 0) return [];
  const a = deg * Math.PI / 180, mx = 840 + MARK_R * Math.cos(a), my = 504 + MARK_R * Math.sin(a);
  return cells.filter(([x, y]) => Math.hypot((x + .5) * 112 - mx, (y + .5) * 112 - my) < 66).map(([x, y]) => ({ x, y, a: 1 - (1 - THIN) * u }));
}
/** The mark itself stays open for as long as the marks are counted: no token lies over one, whoever stands on its cell or beside it. */
const SEE = .165;
export function openMarks(cells: readonly (readonly [number, number])[], thin: readonly Thin[] = []): Thin[] {
  const out = [...thin];
  for (const [x, y] of cells) for (const deg of MARKS) {
    const a = deg * Math.PI / 180, mx = 7.5 + MARK_R / 112 * Math.cos(a) - x, my = 4.5 + MARK_R / 112 * Math.sin(a) - y;
    if (Math.hypot(mx - Math.min(1, Math.max(0, mx)), my - Math.min(1, Math.max(0, my))) >= SEE) continue;
    const i = out.findIndex((q) => q.x === x && q.y === y), at: Thin = { x, y, a: out[i]?.a ?? 1, see: [mx, my, SEE] };
    if (i < 0) out.push(at); else out[i] = at;
  }
  return out;
}
/** A real figure of a player lets nothing through: the heat of the blow runs along the rim to both sides of its cell. */
function heat(g: CanvasRenderingContext2D, n: number, age: number): void {
  const k = age < TOUCH ? 0 : Math.exp(-(age - TOUCH) * 1.7) * (1 - smooth((age - .95) / .35));
  if (k <= .01) return;
  const at = MARKS[n - 1] * Math.PI / 180;
  g.save();
  g.globalCompositeOperation = 'lighter';
  g.lineCap = 'butt';
  for (let i = -26; i < 26; i++) {
    const u = (Math.abs(i + .5) - .5) / 26, a = at + i * .027;
    g.strokeStyle = `rgba(255,${Math.round(178 - 90 * u)},${Math.round(84 - 60 * u)},${(k * .8 * (1 - u) ** 1.4).toFixed(3)})`;
    g.lineWidth = 17 - 7 * u;
    g.beginPath();
    g.arc(840, 504, MARK_R, a, a + .0285);
    g.stroke();
  }
  g.restore();
}
export const atPot = ([x, y]: readonly [number, number]): boolean => Math.max(Math.abs(x - POT[0]), Math.abs(y - POT[1])) === 1;

/** Boards from the middle of the cell out onto the rim of the pot, their irons across. */
function layBoards(g: CanvasRenderingContext2D, plank: ImageBitmap, [x, y]: readonly [number, number], alpha: number): void {
  const X = (x + .5) * 112, Y = (y + .5) * 112, long = 128, wide = 114, half = plank.width * .5, cut = Math.min(half, long / 2 * plank.height / wide);
  g.save();
  g.globalAlpha = alpha;
  g.translate(X, Y);
  g.rotate(Math.atan2(y - POT[1], x - POT[0]));
  g.shadowColor = 'rgba(4,8,18,.9)';
  g.shadowBlur = 18;
  g.shadowOffsetX = -4;
  g.shadowOffsetY = 7;
  g.fillStyle = '#2b1a12';
  g.fillRect(-long / 2 + 2, -wide / 2 + 2, long - 4, wide - 4);
  g.shadowColor = 'transparent';
  g.drawImage(plank, 0, 0, cut, plank.height, -long / 2, -wide / 2, long / 2, wide);
  g.drawImage(plank, plank.width - cut, 0, cut, plank.height, 0, -wide / 2, long / 2, wide);
  // the night of the hill lies on them as on everything there
  g.fillStyle = 'rgba(12,22,44,.34)';
  g.fillRect(-long / 2, -wide / 2, long, wide);
  g.restore();
}

/** The golden thread from the water to the seventh spoon, by the two points the picture itself has named. */
export function threadOf({ rimCenter: r, threadAnchor: a }: Said): readonly number[] {
  if (!r || !a) return [810, 522, 878, 376, 818, 509, 829, 442];
  const [x, y] = [r[0] - 30, r[1] + 18], [w, h] = [a[0] - x, a[1] - y];
  return [x, y, a[0], a[1], x + .12 * w, y + .09 * h, x + .28 * w, y + .55 * h];
}

/** The pose of the hill or of the mill as this screen may show it. */
export function poseOf(scene: 'hill' | 'mill', look: Look, extra: readonly string[] = [], without: readonly string[] = []): FieldPose {
  const s = look.s, names = [...new Set([...look.ids(), ...extra])].filter((k) => !without.includes(k));
  const pose = publicPose(scene, { npcs: names.map((k) => ({ id: `${scene}.${k}` })), enemies: [], exits: s.exits, scene: { look: s.scene.look, stage: { params: s.scene.stage.params } } });
  if (scene === 'mill') {
    if (!names.includes('stone')) { pose.art.knot = 'hidden'; if (pose.art.mother === 'fallen') pose.art.mother = 'hidden'; }
    if (!names.includes('wheel')) Object.assign(pose.art, { wheel: 'hidden', flow: 'hidden' });
  }
  return pose;
}

export function fieldPainter(scene: 'hill' | 'mill', raster: HTMLCanvasElement, bank: Bank, still: boolean, slots: Slots, plank?: ImageBitmap): Painter {
  const paint = fieldRenderer8(raster, bank.images);
  const o = settings9({ publicOnly: true, order: [], heroes: 0, env: !still, particles: !still, rain: !still, big: false });
  /** told here, not yet in the data: the three have flown away; the wheel has begun to turn */
  let flown = false, started = false, melt: [HTMLCanvasElement, CanvasRenderingContext2D] | null = null, drawnAt = -1;
  const boards = new Map<string, { at: readonly [number, number]; a: number }>();

  function draw(m: Moment): Drawn {
    const { look, now, T } = m, extra: string[] = [], without: string[] = [], foes: string[] = [];
    if (flown && !['mom', 'yav', 'kat'].some((k) => look.has(k))) flown = false;
    if (started && (look.on('wheel') || look.on('jammed') || !look.has('wheel'))) started = false;
    for (const g of m.going) {
      const was = wasThere(g), lost = GONE[g.part?.id === 'H01' ? 'H01' : g.fx];
      if (lost && was) for (const k of was.ids()) if (lost.test(k) && !look.has(k)) extra.push(k);
      if (g.fx === 'hill.leave' && g.params.who === 'kat' && was?.has('kat')) extra.push('kat');
      if (g.fx === 'hill.leave' && g.params.who === 'all') flown = true;
      if (g.fx === 'mill.start') started = true;
      if (g.fx === 'boys') { without.push('boy1'); extra.push('boy2'); }
    }
    const pose = poseOf(scene, look, extra, without), q: FieldAsk = { scene, t: T, key: 'view', pose, quiet: m.quiet };
    const act = (key: string, d: number, age: number, from = scene === 'hill' ? 'H11' : 'M10', hit = 0) => {
      q.key = key;
      q.local = Math.min(age, d);
      q.touch = TOUCH;
      q.act = { key, from, to: key, hit, duration: d };
    };
    if (slots.has('hill.kat')) q.kat = (g, x, y, n) => { slots.lay(g, 'hill.kat', { variant: `spent${n}`, age: 0, now, at: [x, y] }); };
    const cells = (look.s.stand ?? []).filter((at) => look.has('pot') && atPot(at));
    // from its second round on the ritual stands there from the first look at the hill to the last, always at one size
    q.whole = CONTRACT > 1 && slots.has('hill.ritual');
    if (slots.has('hill.ritual')) q.ritual = (g, n, age, open, spent) => {
      const visibleIds = RITE.filter((k) => open.includes(k));
      // the round before knows only the whole circle: with one of them in the fog the map draws those who are open itself
      if (CONTRACT < 2 && visibleIds.length < RITE.length) return null;
      const said = slots.lay(g, 'hill.ritual', { ...(n ? { variant: `strike${n}`, age: age * 1000, now } : { rest: true, age: 0, now: still ? 0 : now }), visibleIds,
        // the blows are told in a blow too: whoever strikes may stand in the fog, the marks on the rim are open all the same
        ...(CONTRACT > 1 ? { grass: false, spent: n ? n - Number(age < TOUCH) : spent } : {}), ...(FOOTING ? { heroCells: cells } : {}) });
      const way = said && open.includes('pot') && open.includes('mom') ? threadOf(said) : undefined;
      return said && { way, thread: pose.art.gold && way ? way : null };
    };
    const bypass = pose.art.flow === 'bypass';
    if (pose.art.wheel === 'turning' || (started && pose.art.wheel !== 'hidden')) {
      pose.art.wheel = 'turning';
      q.rpm = 1;
      q.angle = T * TURN;
    }
    if (flown) q.leave = 1;
    for (const g of m.going) {
      const { fx, params: p } = g, age = ageOf(g, now), d = D4[fx] ?? g.d, u = age / d;
      if (fx === 'hill.strike' && typeof p.n === 'number') act('seventh', d, age, 'H11', p.n);
      else if (fx === 'hill.look' && look.has('pot')) act(`look${String(p.n)}_0`, d, age);
      else if (fx === 'hill.fall') q.fall = smooth(u);
      else if (fx === 'hill.leave') { if (p.who === 'all') q.leave = smooth(u); else if (pose.visible.includes('kat')) q.katLeave = smooth(u); }
      else if (fx === 'hill.call') { act('H10', d, age); q.call = smooth(u); }
      else if (fx in HILL && look.has('pot')) { act(HILL[fx], d, age); if (fx === 'hill.knock' && p.left === 0) q.mute = true; }
      else if (fx === 'boys') act('H02', d, p.back ? d - Math.min(age, d) : age);
      else if (fx === 'enemy.bear') { const his = enemies(m, /black|bear|guard/); if (his.length) { foes.push(...his); pose.art.phase = 'fight'; pose.visible = pose.visible.filter((k) => k !== 'guard'); act('H03', d, age); } }
      else if (fx === 'mill.test' && look.has('stone')) { q.near = p.near === true; act(p.thread === 'loop' ? 'ta' : 'tb', d, age); }
      else if (fx === 'mill.lid') q.open = smooth(u);
      else if (fx === 'mill.wolfdown') q.open = 0;
      else if (fx === 'mill.water') act('M11', d, age);
      else if (fx === 'mill.trunk') act('M12', d, age, bypass ? 'M11' : 'M10');
      else if (fx === 'mill.start' && pose.art.wheel !== 'hidden') {
        act('M13', d, age, 'M12');
        q.rpm = smooth((u - .49) / .31);
        q.angle = TURN * (T - age + ramp(age, d) + d * (.49 + .155));
      } else if (fx === 'mill.jam') act(bypass ? 'M16' : 'M15', d, age, bypass ? 'M11' : 'M10');
      else if (fx === 'mill.loop' && look.has('stone')) act('M23', d, age);
      else if (fx === 'mill.undone' && look.has('stone')) act('M24', d, age);
      else if (fx === 'enemy.wolf') { const her = enemies(m, /wolf/); foes.push(...her); pose.art.mother = 'wolf'; pose.visible = pose.visible.filter((k) => k !== 'mom'); act('M21', d, age); }
      // the same thing told in small on the map: only where no picture lies over the board
      if (g.part?.show.act && (!m.quiet || g.part.id === 'H01' || g.part.id === 'entrance' || g.part.id === 'reveal')) {
        const { show } = g.part;
        act(show.act!, show.whole ?? show.d, partTime(g, now));
        if (show.mute) q.mute = true;
      }
    }
    paint(q, o);
    if (q.whole && !still) {
      // a blow, a flight and a fall come out of the circle at rest and a blow goes back into it: one goes over into the other.
      // From D10.2.1 on (`FOOTING`) a blow lives by the clock of the rest itself, and there is nothing to go over
      const hit = q.act?.hit ?? 0, away = m.going.filter((g) => g.fx === 'hill.fall' || g.fx === 'hill.leave').map((g) => ageOf(g, now)).filter((a) => a < SOFT);
      const calm = (spent: unknown, more: Partial<FieldAsk> = {}): FieldAsk => ({ ...q, act: undefined, local: undefined, ...more, pose: { ...pose, art: { ...pose.art, spent: spent as number } } });
      if (hit && !FOOTING) {
        const age = q.local!, own = Math.min(smooth(age / SOFT), smooth((BLOW - age) / SOFT));
        if (own < 1) over(calm(hit - Number(age < TOUCH)), own);
      } else if (!hit && away.length) {
        const before = calm(pose.art.spent, { leave: undefined, katLeave: undefined, fall: undefined });
        if (before.pose.art.phase === 'broken') before.pose.art.phase = 'struck';
        over(before, smooth(Math.min(...away) / SOFT));
      }
    }
    if (plank && q.whole) {
      const step = still || drawnAt < 0 ? 1 : Math.max(0, now - drawnAt) / BOARDS_MS, on = new Set(cells.map(String));
      for (const at of cells) if (!boards.has(String(at))) boards.set(String(at), { at, a: 0 });
      for (const [k, b] of boards) {
        b.a = Math.min(1, b.a + (on.has(k) ? step : -step));
        if (b.a <= 0 && !on.has(k)) boards.delete(k); else layBoards(raster.getContext('2d')!, plank, b.at, smooth(b.a));
      }
      drawnAt = now;
    }
    // one of the first six with a hero before its mark (over the seventh lies the picture)
    const blow = m.going.find((g) => g.fx === 'hill.strike' && typeof g.params.n === 'number'), faint = blow ? beforeMark(blow.params.n as number, ageOf(blow, now), cells) : [];
    const thin = q.whole && (blow || pose.art.phase === 'ritual') ? openMarks(cells, faint) : faint;
    if (blow && faint.length) heat(raster.getContext('2d')!, blow.params.n as number, ageOf(blow, now));
    return { figures: [...look.full(look.ids()), ...foes], things: [], ...(thin.length ? { thin } : {}), ...(q.whole ? { spots: spotsOf(look, flown ? ['mom', 'yav'] : []) } : {}) };
  }

  /** What has just been drawn, `own` of it, over another moment of the same hill (the hill is opaque). */
  function over(q: FieldAsk, own: number): void {
    const [c, g] = (melt ??= canvas());
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.globalAlpha = 1;
    g.drawImage(raster, 0, 0);
    paint(q, o);
    const to = raster.getContext('2d')!;
    to.save();
    to.setTransform(1, 0, 0, 1, 0, 0);
    to.globalAlpha = own;
    to.globalCompositeOperation = 'source-over';
    to.drawImage(c, 0, 0);
    to.restore();
  }

  return {
    draw,
    change(was, is, now): Gesture[] {
      if (scene !== 'hill') return [];
      // one of the boys has walked his round: the same figure, now on the other side
      const on = (l: Look) => [l.has('boy1'), l.has('boy2')].join();
      if (on(was) === 'true,false' && on(is) === 'false,true') return [quietGesture('boys', now, 1.73)];
      if (on(was) === 'false,true' && on(is) === 'true,false') return [quietGesture('boys', now, 1.73, { back: true })];
      return [];
    },
    dispose: () => { paint.dispose(); if (melt) melt[0].width = melt[0].height = 0; melt = null; },
  };
}
