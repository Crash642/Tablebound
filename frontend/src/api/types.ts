/**
 * Hand-written TypeScript mirror of the rules v2 Pydantic contracts (ADR-0012):
 * backend/app/game/catalog.py (definitions), world.py (maps, campaigns), rules.py (stats, difficulty).
 * Keep in step with those files; the server stays the single validator — these types only
 * shape the forms and the client.
 */

export const STATS = ['strength', 'dexterity', 'intellect', 'endurance', 'perception', 'luck'] as const;
export type Stat = (typeof STATS)[number];
export const DIFFICULTIES = ['trivial', 'easy', 'normal', 'hard', 'very_hard', 'heroic'] as const;
export type Difficulty = (typeof DIFFICULTIES)[number];

export const DEF_ID = /^[a-z0-9][a-z0-9_.-]{0,95}$/;
export const LOCAL_ID = /^[a-z0-9][a-z0-9_.-]{0,63}$/;

export interface Media {
  icon?: string | null;
  image?: string | null;
  sfx?: Record<string, string>;
  animation?: Record<string, string>;
}

// ----------------------------------------------------------------- effects & ops
export const POLARITIES = ['buff', 'debuff', 'neutral'] as const;
export type Polarity = (typeof POLARITIES)[number];
export const TARGETS = ['self', 'ally', 'enemy', 'any_character', 'area', 'object', 'party'] as const;
export type Target = (typeof TARGETS)[number];

export interface EffectBody {
  canonical: string;
  polarity: Polarity;
  mode: 'instant' | 'modifier' | 'periodic' | 'control';
  potency: number;
  duration_turns: number;
  damage?: number;
  heal?: number;
  stat_mods?: Partial<Record<Stat, number>>;
  defense_mod?: number;
  movement_mod?: number;
  damage_mod?: number;
  control?: 'none' | 'stun' | 'root' | 'silence';
  exit_check?: Difficulty | null;
  cleanses?: string[];
}

export type Op =
  | { op: 'damage'; amount: number; target?: Target }
  | { op: 'heal'; amount: number; target?: Target }
  | { op: 'apply_effect'; effect: string; target?: Target }
  | { op: 'remove_effect'; canonical: string; target?: Target }
  | { op: 'give_item'; item?: string | null; group?: string | null; count?: number }
  /** F03: take an item away (a hand-over): from the acting hero (default) or the party; atomic, refused if missing */
  | { op: 'remove_item'; item: string; count?: number; from?: 'actor' | 'party' }
  | { op: 'spawn_encounter'; encounter: string }
  | { op: 'set_flag'; flag: string; value?: boolean }
  | { op: 'start_quest'; quest: string }
  | { op: 'narrate'; text_id: string }
  | { op: 'reveal_area'; area: string }
  | { op: 'atmosphere'; asset: string }
  /** 0.3.3: an NPC placed on a scene leaves, falls silent or comes back (`npc` — its id on that scene) */
  | { op: 'npc_state'; npc: string; state: 'active' | 'silent' | 'gone'; scene?: string | null; icon?: string | null }
  | { op: 'end_turn' };
export type OpName = Op['op'];
export const OP_NAMES: OpName[] = ['damage', 'heal', 'apply_effect', 'remove_effect', 'give_item', 'remove_item', 'spawn_encounter',
  'set_flag', 'start_quest', 'narrate', 'reveal_area', 'atmosphere', 'npc_state', 'end_turn'];

export interface Condition {
  has_item?: string | null;
  has_item_in_group?: string | null;
  stat_at_least?: Partial<Record<Stat, number>>;
  flag?: string | null;
  flag_absent?: string | null;
  flags_all?: string[];
  flags_none?: string[];
  quest_active?: string | null;
  quest_done?: string | null;
}

export interface CheckSpec {
  stat: Stat;
  difficulty: Difficulty;
  tool_group?: string | null;
  tool_required?: boolean;
}

