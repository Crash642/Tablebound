import type { Images } from '../bank';
export interface FieldPose { art: Record<string, string | number | boolean | null>; visible: string[]; exits: unknown[]; scene?: string }
export interface FieldAsk {
  scene: 'hill' | 'mill'; t: number; key: string; pose: FieldPose; act?: { key: string; from: string; to: string; hit: number; duration: number }; local?: number; touch?: number;
  angle?: number; rpm?: number; fall?: number; leave?: number; katLeave?: number; open?: number; near?: boolean; combat?: boolean; call?: number; mute?: boolean; quiet?: boolean; sheet?: 'over';
  /** a hand-over draws them: the circle at the moment `age` (s) of blow `n` (0 = at rest after `spent` blows), out of `visible` (null = it does
   * not, `way` = where the golden thread runs, `thread` = it is there now); Katrusya with her feet at x, y after `n` blows */
  ritual?: (g: CanvasRenderingContext2D, n: number, age: number, visible: readonly string[], spent: number) => { way?: readonly number[]; thread: readonly number[] | null } | null;
  /** the circle of the hand-over stands there all the time, not only for a blow */
  whole?: boolean; kat?: (g: CanvasRenderingContext2D, x: number, y: number, n: number) => void;
}
export function fieldRenderer8(canvas: HTMLCanvasElement, bank: Images): ((q: FieldAsk, opts: Record<string, unknown>) => unknown) & { dispose(): void };
