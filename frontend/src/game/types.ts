/**
 * Shapes of the rules-v2 role views (backend/app/game/views.py) as the play screens read them.
 * Every field the server may omit for an audience is optional here: the UI never assumes it
 * received more than its role is allowed to see.
 */

export type Side = 'hero' | 'enemy' | 'npc';
export type StatKey = string;

export interface Status {
  canonical: string;
  effect: string;
  polarity: 'buff' | 'debuff' | 'neutral';
  remaining: number;
  control: string;
}

export interface CharView {
  id: string;
  side: Side;
  name: string;
  ref: string;
  class_id?: string | null;
  hp: number;
  max_hp: number;
  alive: boolean;
  pos: { scene: string; x: number | null; y: number | null };
  statuses: Status[];
  equipped?: Record<string, string | null>;
  revive_left?: number;
  // GM view only
  hidden?: boolean;
  engaged?: boolean;
  effective_stats?: Record<string, number>;
  defense?: number;
}

export interface MeView extends CharView {
  inventory: string[];
  abilities: string[];
  cooldowns: Record<string, number>;
  permanent_effects: string[];
  base_stats: Record<string, number>;
  effective_stats: Record<string, number>;
  defense: number;
  movement: number;
  control_immunity: number;
  controller?: string | null;
}

export interface ObjView {
  id: string;
  ref: string;
  name: string;
  kind: 'world_object' | 'loose';
  subtype?: string | null;
  x: number | null;
  y: number | null;
  state: string;
  looted: boolean;
  contents?: string[];
  hidden?: boolean;
  removed?: boolean;
}

export interface GridView { cols: number; rows: number; cell_px: number; origin_x_px?: number; origin_y_px?: number }

export interface SceneView {
  id: string;
  name: string;
  map: string;
  image?: string | null;
  grid: GridView | null;
  explored: string[];
  atmosphere?: string | null;
}

export interface Pending { check: string; hero: string; kind: string; stat: string; target: number; modifier: number; dice: string }
export interface MyPending { check: string; kind: string; stat: string; target: number; modifier: number; dice_count: number; dice_sides: number }

export interface PauseView { kind: string; id: string; awaiting: string[]; data?: Record<string, unknown> }

export interface QuestView {
  id: string;
  status?: string;
  secret?: boolean;
  optional?: boolean;
  name?: string;
  title?: string;
  description?: string;
  progress?: unknown;
  count?: number;
  hero?: string;
}

export interface LogEntry { seq: number; kind: string; audience?: string; data: Record<string, unknown> }

export interface DialogueOptionView { id: string; text: string; available?: boolean; risky?: boolean; secret?: boolean }
export interface DialogueView {
  id: string;
  step: number;
  hero?: string;
  npc?: string;
  private?: boolean;
  awaiting_check?: boolean;
  render?: { speaker?: string; text?: string; options?: DialogueOptionView[] };
}

/** public_view (+ hero_view / gm_view extras). */
export interface GameView {
  format: number;
  id: string;
  mode: 'gm' | 'no_gm' | 'solo' | 'test';
  dice_mode: 'digital' | 'physical';
  death_mode: 'permadeath' | 'lenient';
  started: boolean;
  outcome: 'victory' | 'defeat' | null;
  combat: boolean;
  enemy_control: 'auto' | 'manual';
  round: number;
  turn: { side: 'heroes' | 'enemies'; active: string | null; movement_left: number | null };
  pause: PauseView | null;
  pending: Pending | null;
  scene: SceneView | null;
  heroes: CharView[];
  enemies: CharView[];
  npcs: CharView[];
  objects: ObjView[];
  quests: QuestView[];
  logs: LogEntry[];
  // hero_view
  viewer?: string;
  me?: MeView;
  legal_moves?: [number, number][];
  my_pending?: MyPending | null;
  // several heroes on one device (solo with 2+ heroes): own blocks without legal moves
  mine?: Record<string, MeView>;
  // gm_view
  enemy_control_requested?: 'auto' | 'manual' | null;
  state?: Record<string, unknown>;
  // optional extras a later backend may add (shown when present, never invented)
  dialogue?: DialogueView | null;
  names?: Record<string, string>;
  actions?: Record<string, string[]>;
  prepared_events?: { id: string; name?: string }[];
  // GM remote phone (app/play/hub.py remote_block)
  remote?: {
    events: { id: string; name: string; category?: string }[];
    triggers: { id: string; source?: string }[];
    pause: { kind: string; id: string; awaiting: string[] } | null;
    enemy_control: 'auto' | 'manual' | null;
    enemy_control_requested: 'auto' | 'manual' | null;
  };
}

/** GET /api/v2/playthroughs/{pid}/state */
export interface PlaythroughInfo {
  id: string;
  campaign_id: string;
  campaign_version: number;
  mode: string;
  test: boolean;
  revision: number;
  status: string;
  created_at?: string;
  updated_at?: string;
}

export interface StateResponse extends PlaythroughInfo { state: GameView | null; state_unavailable?: string }

export interface CommandResult {
  command_id: string;
  status: 'committed' | 'rejected';
  revision: number;
  data?: Record<string, unknown> | null;
  log?: LogEntry[];
  error?: { code: string; message: string };
  replayed?: boolean;
}

export const STAT_KEYS = ['strength', 'dexterity', 'intellect', 'endurance', 'perception', 'luck'] as const;
