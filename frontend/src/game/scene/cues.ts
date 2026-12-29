/**
 * B4: what a screen reads out of its own view for the pictures of the scene: how the map looks (`sceneState`) and what has
 * just happened on it (`Heard`). Only fields this role was sent; no word of a line is looked at.
 *
 * A line comes by two ways: the teller's in `pause`, a talk's in `world.dialogue`. Its `play` names one telling; a screen
 * remembers the tellings it has met, by either way, and starts the whole list of a new one once. What already stood on the
 * screen when it opened, or when a saved game was loaded, is remembered without a start: the look shows what came of it.
 */
import type { CharView, GameView, SpokenLine } from '../types';
import type { SceneAction, SceneFigure, SceneInit, SceneLine, SceneState } from './api';

export type Audience = SceneInit['audience'];
/** An action before its hour: `delay` ms from now, `start` is set by the one who holds the clock. */
export type Fresh = Omit<SceneAction, 'start'> & { delay: number };

export class Heard {
  private plays = new Set<string>();
  private at: { game: string; scene?: string; entry?: string; epoch: number } | null = null;
  /** a talk's telling under a word of the teller, and what it is going to begin */
  private under: { play: string; fx: string[] } | null = null;
  /** begun by nobody: the talk went away before the word over it was read. The report names it, no screen shows it later. */
  readonly gone: string[] = [];

  /** `epoch`: how many times the log of this game went back (a loaded save), `useGame().logCursor.epoch`. `story` (B5): a talk that
   * waits under a word of the teller is not on the screen yet; it is met when the word has been read. */
  take(view: GameView, audience: Audience, epoch = 0, story = false): Fresh[] {
    const was = this.at, now = { game: view.id, scene: view.scene?.id, entry: view.table?.entry, epoch };
    this.at = now;
    if (was?.game !== now.game) this.plays.clear();
    const kept = this.under, talk = view.world?.dialogue;
    this.under = null;
    if (kept && was?.game === now.game && was.epoch === epoch && talk?.play !== kept.play && view.pause?.play !== kept.play) this.gone.push(...kept.fx);
    // the same map entered anew without another one between: a load, not a passage
    const known = !was || was.game !== now.game || was.epoch !== epoch || (was.scene === now.scene && was.entry !== now.entry);
    const lines: [SceneAction['channel'], (SpokenLine & { again?: boolean }) | null | undefined][] = [['pause', view.pause], ['dialogue', view.world?.dialogue]];
    const out: Fresh[] = [];
    for (const [channel, line] of lines) {
      if (!line?.play || this.plays.has(line.play)) continue;
      if (story && !known && channel === 'dialogue' && view.pause) {
        this.under = { play: line.play, fx: (line.cues ?? []).flatMap((c) => c.fx ?? []) };
        continue;
      }
      this.plays.add(line.play);
      if (known || line.again) continue;
      for (const c of line.cues ?? []) {
        if (!c.fx || (audience !== 'gm' && closed(view, c.x, c.y))) continue;
        out.push({ play: line.play, key: line.key ?? null, channel, id: c.id, fx: c.fx, params: c.params ?? {}, delay: c.delay_ms ?? 0,
          ...(c.at != null ? { at: c.at } : {}), ...(c.x != null && c.y != null ? { x: c.x, y: c.y } : {}) });
      }
    }
    return out;
  }
}

function closed(view: GameView, x?: number, y?: number): boolean {
  const e = view.scene?.explored;
  return x != null && y != null && !!e?.length && e[y]?.[x] !== '1';
}

/** The tellings this screen shows now. */
export function openPlays(view: GameView): string[] {
  return [view.pause?.play, view.world?.dialogue?.play].filter((p): p is string => !!p);
}

/** B5: the open lines with what is bound to them, and whether the game waits for a deed. Nothing the screen does not show. */
function told(view: GameView, audience: Audience): Pick<SceneState, 'lines' | 'asks'> {
  const talk = view.world?.dialogue, lines: SceneLine[] = [];
  const add = (channel: SceneLine['channel'], line: (SpokenLine & { again?: boolean }) | null | undefined, choice: boolean) => {
    if (!line?.play || line.again || lines.some((l) => l.play === line.play)) return;
    lines.push({ play: line.play, channel, choice, cues: (line.cues ?? []).filter((c) => c.fx && (audience === 'gm' || !closed(view, c.x, c.y))).map((c) => ({ id: c.id, fx: c.fx!, params: c.params ?? {} })) });
  };
  add('pause', view.pause, false);
  if (!view.pause) add('dialogue', talk, (talk?.options ?? []).filter((x) => x.available !== false && !x.done).length > 1);
  return { lines, asks: view.combat || !!view.pending || !!talk?.awaiting_check || (!!view.pause && view.pause.kind !== 'narrative') };
}

/** `heroes`: the board draws them itself (no real figures on the table). `story`: the open lines too (B5). */
export function sceneState(view: GameView, heroes: boolean, story?: Audience): SceneState | null {
  const s = view.scene;
  if (!s?.grid) return null;
  const here = (list: CharView[]): SceneFigure[] => list.filter((c) => !c.hidden && c.pos.scene === s.id && c.pos.x != null && c.pos.y != null)
    .map((c) => ({ id: c.id, ref: c.ref, x: c.pos.x!, y: c.pos.y!, alive: c.alive }));
  return {
    scene: { id: s.id, map: s.map, look: s.look ?? [], ambience: s.ambience ?? [],
      stage: { ...(s.stage?.light ? { light: s.stage.light } : {}), ...(s.stage?.fade_ms != null ? { fade_ms: s.stage.fade_ms } : {}), params: s.stage?.params ?? {}, pieces: s.stage?.pieces ?? [] } },
    explored: s.explored ?? [], combat: !!view.combat,
    heroes: heroes ? here(view.heroes) : [], npcs: here(view.npcs), enemies: here(view.enemies),
    objects: view.objects.filter((o) => !o.hidden && !o.removed && o.x != null && o.y != null).map((o) => ({ id: o.id, ref: o.ref, x: o.x!, y: o.y!, state: o.state })),
    exits: (view.exits ?? []).filter((e) => e.x != null && e.y != null).map((e) => ({ point: e.point, x: e.x!, y: e.y!, open: e.condition_met })),
    ...(story ? { stand: here(view.heroes).map((h) => [h.x, h.y] as const), ...told(view, story) } : {}),
  };
}
