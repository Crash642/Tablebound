// Mirrors backend/app/domain/state.py (protocol version 1). Field suffix = coordinate space:
// *_mm table space, *_map_px map image space, corners_px projector device space.
import type { Vec2 } from '../calibration/geometry';

export const PROTOCOL_VERSION = 1;

export interface ProjectionProfile {
  id: string;
  name: string;
  table_w_mm: number;
  table_h_mm: number;
  output_w_px: number;
  output_h_px: number;
  corners_px: Vec2[];
  physically_verified: boolean;
}

export interface Grid {
  kind: 'square' | 'none';
  map_cell_px: number;
  origin_map_px: Vec2;
  opacity: number;
  color: string;
  snap: boolean;
  units_per_cell: number;
  unit_name: string;
}

export interface Placement {
  scale_mode: 'true' | 'fit';
  cell_mm: number;
  rotation: 0 | 90 | 180 | 270;
  center_mm: Vec2;
  anchor_map_px: Vec2;
}

export interface Token {
  id: string;
  label: string;
  pos_map_px: Vec2;
  size_mm: number;
  color: string;
  hidden: boolean;
}

export interface Region {
  id: string;
  name: string;
  x_map_px: number;
  y_map_px: number;
  w_map_px: number;
  h_map_px: number;
}

export interface Fog {
  enabled: boolean;
  /** Server-internal mask pointer: decreases on undo — never use it for ordering. */
  version: number;
  /** Monotonic change counter: ordering and cache-busting key for the fog overlay. */
  rev: number;
  /** rev of the last change that may have hidden something: no older mask may stand in. */
  closed_rev: number;
}

export interface Scene {
  id: string;
  name: string;
  asset_id: string | null;
  map_url: string | null;
  map_w_px: number;
  map_h_px: number;
  grid: Grid;
  placement: Placement;
  fog: Fog;
  tokens: Record<string, Token>;
  regions: Record<string, Region>;
}

export type Action =
  | { type: 'fog.reveal_region' | 'fog.hide_region'; scene_id: string; region_id: string }
  | { type: 'token.show' | 'token.hide'; scene_id: string; token_id: string }
  | { type: 'scene.publish'; scene_id: string }
  | { type: 'blackout.on' }
  | { type: 'flag.set'; name: string; value: boolean | number | string };

export interface EventDef {
  id: string;
  name: string;
  scene_id: string | null;
  beat_ids: string[];
  actions: Action[];
  one_shot: boolean;
  remote: boolean;
  confirm: boolean;
}

export interface Beat {
  id: string;
  name: string;
  next: string[];
  on_enter: string[];
}

export interface Story {
  beats: Beat[];
  current_beat_id: string | null;
  flags: Record<string, boolean | number | string>;
}

export interface DiceSettings {
  animate: boolean;
  duration_s: number;
}

/** GM-trusted snapshot. */
export interface SessionState {
  name: string;
  revision: number;
  blackout: boolean;
  test_pattern: boolean;
  projection: ProjectionProfile;
  scenes: Record<string, Scene>;
  working_scene_id: string | null;
  published_scene_id: string | null;
  story: Story;
  events: EventDef[];
  executed: Record<string, string>;
  dice: DiceSettings;
}

export interface PublicScene {
  id: string;
  map_url: string | null;
  map_w_px: number;
  map_h_px: number;
  grid: Grid;
  placement: Placement;
  fog: Fog;
  tokens: Token[];
}

/** What the projector receives. */
export interface PublicState {
  revision: number;
  blackout: boolean;
  test_pattern: boolean;
  projection: ProjectionProfile;
  scene: PublicScene | null;
  dice: DiceSettings;
}

export type EventStatus = 'available' | 'done' | 'unavailable';

export interface RemoteBeat {
  id: string;
  name: string;
}

/** GM remote (phone): controls only. */
export interface RemoteState {
  revision: number;
  campaign: string;
  blackout: boolean;
  published_scene: string | null;
  current_beat: RemoteBeat | null;
  transitions: RemoteBeat[];
  events: { id: string; name: string; status: EventStatus; confirm: boolean; consequential: boolean }[];
}

