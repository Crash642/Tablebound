/** B5: the house, the cellar, the slope, the yard and the dawn. The map stands as the open look says; a card of the story
 * moves only what it is about. */
import type { Bank } from '../bank';
import { settings9 } from '../engine/pose';
import { rooms9 } from '../engine/rooms';
import { ageOf, type Gesture } from '../gesture';
import { CONTRACT } from '../slots';
import type { Look } from '../look';
import type { SceneState } from '../../api';
import { partOf, SHOWS, type Part } from '../shows';
import { falling, partTime, quietGesture, wasThere, type Drawn, type Moment, type Painter, type Slots } from './painter';

export type Room = 'house' | 'below' | 'slope' | 'court' | 'dawn';
/** Fedor stands with the sabre, seconds of his show; it is over when he holds it out. */
const STAND = 2.2, HELD = 4.2;
/** How his show is asked for at `ms`. Standing he has a pose of his own from the second round on; before it his show was held there,
 * and it stands a little aside: in D10.1 the blade he holds out lies under the line of the grid to the last hair and cannot be seen. */
export const stance = (ms: number, contract: number = CONTRACT): { variant?: string; age: number; still?: boolean; at?: [number, number] } =>
  contract < 2 ? { age: ms, at: [626, 728] } : ms === STAND * 1000 ? { variant: 'halt', age: 0, still: true } : ms >= HELD * 1000 ? { age: ms, still: true } : { age: ms };
const REST: Record<Room, string> = { house: 'HA01', below: 'BE01', slope: 'SL01', court: 'CO01', dawn: 'fin1' };
/** The shows that are cards of these rooms. */
const CARD = /^([A-Z]{2}\d\d\/|fin|missing)/;
const POSTS = ['1', '2', '3', '4', '5', 'al', 'mid', 'rav'];
/** Cells of the posts the watch can be seen at (the map's own data, `spots` of the picture). */
const SPOT: Record<string, [number, number]> = {
  p1: [13, 8], p2: [9, 8], p3: [6, 9], p4: [5, 9], p5: [12, 9], pal: [15, 9], pmid: [20, 9], prav: [22, 15],
  d1: [7, 9], d2: [11, 8], d3: [14, 8], d4: [15, 8], d5: [8, 8], dal: [17, 9], dmid: [19, 8], drav: [25, 14],
};
const DOWN: Record<'p' | 'd', [number, number][]> = { p: [[1182, 706], [1217, 803]], d: [[1291, 494], [1341, 685]] };
const middle = (k: string): [number, number] => [(SPOT[k][0] + .5) * 56, (SPOT[k][1] + .5) * 56];
const post = (l: Look, who: 'p' | 'd'): string | null => POSTS.find((k) => l.has(who + k)) ?? null;

/** Is a line with this show open now? (told or not: a load finds it open too) */
export const shown = (s: SceneState, ...ids: string[]): boolean => !!s.lines?.some((l) => l.cues.some((c) => typeof c.params.show === 'string' && ids.includes(c.params.show)));

function facts(room: Room, l: Look): { now: Record<string, unknown>; box?: number; toy?: number } {
  const on = (k: string) => l.on(k);
  switch (room) {
    case 'house': return { now: { night: on('night') && !shown(l.s, 'HA09/0', 'HA09/1'), bench: on('night'), kat: l.has('kat2') ? 'kat2' : l.has('kat1') ? 'kat1' : null, away: on('flew'), cellar: l.has('cellar'), hatch: on('hatch'), boot: on('boot'),
      // the candle goes out and he lies down only with the last knock of the watch: until that line he still sits at the table
      asleep: on('night') && !shown(l.s, 'HA09/0', 'HA09/1') } };
    case 'below': return { now: {}, box: on('cracked') ? (on('potout') ? 7 : 6) : on('boxjam') && !on('box') ? 5 : on('box') ? (on('potout') ? 2 : 1) : 0,
      toy: on('modelwon') ? (shown(l.s, 'BE07/0') ? 1 : 2) : on('model') ? 3 : 0 };
    case 'slope': return { now: { p: post(l, 'p'), d: post(l, 'd'), pinp: on('pinp'), pind: on('pind'), alarm: on('alarm'), oldout: on('oldout'), spare: on('spare'), roostout: on('roostout'),
      crow: l.has('crow'), devil: l.has('devil') && !on('devhid'), braid: l.has('braid') && !on('braidout'), shut: on('lamp_shut'),
      raised: on('ringing') && !on('rang') && !on('muted'), muted: on('muted') } };
    case 'court': return { now: { fed: shown(l.s, 'CO01/w') ? null : l.has('fed1') ? 'fed1' : l.has('fed2') ? 'fed2' : null, yav: l.has('yav'), free: on('freed') } };
    case 'dawn': return { now: {} };
  }
}
const WHO: Record<string, readonly string[]> = { fed: ['fed', 'fed1', 'fed2'], kat: ['kat1', 'kat2', 'cat'], ser: ['ser'], mush: ['mush'], crow: ['crow'], devil: ['devil'], yav: ['yav'] };

