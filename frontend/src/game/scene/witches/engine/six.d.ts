import type { Images } from '../bank';
export interface SixAsk { scene: string; id?: string; effect?: string; time: number; progress: number; active?: boolean; span?: number; settings?: { fx?: boolean; lens?: boolean }; params?: Record<string, unknown>; visible?: string[] }
export function create(board: HTMLCanvasElement, library: Images): { render(q: SixAsk): unknown };