// ----------------------------------------------------------------- definitions
export const DEF_STATUSES = ['supported', 'research_candidate', 'needs_mechanic', 'invalid'] as const;
export type DefStatus = (typeof DEF_STATUSES)[number];
export type Origin = 'manual' | 'procedural' | 'ai' | 'builtin';

export interface DefBase {
  id: string;
  version?: number;
  name: string;
  description?: string;
  setting?: string;
  tags?: string[];
  sets?: string[];
  media?: Media;
  status?: DefStatus;
  origin?: Origin;
  seed?: number | null;
  family?: string | null;
}

export interface Attack {
  name: string;
  stat: Stat;
  range: number;
  damage: number;
  accuracy?: number;
  on_hit?: Op[];
}

export const BEHAVIOUR_PROFILES = ['aggressive', 'defensive', 'cautious', 'support', 'boss'] as const;
export const BEHAVIOUR_ACTIONS = ['attack', 'advance', 'retreat', 'hold', 'ability', 'support'] as const;
export interface Behaviour {
  profile: (typeof BEHAVIOUR_PROFILES)[number];
  weights: Partial<Record<(typeof BEHAVIOUR_ACTIONS)[number], number>>;
}

export interface CharacterBody {
  stats: Partial<Record<Stat, number>>;
  hp?: number | null;
  attacks?: Attack[];
  abilities?: string[];
}

export const INTERACTION_ACTIONS = ['open', 'close', 'unlock', 'pick_lock', 'force', 'search', 'disarm', 'use',
  'pull', 'read', 'take', 'talk', 'travel'] as const;
export interface Interaction {
  action: (typeof INTERACTION_ACTIONS)[number];
  condition?: Condition;
  from_states?: string[];
  open_group?: string | null;
  check?: CheckSpec | null;
  consumes_key?: boolean;
  to_state?: string | null;
  ops?: Op[];
}

export interface EncounterMember { ref: string; count: number }

export const OBJECTIVE_TYPES = ['collect', 'deliver', 'use_item', 'defeat', 'visit', 'interact', 'dialogue', 'event',
  'flag', 'quest', 'real_world'] as const;
export interface Objective {
  type: (typeof OBJECTIVE_TYPES)[number];
  target?: string | null;
  group?: string | null;
  count?: number;
  area?: string | null;
  flag?: string | null;
  instruction?: string;
}

export interface DialogueOption {
  id: string;
  text: string;
  condition?: Condition;
  check?: CheckSpec | null;
  ops?: Op[];
  fail_ops?: Op[];
  next?: string | null;
  /** U32/F11: the node after a failed check (only with a check) */
  fail_next?: string | null;
}
export interface DialogueNode { id: string; speaker: string; text: string; options?: DialogueOption[] }
/** 0.3.3: another opening line — the first entry whose condition holds replaces `start` */
export interface DialogueStart { node: string; condition: Condition }

export interface GroupQuery { kinds?: string[]; subtypes?: string[]; tags_all?: string[]; setting?: string | null }

export const KINDS = ['class', 'hero_template', 'npc', 'enemy', 'weapon', 'gear', 'consumable', 'tool', 'item',
  'world_object', 'effect', 'ability', 'event', 'encounter', 'quest', 'dialogue', 'group'] as const;
export type Kind = (typeof KINDS)[number];

/**
 * One loose record type for every kind: the forms read/write fields by name and the server
 * (Pydantic, extra="forbid") decides what is valid. Kind-specific fields are listed in schema.ts.
 */
export interface Definition extends DefBase {
  kind: Kind;
  [field: string]: unknown;
}

