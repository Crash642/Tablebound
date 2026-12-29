/**
 * B4.1: a whole scene handed over by its artist (D8), made a layer of the board. The artist says what to load, how long an
 * effect lasts and how to draw one moment; the loading once for all screens of the page, the canvas, the list of what is
 * going on and its clock are here. `packs.ts` lists such layers: `pictureLayer(hill)`.
 */
import type { SceneAction, SceneFactory, SceneInit, SceneLayer, SceneState, Surface } from './api';

/** An action that is going on: `age` ms since its beginning, `k` = 0…1 of its length, `before`: the look from before its line. */
export interface Going { action: SceneAction; age: number; k: number; before: SceneState | null }
export interface Moment {
  /** ms of the page's clock: whatever turns or flows takes its phase from here, so two pictures of one `now` are alike */
  now: number;
  dt: number;
  state: SceneState;
  surface: Surface;
  /** the oldest first; empty = only the look */
  going: readonly Going[];
}
export interface Painter { draw(m: Moment): void; dispose?(): void }

export interface Picture<R> {
  /** ids of the scenes it draws */
  scenes: readonly string[];
  order?: SceneLayer['order'];
  blend?: SceneLayer['blend'];
  /** 30 when nothing is said */
  fps?: number;
  /** the size it is painted in, px, the same on every screen; none = as large as the map lies on this one */
  raster?: { w: number; h: number };
  /** its code and pictures. Called once a page: the next opening and the other screens get the same; a failure is tried anew */
  load(): Promise<R>;
  /** how long an effect lasts, ms; null = not known here */
  lasts(a: SceneAction): number | null;
  /** what the effect led to is not in the look yet: it stays in `going` with `k` = 1. The guests fly away in one line of the
   * story and leave the data two lines later, and between them the players may talk for as long as they like */
  keeps?(a: SceneAction, s: SceneState): boolean;
  /** the look moves by itself (water, fire, wind) */
  alive?(s: SceneState): boolean;
  /** what the board must not draw itself now */
  covers?(s: SceneState): SceneLayer['covers'];
  /** a painter of one screen: it draws whole moments on `c` */
  painter(r: R, c: HTMLCanvasElement, init: SceneInit): Painter;
}

export function pictureLayer<R>(p: Picture<R>): SceneFactory {
  let kept: Promise<R> | null = null;
  const load = () => kept ??= p.load().catch((e: unknown) => { kept = null; throw e; });
  return (init) => {
    if (!p.scenes.includes(init.scene)) return null;
    const c = document.createElement('canvas');
    let surface = init.surface, look: SceneState | null = null, going: { a: SceneAction; ms: number; before: SceneState | null }[] = [], painter: Painter | null = null, over = false, busy = false;
    const fit = () => {
      const { w, h } = p.raster ?? surface;
      if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
    };
    fit();
    return {
      ready: load().then((r) => { if (!over) painter = p.painter(r, c, init); }),
      order: p.order, blend: p.blend, fps: p.fps ?? 30,
      get covers() { return look ? p.covers?.(look) : undefined; },
      resize(s) { surface = s; fit(); },
      state(s) { look = s; },
      play(a, before) {
        const ms = p.lasts(a);
        if (ms === null) return false;
        going.push({ a, ms, before });
        busy = true;
        return true;
      },
      frame({ now, dt }) {
        if (!painter || !look) return null;
        const s = look;
        going = going.filter(({ a, ms }) => now - a.start < ms || p.keeps?.(a, s));
        busy = going.some(({ a, ms }) => now - a.start < ms);
        painter.draw({ now, dt, state: s, surface, going: going.map(({ a, ms, before }) => { const age = Math.max(0, now - a.start); return { action: a, age, k: Math.min(1, age / ms), before }; }) });
        return c;
      },
      moving: () => busy || !!(look && p.alive?.(look)),
      dispose() { over = true; going = []; painter?.dispose?.(); painter = null; },
    };
  };
}
