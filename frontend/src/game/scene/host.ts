/**
 * B4: the holder of the moving pictures of ONE screen. It opens the layers when a map opens, tells them the look and every
 * new action once, asks for their frames on the one clock of the page and lays them where the board says. The server never
 * hears of it: nothing here decides, waits for or ends anything of the game.
 *
 * - One loop (`pageLoop`) for all screens of the page; it runs only while something moves or has changed.
 * - An action begins when every layer has loaded what it needs and has drawn its first frame, and its delays are counted
 *   from there: a slow computer sees the whole of it. A telling that has left the screen by then is over, not late.
 * - The look a telling brought waits for the first of its actions: while the layers load, the dice fly or a delay runs, the
 *   picture stays as it was, so the seventh cut is never seen before the seventh blow. The players' data wait for nothing.
 * - Another map, another game or a loaded save (a new entry onto the map, or the log that went back: `epoch`) closes the
 *   pictures with everything that was going on or still to come.
 * - A layer that throws is taken away alone until the next map; the board without layers is the ordinary board.
 * - A lost graphics context: the layer is made anew with the present look, and what has been told is not told again.
 * - `freeze` (B5.4): the clock of the layers stands while the menu of the session is open, and goes on from the same moment.
 * - `listen` (B5.4): the sound of the page hears when an action begins and when a frame of it is laid.
 * - `story` (B5, only on the maps it names): the layers also hear which lines are open, a line that leaves takes its picture and all that was still to
 *   come of it along at once, and a layer may lie over the whole board. The windows of one computer begin a telling together
 *   (`peers`).
 */
import type { GameView } from '../types';
import type { SceneAction, SceneFactory, SceneInit, SceneLayer, SceneState, Surface } from './api';
import { Heard, openPlays, sceneState, type Audience, type Fresh } from './cues';
import type { Peers } from './peers';
import type { Spot } from './spots';

interface Clock { raf: (fn: (now: number) => void) => number; caf: (id: number) => void; now: () => number; later: (fn: () => void, ms: number) => number; never: (id: number) => void }
const BROWSER: Clock = {
  raf: (fn) => requestAnimationFrame(fn), caf: (id) => cancelAnimationFrame(id), now: () => performance.now(),
  later: (fn, ms) => window.setTimeout(fn, ms), never: (id) => window.clearTimeout(id),
};
/** A frame may come this much early and still count as the layer's next one (the screen does not beat evenly). */
const SLACK_MS = 4;
const NEAR_MS = 40;
/** B5.4: so long before a blow no frame is begun, ms, on a card that keeps up; on a weak one it is a whole frame of its pace. */
const CLEAR_MS = 15;
const KEEP = 60;
/** How long a new action waits for a layer that is still loading, and for one whose graphics context is away. */
const READY_MS = 15000, LOST_MS = 3000;
/** B5: how long the board keeps still for the pictures of a map; then it is the ordinary board until they come. */
const WAIT_MS = 8000;
/** B5: a window this much behind another one of the same computer joins it; a later one tells the story from its beginning. */
const JOIN_MS = 250;
/** B5.3: the part of the way between two frames of the leading window in which the other one lays its own, and how long a word of it holds. */
const ASIDE = [.3, .7], BEAT_MS = 150;

export class FrameLoop {
  private id = 0;
  private readonly clients = new Set<(now: number) => boolean>();
  readonly clock: Clock;
  constructor(clock: Clock = BROWSER) { this.clock = clock; }
  /** `tick` draws what is due and says whether it wants the next frame too. Returns the remover. */
  add(tick: (now: number) => boolean): () => void {
    this.clients.add(tick);
    return () => {
      this.clients.delete(tick);
      if (!this.clients.size && this.id) { this.clock.caf(this.id); this.id = 0; }
    };
  }
  kick(): void {
    if (!this.id && this.clients.size) this.id = this.clock.raf(this.tick);
  }
  private readonly tick = (now: number) => {
    this.id = 0;
    let more = false;
    for (const t of [...this.clients]) more = t(now) || more;
    if (more) this.kick();
  };
}
export const pageLoop = new FrameLoop();

