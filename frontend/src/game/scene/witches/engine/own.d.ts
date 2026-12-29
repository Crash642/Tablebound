export interface Stage { C: HTMLCanvasElement; g: WebGL2RenderingContext; lost: boolean; reset?: () => void; load(name: string, im: TexImageSource & { width: number; height: number }, mip?: boolean): unknown }
type Draw = (s: Stage, t: number, o?: Record<string, unknown>) => void;
export function stageGL(): Stage | null;
export const initFlight: (s: Stage) => void, drawFlight: Draw, initHill: (s: Stage) => void, drawHill: Draw, initMill: (s: Stage) => void, drawMill: Draw;
export const FL: { d: number }, HILL: { d: number }, MILL: { d: number; contact: number };
