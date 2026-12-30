/**
 * B4: what a picture that moves on the map is, for the one who draws it and for the board that shows it.
 *
 * A LAYER draws one picture of the whole map on a canvas of its own (Canvas 2D or WebGL2) and hands it over every frame.
 * Everything else is the board's: which layer exists, when it is asked for a frame, where on the screen the map lies, what
 * is closed, the grid, the marks, the input and the correction of the projector. A layer is told only what this very
 * screen may show (`SceneState`), and a new action of the game exactly once (`SceneAction`).
 */
import type { Spot } from './spots';

/** The picture a layer draws: the whole map, cell (0,0) at its top left corner, y down. Never the margins of a window. */
export interface Surface {
  /** size of the picture, real pixels: `cols * cell` × `rows * cell` */
  w: number;
  h: number;
  /** real pixels in the side of a cell; cell (x, y) covers x*cell … (x+1)*cell, its middle is (x+.5)*cell */
  cell: number;
  /** real pixels in one CSS pixel: for the width of a line that has to look the same everywhere */
  px: number;
  cols: number;
  rows: number;
}

export interface SceneInit {
  /** ids of the scene and of its map: which pictures to take */
  scene: string;
  map: string;
  surface: Surface;
  /** whose screen: the shared field and the projector, a player's own map, the Game Master's */
  audience: 'public' | 'player' | 'gm';
  /** this computer asks for less motion: no frames by themselves, no actions, only the look */
  still: boolean;
  /** «something of mine has changed» (a picture has loaded): the board asks for a frame soon */
  redraw(): void;
  /** «make me anew»: a graphics context inside the layer was lost and has come back. The board itself watches only the
   * canvas it is given by `frame` */
  renew(): void;
  /** B5: an action of this telling is still to come (the dice fly, a delay runs). A picture that finds its line open and
   * nothing coming was opened by a load: it stands in its last pose and tells nothing again */
  coming?(play: string): boolean;
}

/** A figure, an object or an exit this screen shows. A figure the players do not see is in no list, for the Game Master too. */
export interface SceneFigure { id: string; ref: string; x: number; y: number; alive: boolean }
export interface SceneThing { id: string; ref: string; x: number; y: number; state: string }
export interface SceneExit { point: string; x: number; y: number; open: boolean }
export interface ScenePiece { id: string; art: string; at?: string; x?: number; y?: number; cells?: [number, number][]; params?: Readonly<Record<string, unknown>> }

/** How the map looks NOW. Whole every time, never a difference; the field names are those of the B3.1 examples (`input`). */
export interface SceneState {
  scene: { id: string; map: string; look: readonly string[]; ambience: readonly string[];
    stage: { light?: string; fade_ms?: number; params: Readonly<Record<string, unknown>>; pieces: readonly ScenePiece[] } };
  /** a row of '0'/'1' for every row of the map; an empty list = nothing is closed */
  explored: readonly string[];
  combat: boolean;
  /** empty when real figures stand on the table */
  heroes: readonly SceneFigure[];
  /** B5: the cells the heroes stand on, the real figures on the table too: the map may lay something under them */
  stand?: readonly (readonly [number, number])[];
  npcs: readonly SceneFigure[];
  enemies: readonly SceneFigure[];
  objects: readonly SceneThing[];
  exits: readonly SceneExit[];
  /** B5, only where stories are told over the board: the lines this screen shows now with the actions bound to them */
  lines?: readonly SceneLine[];
  /** B5: the game waits for a deed of the players (a fight, a roll, a vote, a decision): the board has to be free */
  asks?: boolean;
}
export interface SceneLine {
  play: string;
  channel: SceneAction['channel'];
  /** the players have to choose between answers here, not only to read on */
  choice: boolean;
  cues: readonly { id: string; fx: string; params: Readonly<Record<string, unknown>> }[];
}

/** One thing that has just happened. It is told once, when its delay is over, and never again after a load. */
export interface SceneAction {
  /** the occurrence: the same `play` is the same telling, a new one is a new action even with the same `key` */
  play: string;
  key: string | null;
  /** the teller (`pause.cues`) or a talk (`world.dialogue.cues`) */
  channel: 'pause' | 'dialogue';
  /** the name of the effect within its line, and the effect itself */
  id: string;
  fx: string;
  params: Readonly<Record<string, unknown>>;
  /** where, when the campaign says so: an id out of `SceneState` and its cell */
  at?: string;
  x?: number;
  y?: number;
  /** the moment it began, ms of the clock of `FrameTime.now`; progress = (now - start) / length. Never earlier than the
   * first frame of the layers: however long they were loading, an action is seen from its beginning. Only behind another
   * window of the same computer it may lie up to a quarter of a second back (B5): both show the same moment */
  start: number;
}

