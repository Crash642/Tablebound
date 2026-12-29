/** B5.1: a gate stands on its hinges, nobody stands in the way of its boards, and it comes to rest as the open look says.
 * The canvas of these tests keeps the matrix and remembers where every picture was laid. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fair9 } from '../src/game/scene/witches/engine/fair';
import { settings9 } from '../src/game/scene/witches/engine/pose';
import { rooms9 } from '../src/game/scene/witches/engine/rooms';
import { Look } from '../src/game/scene/witches/look';
import { fairPainter } from '../src/game/scene/witches/paint/fair';
import { falling } from '../src/game/scene/witches/paint/painter';
import type { SceneState } from '../src/game/scene/api';

type P = [number, number];
interface Laid { name: string; at: P[]; from: number }
let laid: Laid[] = [];
class Pen {
  m = [1, 0, 0, 1, 0, 0]; old: number[][] = []; globalAlpha = 1; canvas: { side?: boolean; name?: string }; first?: string;
  constructor(c: { side?: boolean }) {
    this.canvas = c;
    return new Proxy(this, { get: (t, k: string) => (k in t ? (t as never)[k] : /^create/.test(k) ? () => ({ addColorStop() {}, setTransform() {} }) : () => undefined) });
  }
  save() { this.old.push([...this.m, this.globalAlpha]); }
  restore() { const x = this.old.pop(); if (x) { this.globalAlpha = x.pop()!; this.m = x; } }
  setTransform(...m: number[]) { this.m = m; }
  transform(a: number, b: number, c: number, d: number, e: number, f: number) { const [A, B, C, D, E, F] = this.m; this.m = [A * a + C * b, B * a + D * b, A * c + C * d, B * c + D * d, A * e + C * f + E, B * e + D * f + F]; }
  translate(x: number, y: number) { this.transform(1, 0, 0, 1, x, y); }
  rotate(a: number) { this.transform(Math.cos(a), Math.sin(a), -Math.sin(a), Math.cos(a), 0, 0); }
  scale(x: number, y: number) { this.transform(x, 0, 0, y, 0, 0); }
  getTransform() { const [a, b, c, d, e, f] = this.m; return { a, b, c, d, e, f }; }
  measureText() { return { width: 10 }; }
  getImageData() { return { data: new Uint8ClampedArray(4) }; }
  /** a picture put into another light is still that picture; its shadow (`source-in`) is not */
  set globalCompositeOperation(how: string) { if (this.canvas.side && how === 'source-atop') this.canvas.name = this.first; }
  drawImage(im: { name?: string }, ...n: number[]) {
    this.first ??= im?.name;
    if (this.canvas.side || !im?.name || !(this.globalAlpha > .01)) return;
    const [x, y, w = 640, h = 621] = n.length === 8 ? n.slice(4) : n, [a, b, c, d, e, f] = this.m;
    laid.push({ name: im.name, from: n.length === 8 ? n[0] : 0, at: ([[x, y], [x + w, y], [x + w, y + h], [x, y + h]] as P[]).map(([i, j]) => [a * i + c * j + e, b * i + d * j + f]) });
  }
}
/** `side`: a sheet the engine prepares something on, not the board */
const sheet = (side = false) => { const c = { width: 1568, height: 1120, side } as Record<string, unknown>; const p = new Pen(c); c.getContext = () => p; return c as unknown as HTMLCanvasElement; };
const bank = new Proxy({}, { get: (_, name) => ({ name: String(name), width: 640, height: 621 }), has: () => true }) as never;
beforeEach(() => { laid = []; vi.stubGlobal('document', { createElement: () => sheet(true) }); });
afterEach(() => { vi.unstubAllGlobals(); });
const near = (a: P, b: P, by = .6) => { expect(Math.hypot(a[0] - b[0], a[1] - b[1])).toBeLessThan(by); };
/** the two boards of a gate that is moving; one picture of a gate at rest is both of them */
const boards = (): Laid[] => laid.filter((x) => x.name === 'gate' || x.name === 'Lgate');

function yard(card: string, v: number, t: number, d: number, o: Record<string, unknown> = {}): { open: number; gate: Laid[] } {
  const paint = rooms9(sheet(), bank);
  laid = [];
  const { state } = paint({ card, v, d }, t, { ...settings9({ publicOnly: true, order: [], env: false, particles: false, sheet: 'ground' } as never), go: true, now: { fed: 'fed1' }, who: () => true, T: 1, ...o });
  return { open: state!.op as number, gate: boards() };
}
/** `ms` of Fedor's running in, in the time of its card, as `roomAsk` gives it */
const run = (ms: number, o = {}) => yard('CO01', 0, 4.2 * .69 * ms / 2200, 4.2, o);

