import type { Images } from '../bank';
export interface FairAsk { id: string; d: number; night?: boolean; post?: boolean; dog?: boolean; down?: boolean }
export function fair9(canvas: HTMLCanvasElement, bank: Images): (e: FairAsk, t: number, opts: Record<string, unknown>) => { swing: number };