// ----------------------------------------------------------------- maps & campaigns (world.py)
export interface Grid { cols: number; rows: number; cell_px: number; origin_x_px?: number; origin_y_px?: number }
export interface Cell { x: number; y: number }
export interface Rect { x: number; y: number; w: number; h: number }
export type PointKind = 'entry' | 'exit' | 'spawn';
export interface MapPoint { id: string; kind: PointKind; cell?: Cell | null }
export interface Region { id: string; purpose: 'placement' | 'area'; rects: Rect[]; kinds?: string[]; groups?: string[] }
export interface Placement {
  id: string;
  ref: string;
  cell?: Cell | null;
  state?: string | null;
  pinned?: boolean;
  open_group?: string | null;
  contents?: string[];
  hidden?: boolean;
}
export interface MapDef {
  id: string;
  version?: number;
  name: string;
  description?: string;
  image?: string | null;
  grid?: Grid | null;
  blocked?: string[];
  points?: MapPoint[];
  regions?: Region[];
  objects?: Placement[];
  tags?: string[];
  setting?: string;
  atmosphere?: string[];
  /** optional story points of a library map (copied into a scene when the map joins a campaign) */
  story_points?: MapStoryPoint[];
}
export interface MapStoryPoint { id: string; name?: string; text: string; area: Rect[]; who?: 'any' | 'n' | 'all'; n?: number; repeat?: boolean; audio?: string | null }

export interface NarrativePoint { id: string; name?: string; area?: Rect[]; who?: 'any' | 'n' | 'all'; n?: number; text_id: string; audio?: string | null; repeat?: boolean }
export const TRIGGER_SOURCES = ['area', 'object', 'scene_enter', 'turn', 'round', 'flag', 'quest', 'dialogue'] as const;
export interface Trigger {
  id: string;
  source: (typeof TRIGGER_SOURCES)[number];
  object_id?: string | null;
  area?: Rect[];
  condition?: Condition;
  ops: Op[];
  once?: boolean;
  order?: number;
}
export interface EventPool { id: string; events?: string[]; groups?: string[]; size?: number; frequency?: 'turn' | 'round' }
export const SCENE_ROLES = ['start', 'transit', 'encounter', 'story', 'free', 'terminal'] as const;
export interface Scene {
  id: string;
  map_id: string;
  map_version: number;
  name: string;
  role?: (typeof SCENE_ROLES)[number];
  placements?: Placement[];
  narrative?: NarrativePoint[];
  triggers?: Trigger[];
  event_pool?: EventPool | null;
  atmosphere?: string[];
  outcome?: 'victory' | 'defeat' | 'neutral' | null;
}
export interface Transition {
  id: string;
  from_scene: string;
  from_point: string;
  to_scene: string;
  to_point: string;
  condition?: Condition;
  two_way?: boolean;
  activation?: 'confirm' | 'auto';
}
export interface QuestBinding { quest: string; assigned_to?: 'party' | 'hero_slot'; hero_slot?: number | null; scene?: string | null }
export const PLAY_MODES = ['gm', 'no_gm', 'solo'] as const;
export const DEATH_MODES = ['permadeath', 'lenient'] as const;
export interface PartyRules {
  min_heroes?: number;
  max_heroes?: number;
  allowed_classes?: string[];
  class_limits?: Record<string, number>;
  hero_templates?: string[];
  modes?: (typeof PLAY_MODES)[number][];
  death_modes?: (typeof DEATH_MODES)[number][];
}
export interface Campaign {
  id: string;
  name: string;
  description?: string;
  premise?: string;
  setting?: string;
  sets?: string[];
  kind?: 'story' | 'free_table';
  prep?: 'manual' | 'procedural' | 'hybrid' | 'ai';
  ruleset?: string;
  duration?: 'short' | 'medium' | 'long';
  party?: PartyRules;
  scenes?: Scene[];
  transitions?: Transition[];
  start_scene?: string | null;
  start_point?: string | null;
  quests?: QuestBinding[];
  global_events?: EventPool | null;
  texts?: Record<string, string>;
  seed?: number;
  tags?: string[];
}

export interface Issue {
  level: 'error' | 'warning' | 'ok';
  code: string;
  /** English, from the server. */
  message: string;
  /** Russian text, present when the request said `Accept-Language: ru`. */
  text?: string | null;
  params?: Record<string, unknown>;
  scene?: string | null;
  ref?: string | null;
}