type Picture = HTMLCanvasElement | OffscreenCanvas;
interface Slot { n: number; make: SceneFactory; layer: SceneLayer; dirty: boolean; last: number; /** the turn of its last frame: one is enough */ asked: number; canvas: Picture | null; seen: Picture | null; gl: boolean; copy: HTMLCanvasElement | null; lost: boolean;
  /** loaded; has drawn its first frame; nothing waits for it after `until` */
  ready: boolean; drawn: boolean; until: number; off: () => void }
export interface Rect { x: number; y: number; w: number; h: number }
/** `wait` (B5): this map has pictures of its own and they are on their way: the board keeps still instead of showing another look first */
export interface Covers { map: boolean; figures: readonly string[]; things?: readonly string[]; spots?: readonly Spot[]; wait?: boolean }
export interface SceneReport {
  audience: Audience; scene: string | null; layers: number; opened: number; paints: number; surface: Surface | null;
  /** every action that has begun, how many times (more than one would be a mistake) and when by the clock on the wall */
  fired: { play: string; channel: string; id: string; fx: string; params: Readonly<Record<string, unknown>>; n: number; at: number }[];
  unknown: string[]; broken: string[]; lost: number;
  /** layers still loading, and the actions whose telling was over before the layers came */
  loading: number; missed: string[];
  /** the last intervals between the paints, ms */
  gaps: number[];
  /** what the layers say of themselves */
  about: Readonly<Record<string, unknown>>[];
}

/** B5.4: what the sound of the page hears of the pictures. `start`, `now`: ms of the page's clock. */
export interface SceneEars { begin?(a: { play: string; id: string; fx: string }, start: number): void; paint?(now: number): void }

const NOTHING: Covers = { map: false, figures: [] };
/** `before`: what the layers were showing when the telling came (nothing of it is newer than that screen) */
type Held = Fresh & { before: SceneState | null };
/** `set`: when the telling was set going, `turn`: the last frame of this page before that */
interface Coming { a: SceneAction; before: SceneState | null; set: number; turn: number }
const why = (e: unknown) => (e instanceof Error ? e.message : String(e)).slice(0, 160);

export class SceneHost {
  private readonly o: { audience: Audience; loop: FrameLoop; still: boolean; story: (map: string) => boolean; peers?: Peers | null; lead?: boolean; canvas?: () => HTMLCanvasElement };
  private readonly heard = new Heard();
  /** null until the layers have come: a map opens with them, and what happens before that waits for them */
  private factories: SceneFactory[] | null = null;
  private slots: Slot[] = [];
  private key = '';
  private game = '';
  /** the newest look, and the one the layers have been told */
  private state: SceneState | null = null;
  private look: SceneState | null = null;
  private told = '';
  /** tellings none of whose actions has begun: the look waits for them */
  private readonly quiet = new Set<string>();
  private place: { scene: string; s: Surface } | null = null;
  private open = false;
  /** not begun: the dice are in the air, or a layer is not ready */
  private held: Held[] = [];
  private hold = false;
  private waiting: Coming[] = [];
  /** when other windows began, by the clock of this page */
  private readonly begun = new Map<string, number>();
  private turn = 0;
  private timer = 0;
  private wait = { until: 0, timer: 0 };
  private dirty = false;
  private paint: (() => void) | null = null;
  private now = 0;
  private cover: Covers = NOTHING;
  private readonly listeners = new Set<() => void>();
  private readonly off: () => void;
  private lastPaint = 0;
  /** how far the clock of the layers is behind the page's, and where it stands while it is held */
  private lag = 0;
  private frozen: number | null = null;
  private readonly ears = new Set<SceneEars>();
  private readonly started = new Map<string, number>();
  /** the last frame of the leading window and the time between its frames, by the clock of this page */
  private beat = { at: -Infinity, step: 0 };
  private readonly r = { opened: 0, paints: 0, lost: 0, fired: [] as SceneReport['fired'], unknown: [] as string[], broken: [] as string[], missed: [] as string[], gaps: [] as number[] };