export interface RollResult {
  id: string;
  sides: number;
  count: number;
  modifier: number;
  values: number[];
  total: number;
  source: 'digital' | 'manual';
  visibility: 'public' | 'secret';
  label: string;
  initiator: string;
  created_at: string;
}

export const DICE_SIDES = [4, 6, 8, 10, 12, 20, 100] as const;

export interface DisplayInfo {
  width: number;
  height: number;
  dpr: number;
  label?: string;
}

export interface CommandResult {
  command_id: string;
  status: 'committed' | 'rejected';
  revision: number;
  error?: { code: string; message: string } | null;
  data?: Record<string, unknown> | null;
}

/** Ephemeral server messages: shown when they arrive, never part of a snapshot, never replayed. */
export type LiveMessage =
  | { type: 'dice'; roll: RollResult }
  | { type: 'event_executed'; event_id: string; name: string; execution_id: string; cause: string };

export function rollNotation(r: Pick<RollResult, 'count' | 'sides' | 'modifier'>): string {
  const mod = r.modifier ? (r.modifier > 0 ? `+${r.modifier}` : `${r.modifier}`) : '';
  return `${r.count}d${r.sides}${mod}`;
}

/** The public view as the GM preview must show it — computed exactly like backend public_view(). */
export function publicFromSession(s: SessionState): PublicState {
  const sc = !s.blackout && s.published_scene_id ? s.scenes[s.published_scene_id] ?? null : null;
  return {
    revision: s.revision,
    blackout: s.blackout,
    test_pattern: s.test_pattern && !s.blackout,
    projection: s.projection,
    scene: sc && toPublicScene(sc),
    dice: s.dice,
  };
}

export function toPublicScene(sc: Scene): PublicScene {
  return {
    id: sc.id,
    map_url: sc.map_url,
    map_w_px: sc.map_w_px,
    map_h_px: sc.map_h_px,
    grid: sc.grid,
    placement: sc.placement,
    fog: sc.fog,
    tokens: Object.values(sc.tokens).filter((t) => !t.hidden),
  };
}

export function eventStatus(s: SessionState, e: EventDef): EventStatus {
  if (e.one_shot && e.id in s.executed) return 'done';
  if (e.scene_id !== null && e.scene_id !== s.published_scene_id) return 'unavailable';
  if (e.beat_ids.length && !e.beat_ids.includes(s.story.current_beat_id ?? '')) return 'unavailable';
  return 'available';
}

// --- G1 adventure (role `player`, ADR-0008) -------------------------------------------------

export type Stat = 'sila' | 'lovk' | 'razum';

export interface CheckRoll {
  roll_id: string;
  hero: string;
  stat: Stat;
  values: number[];
  bonus: number;
  total: number;
  dc: number;
  success: boolean;
}

export interface AdvLogEntry {
  n: number;
  kind: 'story' | 'action' | 'check' | 'effect' | 'system';
  text: string;
  hero: string | null;
  roll: CheckRoll | null;
}

export interface AdvChoice {
  id: string;
  label: string;
  kind: 'move' | 'inspect' | 'check' | 'talk' | 'item';
  check: { stat: Stat; stat_name: string; dc: number } | null;
}

export interface AdvItem {
  id: string;
  name: string;
  desc: string;
  kind: 'gear' | 'consumable' | 'key';
  usable: boolean;
}

export interface AdvHero {
  id: string;
  name: string;
  title: string;
  stats: Record<Stat, number>;
  hp: number;
  max_hp: number;
  down: boolean;
  items: AdvItem[];
}

/** Only what the players may see now: no other nodes, targets or flags. */
export interface AdventureView {
  revision: number;
  scenario_title: string;
  mode: 'turns' | 'free';
  status: 'playing' | 'defeated' | 'ended';
  node_id: string;
  node_title: string;
  node_text: string;
  choices: AdvChoice[];
  heroes: AdvHero[];
  active: string;
  log: AdvLogEntry[];
  ending: { title: string; text: string; kind: 'good' | 'bitter' } | null;
  defeats: number;
}

export interface PlayerState {
  revision: number;
  campaign: string;
  table: PublicState;
  adventure: AdventureView | null;
}

export interface SaveSlot {
  slot: number;
  label: string | null;
  created_at: string | null;
}