/** The people of an ending stand where its open line has brought them, also on a screen that has only just come. */
const dawnAsk = (part: Part, t: number, o: Record<string, unknown>) =>
  ({ e: { card: part.id, v: 0, d: part.to, id: part.id, lineNo: part.line ?? 0 }, t: Math.min(t, part.show.holds?.[part.line ?? 0] ?? part.to), o: { ...o, go: true } });
const openDawn = ({ look, coming }: Moment): Part | null => look.s.lines?.filter((l) => !coming?.(l.play)).flatMap((l) => l.cues.map(partOf)).find((p) => p?.line !== undefined) ?? null;

/** B5.4: the raven who has seen the heroes. He flies up to them, sits there, and is back on his post when the show is over:
 *  the post is where the game keeps him, and he may not get there without a flight. */
const CROW = 'SL12/5', UP = 5.1 * .12, SAT = 5.1 * .47, BACK = 4;
export const perch = (t: number): number => (t <= BACK ? t : SAT - (SAT - UP) * Math.min(1, (t - BACK) / (5.1 - BACK)));

/** In the mist nobody sees him. What the line says is answered where the heroes stand: a shadow of two wings goes over their light.
 *  It is the same on both sides and does not move aside, so that it tells neither where he was nor where he is. */
export const SHADE = 1.5;
export const wings = (t: number, still = false): { a: number; k: number } | null => {
  if (t < .45 || t > .45 + SHADE) return null;
  const u = (t - .45) / SHADE;
  return { a: still ? .5 : .62 * Math.min(1, u / .16, (1 - u) / .3), k: still ? 1 : .74 + .26 * Math.cos(u * Math.PI * 4) };
};
/** The hero nearest to the middle of the party: always a cell that is seen. */
export function amid(cells: SceneState['stand']): readonly [number, number] | null {
  if (!cells?.length) return null;
  const x = cells.reduce((n, c) => n + c[0], 0) / cells.length, y = cells.reduce((n, c) => n + c[1], 0) / cells.length;
  return [...cells].sort((a, b) => Math.hypot(a[0] - x, a[1] - y) - Math.hypot(b[0] - x, b[1] - y) || a[0] - b[0] || a[1] - b[1])[0];
}
function shade(g: CanvasRenderingContext2D, [cx, cy]: readonly [number, number], { a, k }: { a: number; k: number }): void {
  g.save();
  g.translate((cx + .5) * 56, (cy + .5) * 56);
  g.fillStyle = '#03060d';
  for (const soft of [1.12, 1.06, 1]) {                // the edge of a shadow is soft
    g.globalAlpha = a * (soft === 1 ? .62 : .3);
    for (const side of [-1, 1]) {
      g.save(); g.scale(side * k * soft, soft);
      g.beginPath(); g.moveTo(0, -30);
      g.bezierCurveTo(40, -74, 104, -92, 176, -58);
      for (const [x, y] of [[150, -40], [168, -14], [134, -12], [146, 18], [108, 8], [112, 42], [72, 20], [46, 40]]) g.lineTo(x, y);
      g.quadraticCurveTo(22, 26, 0, 46); g.closePath(); g.fill(); g.restore();
    }
  }
  g.restore();
}

/** What the engine is asked for: used by the map and by the pictures over it alike. */
export function roomAsk(room: Room, m: Moment): { e: Parameters<ReturnType<typeof rooms9>>[0]; t: number; o: Record<string, unknown> } {
  const { look, now, T } = m, f = facts(room, look);
  const g = m.going.filter((x) => x.part && (CARD.test(x.part.id) || x.part.show.ground)).at(-1), walk = m.going.find((x) => x.fx === 'walk');
  const was = g ? wasThere(g) : null, o: Record<string, unknown> = { T, now: f.now, go: false, box: f.box ?? 0, toy: f.toy ?? 0 };
  o.who = (name: string) => { const ids = WHO[name]; return !ids || room === 'dawn' || ids.some((k) => look.has(k) || was?.has(k)); };
  o.guards = ['p', 'd'].filter((k) => f.now[k]).length;
  if (walk) f.now.walk = walk.params.way && Object.fromEntries(Object.entries(walk.params.way as Record<string, [number, number][]>).map(([k, from]) => [k, { from, u: Math.min(1, ageOf(walk, now) / walk.d) }]));
  if (!g && room === 'dawn') { const p = openDawn(m); if (p) return dawnAsk(p, p.to, o); }
  if (!g) return { e: { card: REST[room], v: 9, d: 1, blank: room === 'dawn' }, t: 9, o };
  // a story that has its own picture over the board: the map plays the card that belongs to it
  const part = g.part!, [id, from0, to0] = part.show.ground ?? [part.id, 0, 0], [card, v] = id.split('/');
  const t0 = part.show.ground ? Math.min(to0, from0 + ageOf(g, now)) : partTime(g, now);
  // he runs in, stands, and only then holds the sabre out: the accepted card in the time of its two lines
  const t = id === 'CO01/0' ? part.show.d * (t0 < STAND ? .69 * t0 / STAND : .69 + .31 * (t0 - STAND) / (part.show.d - STAND)) : id === CROW ? perch(t0) : t0;
  o.go = true;
  if (part.order) o.order = part.order;
  if (room === 'dawn') return dawnAsk(part, t, o);
  return { e: { card, v: Number(v ?? 0), d: SHOWS[id].d, id }, t, o };
}