  constructor(o: { audience: Audience; loop?: FrameLoop; still?: boolean; story?: (map: string) => boolean; peers?: Peers | null; /** the table: the other windows of this computer lay their frames between its own */ lead?: boolean; canvas?: () => HTMLCanvasElement }) {
    this.o = { ...o, loop: o.loop ?? pageLoop, still: !!o.still, story: o.story ?? (() => false) };
    this.off = this.o.loop.add((now) => this.tick(now));
    this.o.peers?.hear((name, wall) => {
      const at = wall - this.lag;
      this.begun.set(name, at);
      if (this.begun.size > KEEP) this.begun.delete(this.begun.keys().next().value!);
      for (const c of this.waiting) if (this.nameOf(c.a.play) === name) this.join(c, at);
    });
    if (!this.o.lead) this.o.peers?.beats((wall) => { const at = wall - this.lag; this.beat = { at, step: at - this.beat.at }; });
  }

  // ------------------------------------------------------------------ B5.4: the pause of the session, and the sound
  private time(): number { return this.frozen ?? this.o.loop.clock.now() - this.lag; }
  freeze(on: boolean): void {
    if (on === (this.frozen !== null)) return;
    if (on) { this.frozen = this.time(); return; }
    this.lag = this.o.loop.clock.now() - this.frozen!;
    this.frozen = null;
    this.lastPaint = 0;
    this.redraw();
    this.wake(this.time());
  }
  /** The pictures stand (reduced motion): a sound of theirs keeps to the line instead. */
  get still(): boolean { return this.o.still; }
  listen(e: SceneEars): () => void { this.ears.add(e); return () => { this.ears.delete(e); }; }
  /** When this action of a telling began on this screen, ms of the page's clock; none: it has not. */
  startOf(play: string, id: string): number | undefined { const t = this.started.get(`${play}/${id}`); return t === undefined ? undefined : t + this.lag; }

  /** Another window has begun this telling a moment ago: this one enters it where that one is. */
  private join(c: Coming, at: number): void {
    const late = c.set - at;
    if (late <= 0 || late > JOIN_MS) return;
    c.a = { ...c.a, start: c.a.start - late };
    c.set = at;
  }
  /** The telling as every window of this game calls it. */
  private nameOf(play: string): string { return `${this.game}/${play}`; }

  // ------------------------------------------------------------------ what the page tells
  /** Who draws the scenes (code of the client, never a name out of the campaign's data). */
  use(factories: SceneFactory[]): void {
    if (this.open) this.close();
    this.factories = factories;
    if (!this.look) this.tell();
    this.enter();
  }

  /** The board's word: how large the map is on this screen. */
  surface(scene: string, s: Surface): void {
    const old = this.place;
    this.place = { scene, s };
    if (this.open && old?.scene === scene && !same(old.s, s)) {
      for (const x of this.slots) this.guard(x, 'resize', () => { x.layer.resize(s); x.dirty = true; });
      this.recount();
      this.redraw();
    } else this.enter();
  }

