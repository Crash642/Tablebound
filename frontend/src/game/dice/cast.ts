/**
 * B5.1: how two real dice are thrown: the accepted motion of the three sets, moment by moment, in sizes of one cell of a
 * sheet. Nothing here knows a result: the faces come from the server's `check` entry, a column of the sheet ends on the face
 * it is asked for, and the last of the 25 moments is what the player reads.
 */
import table from './dice.json';

export type DiceLook = keyof typeof table;
export const LOOKS: DiceLook[] = ['bone', 'wood', 'magic'];
export const FRAME_MS = 25;
export const LAST = 24;
export const CELL = table.bone.cell;

/** The set a shared screen draws with: the computer's setting, bone when it says nothing (or something this build has not). */
export const lookOf = (x: unknown): DiceLook => (LOOKS.includes(x as DiceLook) ? (x as DiceLook) : 'bone');

/** Only a pair of ordinary dice has been made in these sets; one die, three, a d20 keep the drawn ones. */
export function isPair(faces: readonly unknown[], sides: number): boolean {
  return sides === 6 && faces.length === 2 && faces.every((f) => Number.isInteger(f) && (f as number) >= 1 && (f as number) <= 6);
}

/** The moment to draw: by the clock while the dice are in the air, the last one from the moment the result stands. */
export const momentOf = (ms: number, landed: boolean): number => (landed ? LAST : Math.max(0, Math.min(LAST - 1, Math.floor(ms / FRAME_MS))));

const hop = (t: number, a: number, b: number, h: number) => (t < a || t > b ? 0 : (h * 4 * (t - a) * (b - t)) / (b - a) ** 2);

export interface Laid { x: number; y: number; floor: number; bounce: number; col: number; row: number }

/** One die of the pair at one moment: its middle and the ground under it from the middle of the pair, and its cell of the sheet. */
export function lay(look: DiceLook, side: 0 | 1, face: number, moment: number): Laid {
  const d = table[look], u = 1 / d.pitch, up = u * Math.sin(d.tilt);
  const t = Math.min(1, (moment * FRAME_MS) / (side ? 600 : 560)), left = (1 - t) ** 1.63;
  const bounce = hop(t, 0, .47, 1.21) + hop(t, .47, .766, .43) + hop(t, .766, .92, .12) + hop(t, .92, 1, .019);
  const floor = up - left * .732;
  return { x: (side ? 1 : -1) * (.45 + left * .63), y: floor - up * (d.height[moment][side * 6 + face - 1] + bounce), floor, bounce, col: face - 1, row: side };
}
