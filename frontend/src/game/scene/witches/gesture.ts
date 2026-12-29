/** B5: what is going on on the map. A gesture has begun at a moment of the page's clock and is over after `d` seconds; its
 * picture is a function of its age, so a slow screen skips frames and never falls behind. */
import type { SceneAction, SceneState } from '../api';
import type { Part } from './shows';

export interface Gesture {
  fx: string;
  params: Readonly<Record<string, unknown>>;
  play: string;
  /** ms of the page's clock */
  start: number;
  /** seconds */
  d: number;
  part: Part | null;
  before: SceneState | null;
  /** its last frame waits until its line has gone */
  stays: boolean;
}
export const ageOf = (g: Gesture, now: number): number => Math.max(0, (now - g.start) / 1000);
export const isOver = (g: Gesture, now: number): boolean => !g.stays && ageOf(g, now) >= g.d;

/** Seconds of the gestures D4 gave names to (measured in the accepted pictures). */
export const D4: Readonly<Record<string, number>> = {
  'hill.call': 2.4, 'hill.strike': 1.31, 'hill.thread': 3.66, 'hill.wash': 3.23, 'hill.jerk': 2.9, 'hill.knock': 4.7, 'hill.fall': .66, 'hill.leave': 2.1, 'hill.look': 3.2,
  'mill.water': 2.52, 'mill.trunk': 2.75, 'mill.start': 4.75, 'mill.jam': 2.9, 'mill.loop': 3.65, 'mill.clear': 1.2, 'mill.wolfdown': .75, 'mill.lid': 1.609, 'mill.ease': 1.2,
  'mill.undone': 3.15, 'mill.gone': .96, 'mill.serve': 2.7, 'mill.test': 4.2, 'enemy.bear': 2.3, 'enemy.gone': .32, 'enemy.wolf': 2.1,
};

export function gestureOf(a: SceneAction, part: Part | null, before: SceneState | null, over: boolean): Gesture {
  const g = part?.show.ground, d = a.fx in D4 ? D4[a.fx] : g ? g[2] - g[1] : part ? part.to - part.from : 0;
  return { fx: a.fx, params: a.params, play: a.play, start: a.start, d, part, before, stays: !!part && (part.show.mode === 'ending' || !over && part.show.mode === 'story') };
}