  /** `hold`: the dice of the table are still in the air, what they led to comes after them. */
  update(view: GameView, o: { heroes: boolean; hold?: boolean; epoch?: number }): void {
    const story = !!view.scene && this.o.story(view.scene.map);
    const fresh = this.heard.take(view, this.o.audience, o.epoch, story), gone = this.heard.gone.splice(0);
    if (gone.length) this.r.missed = [...this.r.missed, ...gone].slice(-KEEP);
    const state = sceneState(view, o.heroes, story ? this.o.audience : undefined), key = state ? JSON.stringify([view.id, state.scene.id, state.scene.map, view.table?.entry, o.epoch ?? 0]) : '';
    if (key !== this.key) {
      this.expect(!!key && story);
      this.close();
      this.key = key;
    }
    this.state = state;
    this.game = view.id;
    if (!state) return;
    if (this.o.still) {
      this.tell();
      this.enter();
      return;
    }
    const now = this.time();
    if (story) this.leave(openPlays(view));
    // the dice keep what they led to; a slow layer does not: the look already shows what came of a telling that is over
    if (this.held.length && !this.hold && !this.settled(now)) {
      const on = [view.pause?.play, view.world?.dialogue?.play], gone = this.held.filter((a) => !on.includes(a.play));
      if (gone.length) {
        this.held = this.held.filter((a) => on.includes(a.play));
        this.r.missed = [...this.r.missed, ...gone.map((a) => a.fx)].slice(-KEEP);
        for (const a of gone) this.quiet.delete(a.play);
      }
    }
    const before = this.look;
    for (const a of fresh) this.quiet.add(a.play);
    this.held.push(...fresh.map((a) => ({ ...a, before })));
    this.hold = !!o.hold;
    this.release(now);
    // what begins with the very next frame is shown by that frame: its look may come now
    if (!this.o.peers?.near) for (const { a } of this.waiting) if (a.start <= now) this.quiet.delete(a.play);
    if (!this.look || !this.quiet.size) this.tell();
    this.enter();
    this.wake(now);
  }

  /** B5: a map with pictures of its own opens: nothing else is shown in their place. */
  private expect(on: boolean): void {
    const { clock } = this.o.loop;
    if (this.wait.timer) clock.never(this.wait.timer);
    this.wait = { until: on ? this.time() + WAIT_MS : 0, timer: on ? clock.later(() => { this.wait = { until: 0, timer: 0 }; this.recount(); this.redraw(); }, WAIT_MS) : 0 };
  }

  /** B5: a line that has left the screen begins nothing any more, and its picture is gone with the next frame. */
  private leave(open: string[]): void {
    const gone = (a: { play: string }) => !open.includes(a.play);
    const lost = [...this.held.filter(gone).map((a) => a.fx), ...this.waiting.filter(({ a }) => gone(a)).map(({ a }) => a.fx)];
    if (lost.length) this.r.missed = [...this.r.missed, ...lost].slice(-KEEP);
    this.held = this.held.filter((a) => !gone(a));
    this.waiting = this.waiting.filter(({ a }) => !gone(a));
    for (const play of [...this.quiet]) if (gone({ play })) this.quiet.delete(play);
    for (const x of [...this.slots]) if (x.layer.stop) this.guard(x, 'stop', () => { x.layer.stop!(open); x.dirty = true; });
    this.recount();
    this.redraw();
  }

  /** The layers hear the newest look. */
  private tell(): void {
    const s = this.state, told = JSON.stringify(s);
    if (!s || told === this.told) return;
    this.look = s;
    this.told = told;
    if (!this.open) return;
    for (const x of this.slots) this.guard(x, 'state', () => { x.layer.state(s); x.dirty = true; });
    this.recount();
    this.redraw();
  }

  // ------------------------------------------------------------------ what the board asks
  /** `paint` lays the whole board once (it calls `lay`); it is called on the page's clock when something has changed. */
  mount(paint: () => void): () => void {
    this.paint = paint;
    this.redraw();
    return () => { if (this.paint === paint) this.paint = null; };
  }

  /** Something of the board or of a layer has changed: one more frame. */
  redraw(): void {
    this.dirty = true;
    this.o.loop.kick();
  }

  /** The last frame of a large picture covers all of the map. */
  full(): boolean {
    return this.slots.some((x) => x.ready && !x.lost && x.layer.order === 'over' && !!x.canvas && !!x.layer.full);
  }

