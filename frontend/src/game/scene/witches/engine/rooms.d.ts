import type { Images } from '../bank';
export interface RoomAsk { card: string; v?: number; d: number; id?: string; lineNo?: number; blank?: boolean }
export interface RoomFrame { pins: Record<string, [number, number]>; people: { name: string; k: string; x: number; y: number }[]; state?: Record<string, unknown> }
export function rooms9(canvas: HTMLCanvasElement, bank: Images): (e: RoomAsk, t: number, opts: Record<string, unknown>) => RoomFrame;
