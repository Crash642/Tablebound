/** B5: which picture belongs to which signal. The table is data (`tools/scene/witches_shows.py`); a signal names a show and a
 * part of it, never a line, an answer or what comes later. */
import type { SceneAction } from '../api';
import table from './shows.json';
import { slotLength } from './slots';
import type { StoryMap } from './maps';

export type Mode = 'small' | 'board' | 'focus' | 'center' | 'story' | 'plan' | 'ending';
export interface Show {
  map: StoryMap;
  mode: Mode;
  /** length, seconds */
  d: number;
  /** who draws the picture over the board when it is not the engine of the map */
  draw?: 'damper' | 'flight' | 'roofs' | 'hill' | 'mill' | 'keys';
  /** the name of the gesture in the engine of the hill and the mill */
  act?: string;
  /** where a picture that waits for the reader stands still, seconds of the show; 0 = it does not wait, the board is back */
  hold?: number;
  holds?: number[];
  mute?: boolean;
  /** the length the gesture was drawn for, when the show takes only its beginning */
  whole?: number;
  /** what the map itself does meanwhile: a show and its part (screens without the picture see only this) */
  ground?: [string, number, number];
  /** a resource of the next delivery takes the place of this picture when there is one */
  slot?: string;
  lines?: number;
  at?: string;
  need?: string;
}
/** A large picture of a hand-over keeps its own time, and a moment more to give the board back. */
const BACK = .35;
export const SHOWS: Readonly<Record<string, Show>> = Object.fromEntries(Object.entries(table as unknown as Record<string, Show>).map(([id, s]) => {
  const d = s.draw ? slotLength(s.slot) : null;
  return [id, d === null ? s : { ...s, d: s.hold ? d : d + BACK, ...(s.hold ? { hold: d } : {}) }];
}));

/** What a signal asks for: a show, its part in seconds, and what was open when it was sent. */
export interface Part { id: string; show: Show; from: number; to: number; whole: boolean; order?: number[]; line?: number }

const ORDER: Record<string, number> = { z: 0, s: 1, d: 2, c: 3 };
/** Whose hands the keys go through is said by the line; two who serve together (`both`) hand nothing over any more. */
const keysOf = (p: Readonly<Record<string, unknown>>): string | null =>
  p.phase === 'given' ? 'keysFirst' : p.phase === 'door' ? 'keysDoor' : p.phase !== 'passed' ? null : p.via === 'pool' ? 'keysVia' : 'keysDirect';
const num = (x: unknown): number | null => (typeof x === 'number' && Number.isFinite(x) ? x : null);

export function partOf(a: Pick<SceneAction, 'fx' | 'params'>): Part | null {
  const { fx, params: p } = a;
  const id = fx === 'mill.start' ? 'wheel' : fx === 'mill.serve' ? keysOf(p) : (fx === 'sp.show' || fx === 'sp.dawn') && typeof p.show === 'string' ? p.show : null;
  const show = id !== null && Object.hasOwn(SHOWS, id) ? SHOWS[id] : null;
  if (!id || !show) return null;
  if (fx === 'sp.dawn') {
    const line = num(p.line), n = show.lines ?? 0;
    if (line === null || !Number.isInteger(line) || line < 0 || line >= n) return null;
    return { id, show, from: 0, to: show.d / n, whole: true, line };
  }
  if (show.mode === 'ending') return null;             // an ending is told only by its own lines
  const from = Math.max(0, num(p.from) ?? 0), to = Math.min(show.d, num(p.to) ?? show.d);
  if (to <= from) return null;
  const order = typeof p.order === 'string' && /^[zsdc]{1,4}$/.test(p.order) ? [...p.order].map((c) => ORDER[c]) : undefined;
  return { id, show, from, to, whole: from === 0 && to === show.d, ...(order ? { order } : {}) };
}

export const OVER = new Set<Mode>(['focus', 'center', 'story', 'plan', 'ending']);