  /** `seen` = false: the layer lives on, its picture is not laid (something covers it whole). */
  lay(order: 'ground' | 'air' | 'over', g: CanvasRenderingContext2D, at: Rect, seen = true): void {
    for (const x of [...this.slots]) {
      if ((x.layer.order ?? 'air') !== order || x.lost) continue;
      if (this.due(x)) this.guard(x, 'frame', () => this.ask(x));
      const picture = x.copy ?? x.canvas;
      if (!this.slots.includes(x) || !picture || !seen) continue;
      g.save();
      const near = order === 'over' ? x.layer.near : null;
      if (near && near.k > 1) {
        // what is on the board already, from closer: the picture above it grows by the same measure
        const w = at.w / near.k, h = at.h / near.k, sx = at.x + near.x * (at.w - w), sy = at.y + near.y * (at.h - h), c = g.canvas;
        const l = Math.max(0, sx), t = Math.max(0, sy), r = Math.min(c.width, sx + w), b = Math.min(c.height, sy + h);
        if (r > l && b > t) g.drawImage(c, l, t, r - l, b - t, at.x + (l - sx) * near.k, at.y + (t - sy) * near.k, (r - l) * near.k, (b - t) * near.k);
      }
      g.globalCompositeOperation = x.layer.blend ?? 'source-over';
      g.drawImage(picture, at.x, at.y, at.w, at.h);
      g.restore();
    }
  }

  covers = (): Covers => this.cover;
  /** What is left of the board's tokens under a large picture: 1 = all of it. The tokens are laid before that picture, so it
   *  is asked for its frame here: a line read away early closes the field at once, and nobody stands in it for one frame more. */
  bare(): number {
    for (const x of [...this.slots]) if (x.layer.order === 'over' && !x.lost && this.due(x)) this.guard(x, 'frame', () => this.ask(x));
    return 1 - Math.max(0, ...this.slots.map((x) => ((x.ready || this.now < x.until) && !x.lost && x.layer.hush) || 0));
  }
  /** Cells whose tokens stand in front of something that is happening now. */
  thin(): readonly { x: number; y: number; a: number; see?: readonly [number, number, number] }[] {
    return this.slots.flatMap((x) => (x.ready && !x.lost && x.layer.thin) || []);
  }
  subscribe = (fn: () => void): (() => void) => {
    this.listeners.add(fn);
    return () => { this.listeners.delete(fn); };
  };

  report(): SceneReport {
    return { audience: this.o.audience, scene: this.state?.scene.id ?? null, layers: this.slots.length, loading: this.slots.filter((x) => !x.ready).length, surface: this.place?.s ?? null, about: this.slots.flatMap((x) => (x.layer.about ? [structuredClone(x.layer.about())] : [])), ...structuredClone(this.r) };
  }

  dispose(): void {
    this.expect(false);
    this.close();
    this.off();
    this.o.peers?.close();
    this.paint = null;
    this.listeners.clear();
  }

  // ------------------------------------------------------------------ frames
  private due(x: Slot): boolean {
    if (!x.ready || x.asked === this.turn) return false;
    if (x.dirty) return true;
    if (this.o.still || !this.guard(x, 'moving', () => x.layer.moving())) return false;
    return this.at || !x.layer.fps || this.now - x.last >= 1000 / x.layer.fps - SLACK_MS;
  }

  private ask(x: Slot): void {
    const c = x.layer.frame({ now: this.now, dt: x.last ? Math.min(100, this.now - x.last) : 0 });
    x.last = this.now;
    x.asked = this.turn;
    x.dirty = false;
    x.drawn = true;
    x.canvas = c;
    if (c && c !== x.seen) this.meet(x, c);
    // a WebGL canvas keeps its picture only within this frame: one that will be laid again without a new frame is copied
    if (c && x.gl && (x.layer.fps || !x.layer.moving())) {
      x.copy ??= this.o.canvas?.() ?? document.createElement('canvas');
      if (x.copy.width !== c.width || x.copy.height !== c.height) { x.copy.width = c.width; x.copy.height = c.height; }
      const g = x.copy.getContext('2d');
      g?.clearRect(0, 0, c.width, c.height);
      g?.drawImage(c, 0, 0);
    } else x.copy = null;
  }

