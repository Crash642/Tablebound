/**
 * B5.2: where a show is played near the upper and the lower edge of the field, so that the teller's words do not lie on it.
 * `busy.json` is measured, not written: every show that the teller speaks to was played on the table without words, and the
 * cells of the two edge rows in which something changed are kept (field of 14 × 10 for every map). A show that covers the whole
 * field is not there: no edge is better than another.
 */
import type { MapPlace } from '../boardPlace';
import type { GameView } from '../types';
import rows from './busy.json';

const BUSY = rows as Record<string, Record<string, string>>;

/** The show the teller speaks to now, by the name it is kept under. */
export const keyOf = (view: GameView): string => { const cue = view.pause?.cues?.[0]; return cue ? `${cue.fx}:${Object.values(cue.params ?? {}).join('/')}` : ''; };

export function busyOf(view: GameView, at: MapPlace): { x: number; y: number; w: number; h: number }[] {
  const had = BUSY[keyOf(view)], map = view.scene?.grid;
  if (!had || !map) return [];
  const w = (map.cols * at.cell) / 14, h = (map.rows * at.cell) / 10;
  return Object.entries(had).flatMap(([r, cells]) => [...cells].flatMap((c, i) => (c === '1' ? [{ x: at.x + i * w, y: at.y + Number(r) * h, w, h }] : [])));
}
