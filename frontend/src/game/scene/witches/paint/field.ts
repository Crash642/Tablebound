/** B5: Bald Mountain and the mill: the pose comes out of the open look, the gestures have the names D4 gave them. */
import type { Bank } from '../bank';
import { fieldRenderer8, type FieldAsk, type FieldPose } from '../engine/field';
import { publicPose, ramp, settings9, smooth } from '../engine/pose';
import { ageOf, D4, type Gesture } from '../gesture';
import type { Look } from '../look';
import { CONTRACT } from '../slots';
import type { Drawn as Said } from '../d10';
import { canvas, enemies, partTime, quietGesture, wasThere, type Drawn, type Moment, type Painter, type Slots } from './painter';

const HILL: Record<string, string> = { 'hill.thread': 'HG', 'hill.wash': 'HW', 'hill.jerk': 'jerk', 'hill.knock': 'knock' };
/** The people a gesture is about, when the data has already taken them away. */
const GONE: Record<string, RegExp> = { H01: /^(guard|pole\d)$/, 'hill.call': /^boy\d$/, 'enemy.wolf': /^mom$/ };
const TOUCH = .46, TURN = 2.86;
/** The circle of a blow: who and what a hand-over draws in the place of the map's own. */
const RITE: readonly string[] = ['yav', 'w1', 'w2', 'w3', 'w4', 'w5', 'mom', 'kat', 'pot', 'bucket'];
/** A blow, s, and how fast the circle of the hand-over comes out of the map's own and goes back into it. */
const BLOW = 1.31, COMES = .14, GOES = .18;
/** The water of a blow lies wider than its cell: a drawn token this near to its middle steps aside while the blow lasts. */
const WATER = [840, 504, 230];
export const atWater = ({ x, y }: { x: number; y: number }): boolean => Math.hypot((x + .5) * 112 - WATER[0], (y + .5) * 112 - WATER[1]) < WATER[2];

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

export function fieldPainter(scene: 'hill' | 'mill', raster: HTMLCanvasElement, bank: Bank, still: boolean, slots: Slots): Painter {
  const paint = fieldRenderer8(raster, bank.images);
  const o = settings9({ publicOnly: true, order: [], heroes: 0, env: !still, particles: !still, rain: !still, big: false });
  /** told here, not yet in the data: the three have flown away; the wheel has begun to turn */
  let flown = false, started = false, melt: [HTMLCanvasElement, CanvasRenderingContext2D] | null = null;

  function draw(m: Moment): Drawn {
    const { look, now, T } = m, extra: string[] = [], without: string[] = [], foes: string[] = [];
    let wide = false;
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
    if (slots.has('hill.ritual')) q.ritual = (g, n, age, open) => {
      const visibleIds = RITE.filter((k) => open.includes(k));
      // the round before knows only the whole circle: with one of them in the fog the map draws those who are open itself
      if (CONTRACT < 2 && visibleIds.length < RITE.length) return null;
      const said = slots.lay(g, 'hill.ritual', { variant: `strike${n}`, age: age * 1000, now, visibleIds });
      wide = !!said && CONTRACT > 1 && visibleIds.includes('pot');
      return said && { thread: pose.art.gold && open.includes('pot') && open.includes('mom') ? threadOf(said) : null };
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
    // from its second round on the circle of a blow stands larger than the one that waits: they melt into each other, nothing jumps
    const age = q.act?.hit && CONTRACT > 1 && slots.has('hill.ritual') ? q.local! : -1, own = age < 0 ? 0 : 1 - Math.min(smooth(age / COMES), smooth((BLOW - age) / GOES));
    if (own > 0) {
      const [c, g] = (melt ??= canvas());
      g.setTransform(1, 0, 0, 1, 0, 0);
      g.globalAlpha = 1;
      g.drawImage(raster, 0, 0);
      paint({ ...q, act: undefined, local: undefined, ritual: undefined, pose: { ...pose, art: { ...pose.art, spent: q.act!.hit - Number(age < TOUCH) } } }, o);
      const to = raster.getContext('2d')!;
      to.save();
      to.setTransform(1, 0, 0, 1, 0, 0);
      to.globalAlpha = 1 - own;
      to.globalCompositeOperation = 'source-over';
      to.drawImage(c, 0, 0);
      to.restore();
    }
    const aside = wide && own < .5 ? look.s.heroes.filter(atWater).map((h) => h.id) : [];
    return { figures: [...look.full(look.ids()), ...foes, ...aside], things: [] };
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