  private meet(x: Slot, c: Picture): void {
    x.off();
    x.seen = c;
    x.gl = !!glOf(c);
    const lost = (e: Event) => {
      e.preventDefault();                      // lets the browser give the context back
      x.lost = true;
      x.until = this.time() + LOST_MS;
      this.r.lost++;
      this.recount();
      this.redraw();
    };
    const back = () => this.renew(x);
    c.addEventListener('webglcontextlost', lost);
    c.addEventListener('webglcontextrestored', back);
    x.off = () => {
      c.removeEventListener('webglcontextlost', lost);
      c.removeEventListener('webglcontextrestored', back);
    };
  }

  private renew(x: Slot): void {
    if (!this.slots.includes(x)) return;
    this.drop(x);
    const again = this.make(x.n, x.make);
    this.slots = this.slots.flatMap((y) => (y === x ? (again ? [again] : []) : [y]));
    this.recount();
    this.redraw();
  }

  /** Every layer can show an action from its beginning (or is waited for no more). */
  private settled(now: number): boolean {
    return this.open && this.slots.every((x) => (x.ready && x.drawn && !x.lost) || now >= x.until);
  }

  /** The clock of the held actions starts. */
  private release(now: number, ticks = false): void {
    if (this.hold || !this.held.length || !this.settled(now)) return;
    const mine = new Set<string>();
    for (const { delay, before, ...x } of this.held.splice(0)) {
      const c: Coming = { a: { ...x, start: now + delay }, before, set: now, turn: this.turn - (ticks ? 1 : 0) }, name = this.nameOf(x.play), at = this.begun.get(name);
      if (at !== undefined) this.join(c, at);
      else mine.add(name);
      this.waiting.push(c);
    }
    for (const name of mine) this.o.peers?.tell(name, now + this.lag);
  }

  /**
   * B5.3: the game and the table of one computer are drawn by one graphics card. An answer reaches both in the same moment, and
   * from there their frames met in its queue every time: each waited for the other. On a weak card the game lays its board in the
   * middle between two frames of the table: as often as before, only not at once with it.
   */
  private meets(now: number, least: number): boolean {
    const { at, step } = this.beat;
    if (this.o.lead || now - at > BEAT_MS || now - this.lastPaint >= 2 * least) return false;
    const part = ((now - at) / (Math.abs(step - least) < least / 3 ? step : least)) % 1, on = part < 0 ? part + 1 : part;
    return on < ASIDE[0] || on > ASIDE[1];
  }

  /** B5.4: `soon` = a blow is so near that the frame of it comes next, `now` = this frame is the first that can show it, or the
   *  last one before the rest: then the rest is no longer than it has to be. */
  private blow(now: number, least: number): 'soon' | 'now' | null {
    const clear = least || CLEAR_MS, step = Math.min(34, now - this.ticked);
    let is: 'soon' | 'now' | null = null;
    for (const x of this.slots) for (const at of (x.ready && !x.lost && x.layer.beats) || []) {
      if (at > now && at - now < clear && this.lastPaint) is ??= 'soon';
      else if (at <= now ? this.lastPaint < at : least > 0 && at - now < clear + step && now - this.lastPaint > least / 2) is = 'now';
    }
    return is;
  }
  /** Is a frame aimed at this moment of the page's clock? */
  aims(at: number): boolean {
    return this.slots.some((x) => x.ready && !x.lost && !!x.layer.beats?.some((t) => Math.abs(t + this.lag - at) < 2));
  }

  private ticked = 0;
  /** this frame is the one of a blow, or the last before it: every layer draws */
  private at = false;

