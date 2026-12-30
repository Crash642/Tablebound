/** B5: what every painter of a map has in common. A painter draws the whole map once more for every frame, out of the open
 * look, the clock and the gestures that are going on; it keeps nothing the data does not say, except what has been told
 * on this very screen and is still on its way into the data. */
import { ageOf, type Gesture } from '../gesture';
import { Look } from '../look';
import type { Spot } from '../../spots';

export const W = 1568, H = 1120;
export const canvas = (w = W, h = H): [HTMLCanvasElement, CanvasRenderingContext2D] => {
  const c = Object.assign(document.createElement('canvas'), { width: w, height: h });
  return [c, c.getContext('2d')!];
};
export interface Moment {
  look: Look;
  /** ms of the page's clock; `T` = the same in seconds for what always moves (water, fire), 0 when motion is not wanted */
  now: number;
  T: number;
  going: readonly Gesture[];
  /** a picture over the board tells the story: the map does not tell it a second time in small */
  quiet: boolean;
  /** is the telling of this line still on its way? Then the map does not run ahead of it */
  coming?: (play: string) => boolean;
  /** nothing moves by itself on this computer */
  still: boolean;
}
/** Ids the painter has drawn itself: the board does not draw them too. */
export interface Drawn { figures: string[]; things: string[]; /** those of the figures that stand beside their cell */ spots?: Spot[]; /** tokens that let through what happens behind them now */ thin?: Thin[] }
export interface Thin { x: number; y: number; a: number; /** a round place of the cell (its middle and radius, in cells) where nothing is left of the token */ see?: readonly [number, number, number] }
/** The part of a hand-over a map draws from; without one everything here says no. */
export type { Slots } from '../slots';
/** The reader may go on while a gate stands open: then it falls shut from there, it does not jump. No gesture shuts it faster
 * than this, so while one runs to its end nothing is added to it. `least(now)`: how far it still has to stand open. */
export function falling(ms = 280): { least(now: number): number; seen(open: unknown, now: number): void } {
  let open = 0, at = 0;
  return {
    least: (now) => Math.max(0, open - Math.max(0, now - at) / ms),
    seen(is, now) { open = typeof is === 'number' ? is : 0; at = now; },
  };
}

export interface Painter {
  draw(m: Moment): Drawn;
  /** gestures nobody tells about, read off two open looks that follow each other */
  change?(was: Look, is: Look, now: number): Gesture[];
  dispose?(): void;
}

export const quietGesture = (fx: string, now: number, d: number, params: Record<string, unknown> = {}): Gesture =>
  ({ fx, params, play: '', start: now, d, part: null, before: null, stays: false });
/** Where the show of a gesture stands now, seconds of the show. */
export const partTime = (g: Gesture, now: number): number => (g.part ? Math.min(g.part.to, g.part.from + ageOf(g, now)) : ageOf(g, now));
/** Was it on the screen before this telling? The data may have taken away the one the telling is about. */
export const wasThere = (g: Gesture): Look | null => (g.before ? new Look(g.before) : null);
export const enemies = (m: Moment, ref: RegExp): string[] => m.look.s.enemies.filter((e) => e.alive && ref.test(e.ref)).map((e) => e.id);