/** The one clock of the page, ms. `dt` is the time since this layer's last frame, 100 at most. */
export interface FrameTime { now: number; dt: number }

export interface SceneLayer {
  /** what has to be loaded before the first frame. Until then the layer hears `state`, `resize` and `dispose` only, its
   * `covers` do not count, and new actions wait for it (15 s at most). A failure takes this layer away alone.
   * None = the layer can draw at once */
  readonly ready?: Promise<unknown>;
  /** `ground` lies on the map under the figures, `air` (the default) over them; both under the fog, the grid and the marks.
   * `over` (B5) lies over all of the board, under everything the page puts there: subtitles, questions, dice, buttons */
  readonly order?: 'ground' | 'air' | 'over';
  readonly blend?: 'source-over' | 'screen' | 'multiply' | 'lighter';
  /** frames a second this layer needs at most; none = as many as the screen shows */
  readonly fps?: number;
  /** B5.3, ms: what a weak card needs between two frames of the whole board. News that come sooner after a frame wait for the
   * next one, and come together; none or 0 = they are shown at once. Read with every frame */
  readonly least?: number;
  /** B5.4, ms of the page's clock: the moments of blows that are still to be seen. The frame of such a moment waits for nothing,
   * and none is begun right before it: in every window the blow, its light and its mark are one frame, and the same one */
  readonly beats?: readonly number[];
  /** what the layer draws itself now, so that the board does not draw it too: the map's picture, figures and things by their ids.
   * Read after `state` and after `redraw`. Gone with the layer: a broken one gives the board's own figures back. */
  readonly covers?: { map?: boolean; figures?: readonly string[]; things?: readonly string[]; /** those of them drawn beside their cell */ spots?: readonly Spot[] };
  /** 0…1, B5: how far the tokens of the board step back under the large picture of this layer. Read with every frame */
  readonly hush?: number;
  /** B5.1, only of an `over` layer: its last frame covers the whole map and lets nothing through: the board under it need not be
   * laid again. Read right after `frame` */
  readonly full?: boolean;
  /** B5.1, only of an `over` layer: the board under it as its camera sees it. The point `x`,`y` (0…1 of the map) stands still,
   * everything on the board comes `k` times closer to it, cells and tokens too. A picture alone: nobody is moved by it.
   * Read with every frame */
  readonly near?: { x: number; y: number; k: number } | null;
  /** B5.1: cells whose token lets through what is happening right behind it (`a`: what is left of the token). The token keeps
   * its cell, its mark and its place under a finger. `see` (B5.4): a round place of the cell, its middle and radius in cells,
   * where nothing of the token is laid at all. Read with every frame */
  readonly thin?: readonly { x: number; y: number; a: number; see?: readonly [number, number, number] }[];
  resize(s: Surface): void;
  /** the look; the first one comes before any frame. Starts nothing. A look that came with an action is told together with
   * it: until then (the layers load, the dice fly, the delay runs) the layer keeps the one from before */
  state(s: SceneState): void;
  /** true = the effect is known and has begun. `before`: the look this screen had before the telling, for whom the new one
   * has no more (Katrusya has left the data in the very line in which she flies away). null = there was none on this map */
  play(a: SceneAction, before: SceneState | null): boolean;
  /** B5: only these tellings are still on the screen: whatever belonged to another one is over with the very next frame */
  stop?(open: readonly string[]): void;
  /** draw and give the canvas (any size: it is laid over the whole map), or null = nothing to show now */
  frame(t: FrameTime): HTMLCanvasElement | OffscreenCanvas | null;
  /** whether the next frame will differ by itself (a flow, an action still going) */
  moving(): boolean;
  /** for the diagnostics of the page alone */
  about?(): Readonly<Record<string, unknown>>;
  dispose(): void;
}

/** Called when a map opens (and again when a lost graphics context comes back). null = nothing for this scene. */
export type SceneFactory = (init: SceneInit) => SceneLayer | null;