  private tick(wall: number): boolean {
    if (this.frozen !== null) return false;
    const now = wall - this.lag;
    this.now = now;
    this.turn++;
    this.release(now, true);
    // a frame carries the time of its beginning: news that came within it are a little «later» and still belong to it
    const till = Math.max(now, this.time()), due = ({ a, turn }: Coming) => a.start <= till && !(this.o.peers?.near && this.turn - turn < 2);
    // with another window near, one frame passes first: its word about the beginning may be on the way
    const ready = this.open ? this.waiting.filter(due) : [];
    if (ready.length) {
      this.waiting = this.waiting.filter((c) => !due(c));
      for (const { a } of ready) this.quiet.delete(a.play);
      if (!this.quiet.size) this.tell();
      for (const c of ready.sort((p, q) => p.a.start - q.a.start)) this.begin(c);
    }
    // B5.3: an answer brings the look, the figures, the marks and the words within a few refreshes of a fast screen. Laid each by
    // itself they were a debt of five whole boards, and a weak card stood still for a tenth of a second to pay it
    const least = Math.max(0, ...this.slots.map((x) => (x.ready && !x.lost && x.layer.least) || 0));
    const blow = this.blow(now, least);
    this.ticked = now;
    this.at = blow === 'now';
    const early = blow !== 'now' && (blow === 'soon' || !!this.lastPaint && least > 0 && (now - this.lastPaint < least - SLACK_MS || this.meets(now, least)));
    if (!early && (this.dirty || this.slots.some((x) => !x.lost && this.due(x)))) {
      this.dirty = false;
      if (this.paint) {
        if (least && this.o.lead) this.o.peers?.beat(wall);
        this.paint();
        for (const x of this.ears) x.paint?.(wall);
        this.r.paints++;
        if (this.lastPaint && this.r.gaps.push(Math.round((now - this.lastPaint) * 10) / 10) > 1500) this.r.gaps.shift();
        this.lastPaint = now;
      }
    }
    const more = !!this.paint && !this.o.still && this.slots.some((x) => x.ready && !x.lost && this.guard(x, 'moving', () => x.layer.moving()));
    if (!more) this.lastPaint = 0;             // a rest is no slow frame
    return this.wake(now) || more || this.dirty;
  }

  /** Sleeps until the next action, or until a layer is waited for no more; true when that is so near that the loop had better go on. */
  private wake(now: number): boolean {
    const { clock } = this.o.loop;
    if (this.timer) clock.never(this.timer);
    this.timer = 0;
    if (!this.open) return false;
    const at = this.waiting.map(({ a }) => a.start);
    if (this.held.length && !this.hold) at.push(this.settled(now) ? now : Math.min(...this.slots.map((x) => x.until).filter((t) => t > now)));
    if (!at.length) return false;
    const left = Math.min(...at) - now;
    if (left > NEAR_MS) this.timer = clock.later(() => { this.timer = 0; this.o.loop.kick(); }, left);
    else this.o.loop.kick();
    return left <= NEAR_MS;
  }

  private begin({ a, before }: Coming): void {
    let known = false;
    for (const x of [...this.slots]) {
      if (!x.ready || x.lost || !this.guard(x, 'play', () => x.layer.play(a, before))) continue;
      known = true;
      x.dirty = true;
    }
    if (!known) this.r.unknown = [...this.r.unknown, a.fx].slice(-KEEP);
    const had = this.r.fired.find((f) => f.play === a.play && f.id === a.id);
    if (had) had.n++;
    else this.r.fired = [...this.r.fired, { play: a.play, channel: a.channel, id: a.id, fx: a.fx, params: a.params, n: 1, at: Math.round(Date.now() - Math.max(0, this.time() - a.start)) }].slice(-KEEP);
    if (!had) {
      this.started.set(`${a.play}/${a.id}`, a.start);
      if (this.started.size > KEEP) this.started.delete(this.started.keys().next().value!);
      for (const x of this.ears) x.begin?.({ play: a.play, id: a.id, fx: a.fx }, a.start + this.lag);
    }
  }

  // ------------------------------------------------------------------ opening and closing
  private enter(): void {
    if (this.open || !this.factories || !this.look || this.place?.scene !== this.look.scene.id) return;
    this.open = true;
    this.r.opened++;
    this.slots = this.factories.flatMap((make, n) => this.make(n, make) ?? []);
    this.recount();
    this.redraw();
  }

