/**
 * B5.1: the sheets of the three sets. A screen that shows open rolls holds the packed files of the chosen set (two to three
 * megabytes) from the moment it opens; the cells of a pair are unpacked for the roll that needs them and let go with its card.
 */
import { CELL, LAST, type DiceLook } from './cast';

const FILES = import.meta.glob('./art/*.webp', { query: '?url', import: 'default', eager: true }) as Record<string, string>;
export const sheetUrl = (look: DiceLook, moment: number): string | undefined => FILES[`./art/${look}${String(moment).padStart(2, '0')}.webp`];

interface Held { files: Blob[] | null; asked: Promise<void> }
const sets = new Map<DiceLook, Held>();
/** Sets a file of which came broken: the copy the browser keeps of it is not to be trusted either. */
const spoilt = new Set<DiceLook>();

/** Asks for a set; a set that did not come is asked for again by the next roll. */
export function prepare(look: DiceLook): Promise<void> {
  const had = sets.get(look);
  if (had) return had.asked;
  const mine: Held = { files: null, asked: Promise.resolve() }, how: RequestInit | undefined = spoilt.has(look) ? { cache: 'reload' } : undefined;
  mine.asked = Promise.all(Array.from({ length: LAST + 1 }, async (_, i) => {
    const url = sheetUrl(look, i), r = url ? await fetch(url, how) : null;
    if (!r?.ok) throw new Error(`dice ${look} ${i}: ${r ? r.status : 'no file'}`);
    return r.blob();
  })).then((files) => { mine.files = files; spoilt.delete(look); }, () => { if (sets.get(look) === mine) sets.delete(look); });
  sets.set(look, mine);
  return mine.asked;
}

/** A file of this very set cannot be read: the set is let go and asked for once more, so that the next roll has it whole. A set
 * that has come in its place meanwhile stays; what comes broken again waits for the roll that finds it so. */
function spoil(look: DiceLook, held: Held): void {
  if (sets.get(look) !== held) return;
  sets.delete(look);
  spoilt.add(look);
  void prepare(look);
}

/** The set is here: a roll that begins now can be thrown with it. */
export const isReady = (look: DiceLook): boolean => !!sets.get(look)?.files;

export type Cells = [ImageBitmap, ImageBitmap];
export interface Pair { cells: (Cells | undefined)[]; failed: boolean; close(): void }

/** The cells of one pair, the last moment first and then in order; `came` after every one of them and when one is broken. Without
 * the last moment there is no pair; without one on the way the dice fly on over it. */
export function unpack(look: DiceLook, faces: readonly number[], still: boolean, came: () => void): Pair {
  const held = sets.get(look), files = held?.files, todo = still ? [LAST] : [LAST, ...Array.from({ length: LAST }, (_, i) => i)];
  let closed = false;
  const pair: Pair = { cells: [], failed: !files, close() {
    closed = true;
    for (const c of pair.cells) c?.forEach((b) => b.close());
    pair.cells = [];
  } };
  const next = async (): Promise<void> => {
    const i = todo.shift();
    if (i === undefined || closed || pair.failed || !held || !files) return;
    try {
      const all = await createImageBitmap(files[i]);
      const two = await Promise.all(faces.map((f, side) => createImageBitmap(all, (f - 1) * CELL, side * CELL, CELL, CELL))) as Cells;
      all.close();
      if (closed) { two.forEach((b) => b.close()); return; }
      pair.cells[i] = two;
    } catch {
      spoil(look, held);
      if (i === LAST) pair.failed = true;
    }
    if (!closed) came();
    return next();
  };
  void Promise.all([next(), next(), next(), next()]);
  return pair;
}
