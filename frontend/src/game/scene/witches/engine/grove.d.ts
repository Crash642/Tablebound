import type { Images } from '../bank';
export interface GroveAsk { id: string; d: number; fx?: string | null; stage?: number; side?: number }
export function grove9(canvas: HTMLCanvasElement, bank: Images): (e: GroveAsk, t: number, opts: Record<string, unknown>) => unknown;