describe('the gate of the yard', () => {
  it('is two boards, each on its own hinge: the hinges stay, the boards keep their height and never cross', () => {
    for (let ms = 0; ms <= 2200; ms += 20) {
      const { gate: [l, r] } = run(ms);
      near(l.at[0], [430.5, 972.5]); near(l.at[3], [430.5, 1029.5]); near(r.at[1], [579.5, 972.5]); near(r.at[2], [579.5, 1029.5]);
      for (const b of [l, r]) expect(b.at[2][1] - b.at[1][1]).toBeCloseTo(57, 3);
      expect(Math.hypot(l.at[1][0] - l.at[0][0], l.at[1][1] - l.at[0][1])).toBeCloseTo(74.5, 3);
      expect(l.at[1][0]).toBeLessThanOrEqual(r.at[0][0] + .01);
    }
  });
  it('shut at first, wide from 620 to 1480 ms, shut again before he stops', () => {
    expect(run(90).open).toBe(0);
    for (const ms of [625, 1000, 1475]) expect(run(ms).open).toBeGreaterThan(.995);
    for (const ms of [1965, 2200]) expect(run(ms).open).toBeLessThan(.005);
    const [l, r] = run(1000).gate;
    expect(r.at[0][0] - l.at[1][0]).toBeGreaterThan(100);
  });
  it('the one who carries the sabre out shuts it behind him: the last picture of it is the picture of rest', () => {
    const end = yard('CO03', 3, 5.59, 5.6), rest = yard('CO03', 3, 9, 1, { go: false });
    expect(end.open).toBeCloseTo(0, 3); expect(rest.open).toBe(0);
    end.gate.forEach((b, i) => b.at.forEach((p, j) => near(p, rest.gate[i].at[j], .3)));
    expect(Math.max(...[3, 3.6, 4.2, 4.7].map((t) => yard('CO03', 3, t, 5.6).open))).toBeGreaterThan(.99);
    // no step of it is a jump
    let was = 0;
    for (let t = 0; t <= 5.6; t += 1 / 60) { const { open } = yard('CO03', 3, t, 5.6); expect(Math.abs(open - was)).toBeLessThan(.05); was = open; }
  });
  it('read away in the middle of its swing it falls shut from there', () => {
    const f = falling(280);
    expect(f.least(1000)).toBe(0);
    f.seen(.9, 1000);
    expect(f.least(1016)).toBeCloseTo(.843, 2); expect(f.least(1300)).toBe(0);
    expect(yard('CO01', 9, 9, 1, { go: false, now: { fed: 'fed1', gate: .6 } }).open).toBe(.6);
  });
});