  private make(n: number, make: SceneFactory): Slot | null {
    const state = this.look!, { scene } = state;
    let slot: Slot | null = null;
    const init: SceneInit = { scene: scene.id, map: scene.map, surface: this.place!.s, audience: this.o.audience, still: this.o.still,
      coming: (play) => this.held.some((a) => a.play === play) || this.waiting.some(({ a }) => a.play === play),
      redraw: () => { if (slot && this.slots.includes(slot)) { slot.dirty = true; this.recount(); this.redraw(); } }, renew: () => { if (slot) this.renew(slot); } };
    let layer: SceneLayer | null = null;
    try {
      layer = make(init);
      if (!layer) return null;
      layer.state(state);
    } catch (e) {
      this.note(n, layer ? 'state' : 'open', e);
      try { layer?.dispose(); } catch { /* it is broken anyway */ }
      return null;
    }
    const made: Slot = { n, make, layer, dirty: true, last: 0, asked: -1, canvas: null, seen: null, gl: false, copy: null, lost: false,
      ready: !layer.ready, drawn: false, until: this.time() + READY_MS, off: () => undefined };
    layer.ready?.then(() => {
      if (!this.slots.includes(made)) return;
      made.ready = true;
      this.recount();
      this.redraw();
    }, (e) => { if (this.slots.includes(made)) this.guard(made, 'ready', () => { throw e; }); });
    return slot = made;
  }

  private close(): void {
    for (const x of this.slots) this.drop(x);
    this.slots = [];
    this.open = false;
    this.held = [];
    this.waiting = [];
    this.quiet.clear();
    this.look = null;
    this.told = '';
    if (this.timer) this.o.loop.clock.never(this.timer);
    this.timer = 0;
    this.recount();
  }

  private drop(x: Slot, quiet = false): void {
    x.off();
    try { x.layer.dispose(); } catch (e) { if (!quiet) this.note(x.n, 'dispose', e); }
    // the browser keeps only a few contexts at once: this one is not needed any more
    if (x.seen) glOf(x.seen)?.getExtension('WEBGL_lose_context')?.loseContext();
    x.canvas = x.seen = x.copy = null;
  }

  private guard<T>(x: Slot, what: string, fn: () => T): T | undefined {
    try {
      return fn();
    } catch (e) {
      this.note(x.n, what, e);
      this.slots = this.slots.filter((y) => y !== x);
      this.drop(x, true);
      this.recount();
      this.redraw();
      return undefined;
    }
  }

  private note(n: number, what: string, e: unknown): void {
    this.r.broken = [...this.r.broken, `${n}:${what}: ${why(e)}`].slice(-KEEP);
    console.warn('scene layer', n, what, e);
  }

  private recount(): void {
    const all = this.slots.filter((x) => x.ready && !x.lost).map((x) => x.layer.covers), things = all.flatMap((c) => c?.things ?? []), spots = all.flatMap((c) => c?.spots ?? []);
    const wait = this.wait.until > 0 && (!this.open || this.slots.some((x) => x.layer.order === 'ground' && !x.ready));
    const next: Covers = { map: all.some((c) => c?.map), figures: all.flatMap((c) => c?.figures ?? []), ...(things.length ? { things } : {}), ...(spots.length ? { spots } : {}), ...(wait ? { wait } : {}) };
    if (next.map === this.cover.map && !next.wait === !this.cover.wait && next.figures.join() === this.cover.figures.join() && (next.things ?? []).join() === (this.cover.things ?? []).join() && JSON.stringify(next.spots) === JSON.stringify(this.cover.spots)) return;
    this.cover = next;
    for (const fn of this.listeners) fn();
  }
}

function same(a: Surface, b: Surface): boolean {
  return a.w === b.w && a.h === b.h && a.px === b.px && a.cols === b.cols && a.rows === b.rows;
}
function glOf(c: Picture): WebGL2RenderingContext | WebGLRenderingContext | null {
  return (c.getContext('webgl2') ?? c.getContext('webgl')) as WebGL2RenderingContext | null;
}
