/** B5: Bald Mountain and the mill: the pose comes out of the open look, the gestures have the names D4 gave them. */
import type { Bank } from '../bank';
import { fieldRenderer8, type FieldAsk, type FieldPose } from '../engine/field';
import { publicPose, ramp, settings9, smooth } from '../engine/pose';
import { ageOf, D4, type Gesture } from '../gesture';
import type { Look } from '../look';
import { enemies, partTime, quietGesture, wasThere, type Drawn, type Moment, type Painter, type Slots } from './painter';

const HILL: Record<string, string> = { 'hill.thread': 'HG', 'hill.wash': 'HW', 'hill.jerk': 'jerk', 'hill.knock': 'knock' };
/** The people a gesture is about, when the data has already taken them away. */
const GONE: Record<string, RegExp> = { H01: /^(guard|pole\d)$/, 'hill.call': /^boy\d$/, 'enemy.wolf': /^mom$/ };
const TOUCH = .46, TURN = 2.86;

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
  let flown = false, started = false;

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
    if (slots.has('hill.ritual')) q.ritual = (g, n, age) => slots.lay(g, 'hill.ritual', { variant: `strike${n}`, age: age * 1000, now });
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
    return { figures: [...look.full(look.ids()), ...foes], things: [] };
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
    dispose: () => { paint.dispose(); },
  };
}