/** The second of the picture CO04 at which she is on her way from the gate. */
const CAME = 2.9;

export function roomsPainter(room: Room, raster: HTMLCanvasElement, bank: Bank, still: boolean, slots: Slots): Painter {
  const g = raster.getContext('2d')!, paint = rooms9(raster, bank.images), base = settings9({ publicOnly: true, order: [], guards: 0, env: !still, particles: !still, sheet: 'ground' });
  const gate = falling();
  let last: Part | null = null;
  /** The data puts Yavdokha by the well with the first line of her coming; the fourth one tells how she comes in at the gate. */
  let coming = false;
  const awaited = (l: Look): boolean => {
    const open = l.s.lines ?? [], p = open.flatMap((x) => x.cues.map(partOf)).find((x) => x?.id.startsWith('CO04/'));
    return coming = p ? p.from < CAME : open.length > 0 && coming;
  };
  /** the moment of Fedor's show in the hand-over that was drawn last, ms */
  let fedor = 0;
  /** ms of his show now; null = he is the ordinary figure, -1 = he is not here yet */
  const runs = (m: Moment): number | null => {
    const x = m.going.find((q) => q.part?.id === 'CO01/0');
    if (x) return fedor = partTime(x, m.now) * 1000;
    for (const l of m.look.s.lines ?? []) for (const c of l.cues) {
      const p = partOf(c);
      // its telling is still on the way: he stays as he stood with the line before
      if (p?.id === 'CO01/0') return m.coming?.(l.play) ? p.from > 0 ? Math.min(fedor, p.from * 1000) : -1 : fedor = p.to * 1000;
    }
    return null;
  };
  return {
    draw(m): Drawn {
      let { e, t, o } = roomAsk(room, m);
      if (room === 'dawn') {                          // the last line has gone: they do not vanish from the road with it
        const told = m.going.filter((x) => x.part?.line !== undefined).at(-1)?.part ?? openDawn(m);
        if (told) last = told;
        else if (last) ({ e, t, o } = dawnAsk(last, last.to, o));
      }
      if (room === 'dawn' && slots.has('dawn.cast')) {
        const line = e.lineNo !== undefined && e.id, told = m.going.filter((x) => x.part?.line !== undefined).at(-1);
        const variant = line ? `${line}.${e.lineNo}` : 'default', age = line && told && told.part!.line === e.lineNo ? ageOf(told, m.now) * 1000 : Infinity;
        o.cast = (to: CanvasRenderingContext2D) => slots.lay(to, 'dawn.cast', { variant, age, now: m.now });
      }
      // the gate of the yard, when the line that moved it has been read away too early
      if (room === 'court') {
        (o.now as Record<string, unknown>).gate = still ? 0 : gate.least(m.now);
        if (awaited(m.look)) (o.now as Record<string, unknown>).yav = false;
      }
      const at = room === 'court' && slots.has('court.fedor') ? runs(m) : null;
      if (at !== null) {
        const who = o.who as (name: string) => boolean;
        gate.seen(paint(e, t, { ...base, ...o, who: (name: string) => name !== 'fed' && who(name) }).state?.op, m.now);
        if (at < 0 || slots.lay(g, 'court.fedor', { ...stance(at), now: m.now })) return { figures: m.look.full(m.look.ids()), things: [] };
      }
      gate.seen(paint(e, t, { ...base, ...o }).state?.op, m.now);
      if (e.id === CROW && !(o.who as (name: string) => boolean)('crow')) {
        const x = m.going.find((q) => q.part?.id === CROW), at = amid(m.look.s.stand), w = x && at && wings(partTime(x, m.now), still);
        if (w) shade(g, at!, w);
      }
      return { figures: m.look.full(m.look.ids()), things: [] };
    },
    change(was, is, now): Gesture[] {
      if (room !== 'slope') return [];
      // a step of the watch that this screen has seen from both ends; a way round a corner is not invented
      const way: Record<string, [number, number][]> = {};
      let far = 0;
      for (const who of ['p', 'd'] as const) {
        const a = post(was, who), b = post(is, who);
        if (!a || !b || a === b) continue;
        // into the ravine and to the crow the watch goes by its own path, not through the stones
        way[who] = [middle(who + a), ...(a === 'mid' && b === 'rav' ? DOWN[who] : who === 'd' && b === 'mid' ? [[689, 390] as [number, number]] : [])];
        far = Math.max(far, Math.hypot(SPOT[who + a][0] - SPOT[who + b][0], SPOT[who + a][1] - SPOT[who + b][1]));
      }
      return far ? [quietGesture('walk', now, Math.min(2.2, .8 + far * .18), { way })] : [];
    },
  };
}