const hour = (id: string, t: number, d: number, o: Record<string, unknown> = {}, e = {}) => {
  const paint = fair9(sheet(), bank);
  laid = [];
  paint({ id, d, down: true, ...e }, t, { ...settings9({ publicOnly: true, order: [], env: false, particles: false } as never), T: 1, who: () => true, ...o });
};
/** the figures: a body and its two feet are laid one after the other */
const figures = (names: RegExp): { name: string; foot: P }[] => {
  const out: { name: string; all: P[] }[] = [];
  laid.forEach((x, i) => { if (!names.test(x.name)) return; if (laid[i - 1]?.name === x.name && x.at[0][1] > laid[i - 1].at[0][1] - 12) out.at(-1)!.all.push(...x.at); else out.push({ name: x.name, all: [...x.at] }); });
  return out.map(({ name, all }) => { const xs = all.map((q) => q[0]); return { name, foot: [(Math.min(...xs) + Math.max(...xs)) / 2, Math.max(...all.map((q) => q[1]))] }; });
};
const DOG = /^(ser|curled)$/;
describe('the gate of the wedding', () => {
  it('its boards turn on the outer hinges, both ways the same, and end as the picture of rest', () => {
    const a = boards().length; expect(a).toBe(0);
    hour('gate', .06, 2.55); const [shut] = boards().filter((b) => Math.max(...b.at.map((p) => p[0])) < 720);
    for (let t = .2; t < 2.18; t += .05) {
      hour('gate', t, 2.55); const [l, r] = boards();
      near(l.at[0], shut.at[0], 1); near(l.at[3], shut.at[3], 1); near(r.at[1], shut.at[1], 1); near(r.at[2], shut.at[2], 1);
    }
    hour('gate', 2.3, 2.55); const [end] = boards(); end.at.forEach((p, i) => near(p, shut.at[i]));
  });
  it('nobody stands where a board goes', () => {
    for (let t = 0; t < 2.55; t += .04) {
      hour('gate', t, 2.55, { who: (k: string) => k !== 'ser3' });               // his third place is of the evening
      for (const { name, foot: [px, py] } of figures(/^(holdDoor|guestBlue|curled|ser|LlooseFed)$/))
        for (const [hx, hy, way] of [[462, 975, 1], [698, 947, -1]]) {
        const dx = (px - hx) * way, dy = hy - py, r = Math.hypot(dx, dy), deg = Math.atan2(dy, dx) * 180 / Math.PI;
        expect(r > 118 || deg > 72 || deg < -10, `${name} ${t.toFixed(2)} ${px.toFixed()},${py.toFixed()} r${r.toFixed()} ${deg.toFixed()}°`).toBe(true);
      }
    }
  });
  it('the dog runs out from under the bench and is back where the list of the game has him', () => {
    const dog = (t: number, e = {}) => { hour('gate', t, 2.55, {}, e); return figures(DOG).map((q) => [q.name, ...q.foot.map(Math.round)]); };
    hour('day', 9, 4);
    const rest = figures(DOG).map((q) => [q.name, ...q.foot.map(Math.round)]);
    expect(dog(0)[0]).toEqual(rest[0]); expect(dog(2.5)[0]).toEqual(rest[0]); expect(dog(1.35)[0][0]).toBe('ser');
    expect(dog(2.5, { dog: true })[0][1]).toBeGreaterThan(1000);
  });
});

const npc = (id: string, x: number, y: number) => ({ id: `fair.${id}`, ref: null, x, y, alive: true });
const evening = (npcs: ReturnType<typeof npc>[], explored: string[] = []): SceneState => ({ scene: { id: 'fair', map: 'm', look: ['evening', 'down', 'gate'], ambience: [], stage: { params: {}, pieces: [] } }, explored, combat: false, heroes: [], npcs, enemies: [], objects: [], exits: [], stand: [[10, 2]] }) as never;
describe('the sunset of a hand-over', () => {
  const ask = (s: SceneState, age: number) => {
    const lay = vi.fn((_g: unknown, _id: string, _x: Record<string, unknown>) => ({})), paint = fairPainter(sheet(), { images: bank } as never, false, { has: () => true, lay } as never);
    laid = [];
    paint.draw({ look: new Look(s), now: 10000 + age, T: 1, quiet: false, still: false, going: [{ fx: 'sp.show', params: {}, play: 'p', start: 10000, d: 3.1, part: { id: 'sunset', from: 0, to: 3.1, show: { map: 'fair', mode: 'small', d: 3.1 } } }] } as never);
    return { asked: lay.mock.calls.map((c) => c[2]), dogs: figures(DOG) };
  };
  it.each([['ser2', 9, 7], ['ser1', 7, 6], ['ser3', 5, 7]] as const)('is told who is there, with %s, before the change and within it', (dog, x, y) => {
    for (const age of [0, 1240, 2600, 2700, 2825, 3050]) {
      const { asked, dogs } = ask(evening([npc('fed2', 11, 3), npc('hor', 10, 5), npc(dog, x, y)]), age);
      expect(asked).toHaveLength(1); expect(asked[0]).toMatchObject({ visibleIds: ['fed2', 'hor', dog], heroCells: [[10, 2]] });
      expect(dogs).toHaveLength(age > 2650 ? 1 : 0);
    }
  });
  it('no dog: none is named and none is drawn; who stands in the fog is not named', () => {
    expect(ask(evening([npc('hor', 10, 5)]), 2825)).toMatchObject({ asked: [{ visibleIds: ['hor'] }], dogs: [] });
    const fog = Array.from({ length: 10 }, (_, j) => Array.from({ length: 14 }, (_u, i) => (j === 7 && i === 9 ? '0' : '1')).join(''));
    expect(ask(evening([npc('hor', 10, 5), npc('ser2', 9, 7)], fog), 600).asked[0].visibleIds).toEqual(['hor']);
  });
});
