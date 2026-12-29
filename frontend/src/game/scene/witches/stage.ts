/**
 * B5: the three scenes drawn by a graphics card: the flight, the seventh blow and the wheel. One context for the page
 * (a browser keeps only a few), opened with a map that has such a scene and let go a while after the last one. A context
 * that is lost leaves the still frame of the scene; when it comes back the textures are laid again and the scene goes on.
 */
import { drawFlight, drawHill, drawMill, FL, HILL, initFlight, initHill, initMill, MILL, stageGL, type Stage } from './engine/own';
import { namesOf, urlOf } from './bank';
import { pace } from './pace';

export type OwnKind = 'flight' | 'hill' | 'mill';
interface Scene { init(s: Stage): void; draw(s: Stage, t: number, o?: Record<string, unknown>): void; args: Record<string, unknown>; pics: RegExp; d: number; solid: [number, number]; /** and where nothing of the board shines through, measured on its frames */ full: [number, number][]; warm: number[]; /** the board comes closer with the picture, as long as it is seen around it */ near?(t: number): Near | null }
/** The camera over the board: `x`,`y` (of the map's 1568 × 1120) stand still, everything else comes `k` times closer to it. */
export interface Near { x: number; y: number; k: number }
/** The cauldron on the map: its centre and the radius of its rim. */
const POT = [840, 504, 195], OPEN = .6;
const SCENES: Record<OwnKind, Scene> = {
  flight: { init: initFlight, draw: drawFlight, args: { from: [616, 392], to: [385, 485] }, pics: /^f_/, d: FL.d, solid: [.81, 7.46], full: [[.81, 6.7]], warm: [.4, 3, 5.4] },
  hill: { init: initHill, draw: drawHill, args: { map: POT }, pics: /^h_|^f_5$|^m_wheel$/, d: HILL.d, solid: [OPEN, 9.4], full: [[OPEN, 4.3], [4.5, 5.1], [5.6, 9.37]], warm: [.3, 2.6, 4.2, 7.2, 8.8], near: (t) => (t < OPEN ? HILL.near(t, POT) : null) },
  mill: { init: initMill, draw: drawMill, args: { map: [784, 440, 170] }, pics: /^m_/, d: MILL.d, solid: [.5, 8.6], full: [[.5, 8.6]], warm: [.3, 1.3, 2, 5] },
};
const KEEP_MS = 20000;

let stage: Stage | null = null, users = 0, timer = 0;
const loaded = new Map<string, HTMLImageElement>(), fresh = new Set<OwnKind>();

function open(): Stage | null {
  window.clearTimeout(timer);
  users++;
  if (stage) return stage;
  stage = stageGL();
  if (stage) stage.reset = () => { fresh.clear(); };
  return stage;
}
function close(): void {
  if (--users > 0) return;
  timer = window.setTimeout(() => {
    if (users > 0 || !stage) return;
    stage.g.getExtension('WEBGL_lose_context')?.loseContext();
    stage = null;
    fresh.clear();
    loaded.clear();
  }, KEEP_MS);
}

async function picture(name: string): Promise<HTMLImageElement> {
  const had = loaded.get(name);
  if (had) return had;
  const im = new Image();
  im.src = urlOf('own', name);
  await im.decode();
  loaded.set(name, im);
  return im;
}
/** Programs and textures of a scene, laid once for a context (and once more for the one that came back). */
function lay(s: Stage, kind: OwnKind): void {
  if (fresh.has(kind)) return;
  const scene = SCENES[kind];
  scene.init(s);
  for (const [name, im] of loaded) if (scene.pics.test(name)) s.load(name, im);
  fresh.add(kind);
}

export interface OwnScene {
  readonly d: number;
  /** the picture closes the whole board at this moment of the scene */
  solid(t: number): boolean;
  /** nothing of the board is to be seen through it */
  full(t: number): boolean;
  /** how close the board under it has come at this moment; null = it lies as it lies */
  near(t: number): Near | null;
  /** draws the moment `t` and lays it on `g`; false = there was no context, the still frame has been laid */
  put(g: CanvasRenderingContext2D, t: number): boolean;
  close(): void;
}

/** A sheet as large as it is seen, in steps of a twentieth. */
const sizeFor = (px: number): number => Math.min(1, Math.max(.3, Math.ceil((px / 1568) * 20) / 20));
/** What a frame may cost, ms: on a card that needs more the sheet gets smaller, never under six tenths. */
const PRICE = 9;

/** `width`: real pixels of the map on this screen. */
export async function openScene(kind: OwnKind, width: () => number = () => 1568): Promise<OwnScene> {
  const scene = SCENES[kind], dot = new Uint8Array(4);
  let less = 1;
  const read = (s: Stage) => s.g.readPixels(0, 0, 1, 1, s.g.RGBA, s.g.UNSIGNED_BYTE, dot);
  let mine = open(), closed = false;
  const shut = () => { if (!closed) { closed = true; close(); } };
  try {
    const names = namesOf('own').filter((k) => scene.pics.test(k));
    const [still] = await Promise.all([picture(`still_${kind}`), ...names.map(picture)]);
    if (mine && !mine.lost) {
      mine.size(sizeFor(width()));
      lay(mine, kind);
      // the first drawing of every part of a scene builds its programs: here, not in the middle of the story
      for (const t of scene.warm) scene.draw(mine, t, scene.args);
      read(mine);
      const cost: number[] = [];
      for (let i = 0; i < 3; i++) {
        const at = performance.now();
        scene.draw(mine, scene.warm[1] + i / 60, scene.args);
        read(mine);
        cost.push(performance.now() - at);
      }
      const ms = Math.min(...cost);
      pace.price(ms);
      if (ms > PRICE) less = Math.max(.6, Math.sqrt(PRICE / ms));
    }
    return {
      d: scene.d,
      solid: (t) => t >= scene.solid[0] && t <= scene.solid[1],
      full: (t) => scene.full.some(([a, b]) => t >= a && t <= b),
      near: (t) => scene.near?.(t) ?? null,
      put(g, t) {
        if (mine !== stage) mine = stage;
        if (!mine || mine.lost || mine.g.isContextLost()) { g.drawImage(still, 0, 0, 1568, 1120); return false; }
        mine.size(sizeFor(width()) * less);
        lay(mine, kind);
        scene.draw(mine, t, scene.args);
        g.drawImage(mine.C, 0, 0, 1568, 1120);
        return true;
      },
      close: shut,
    };
  } catch (e) {
    shut();
    throw e;
  }
}
/** For the checks: takes the context away as a driver would; it comes back after `ms`. */
export function loseStage(ms = 1000): boolean {
  const x = stage?.g.getExtension('WEBGL_lose_context');
  if (!x) return false;
  x.loseContext();
  window.setTimeout(() => x.restoreContext(), ms);
  return true;
}
export const stageUsers = (): number => users;
