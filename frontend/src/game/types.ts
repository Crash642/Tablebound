/**
 * Shapes of the rules-v2 role views (backend/app/game/views.py) as the play screens read them.
 * Every field the server may omit for an audience is optional here: the UI never assumes it
 * received more than its role is allowed to see.
 */

import type { LineSound, Say as SoundSay, SoundView } from './sound/types';

export type Side = 'hero' | 'enemy' | 'npc';

export interface Status {
  canonical: string;
  effect: string;
  polarity: 'buff' | 'debuff' | 'neutral';
  remaining: number;
  control: string;
}

export interface CharView {
  id: string;
  /** a hero of a phone game that this computer controls (its phone was revoked mid-game) */
  by_pc?: boolean;
  side: Side;
  name: string;
  ref: string;
  class_id?: string | null;
  /** B5.2: a hero's public key of its picture (the ready-made hero it was made from), null when nothing is known */
  look?: string | null;
  hp: number;
  max_hp: number;
  alive: boolean;
  pos: { scene: string; x: number | null; y: number | null };
  statuses: Status[];
  equipped?: Record<string, string | null>;
  revive_left?: number;
  /** F07: whether this fallen hero can be revived now (server-decided), why not, and how many attempts are left */
  revive?: ReviveState | null;
  // GM view only
  hidden?: boolean;
  engaged?: boolean;
  effective_stats?: Record<string, number>;
  defense?: number;
  attacks?: EnemyAttack[];
}

/** gm_view enemies[i].attacks — the index is what manual `enemy_act {action:'attack', attack}` takes. */
export interface EnemyAttack { index: number; name: string; stat: string; range: number; damage: unknown; accuracy?: number | null }

/** hero_view objects[i].actions — judged by the engine with the same code as `interact`. */
export interface ObjAction {
  action: string;
  kind: 'simple' | 'check';
  stat: string | null;
  difficulty: number | null;
  /** the action takes a key: this hero carries a matching one, or not */
  key: 'held' | 'missing' | null;
  /** U07: what exactly is missing when reason is condition_unmet (server-side, no secrets) */
  reason_detail?: UnmetReason | null;
  available: boolean;
  reason: string | null;
  /** D24: what the action does (server op hints) and whether its one-time effect is already spent. */
  effects?: { kind: 'heal' | 'effect' | 'mechanism'; amount?: number; target?: string; effect?: string }[];
  spent?: boolean;
}

export interface MeView extends CharView {
  inventory: string[];
  abilities: string[];
  cooldowns: Record<string, number>;
  /** D15: the server's list — context, target kind, usability and the refusal code (no client guessing). */
  ability_options?: AbilityOption[];
  /** D27: equip/unequip/use from the server with the concrete changes (no guessing by item kind). */
  item_options?: ItemOptions;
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
  actions?: ObjAction[];
  /** D26: the object blocks its cell in its current state (definition's blocks_movement). */
  blocks?: boolean;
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
  score?: 'home' | 'road' | 'alarm' | 'ritual' | 'turning' | 'quiet';
  /** §8: light cosmetic atmosphere over the map (mist, smoke, embers, dust, wind, rain, snow) */
  ambience?: import('./Atmosphere').Ambience[];
  /** night task §3: the map's look from its geometry — theme from the tags, walls only where explored */
  terrain?: { theme: string; walls: string[] } | null;
  /** which looks of the scene hold right now, in the order they are laid over each other (a state, never an event) */
  look?: string[];
  /** the dress of those looks, already cut down to what this viewer sees; none when the campaign ships no stage.json */
  stage?: StageView;
}

/** One sound or effect of a moment. `at` is a figure or an object of this very view, `x`/`y` its cell. */
export interface StageCue { id: string; sound?: string; fx?: string; at?: string; x?: number; y?: number; delay_ms: number; volume: number; params?: Record<string, unknown> }
export interface StagePiece { id: string; art: string; at?: string; x?: number; y?: number; cells?: [number, number][]; params?: Record<string, unknown> }
export interface StageView {
  light?: string; fade_ms?: number; music?: string; bed?: string; image?: string;
  params?: Record<string, unknown>;
  pieces?: StagePiece[];
  /** what a blow looks and sounds like here; when it happens is said by the log line `check` with kind `attack` */
  events?: Partial<Record<'hit' | 'miss' | 'crit' | 'down', StageCue[]>>;
}
/** A spoken line. `key` names the line, `play` this very telling of it: remember `play`, not the text or the key. */
export interface SpokenLine {
  key?: string | null;
  play?: string | null;
  cues?: StageCue[];
  /** B5.4, screens of this computer in a game with a set of sounds: how loud the recording is and what sounds with the line */
  say?: SoundSay;
  sounds?: LineSound[];
  /** GM only: the author's address of the line */
  ref?: string | null;
}

/** A check that waits for real dice. `private`: a secret answer's one — everybody else learns only whose dice are awaited. */
export interface Pending { check: string; hero: string; private?: boolean; kind?: string; stat?: string; target?: number; modifier?: number; dice?: string; subject_name?: string | null }
/** The same check for the screen that throws. The shared computer that plays a hero whose phone is gone gets of a secret
 * one only how many dice and of which kind: neither the number to reach nor the bonus. */
export interface MyPending { check: string; kind?: string; stat?: string; target?: number; modifier?: number; dice_count: number; dice_sides: number
  /** all ones fail whatever the sum: said beside the dice a player throws by hand (an older server sends none) */
  ones_fail?: boolean }

/** public/hero: {kind,id,awaiting,text?,text_id?,by?,to_scene_name?}; gm: the full pause incl. `data`. */
export interface PauseView extends SpokenLine {
  kind: string;
  id: string;
  awaiting: string[];
  /** transition: the proposal (tr-N) an answer must name (audit-2 P2) */
  proposal?: string | null;
  text?: string;
  text_id?: string | null;
  /** narrative: the prepared voice-over (media asset id), if the campaign has one for this point */
  audio?: string | null;
  by?: string | null;
  to_scene_name?: string | null;
  data?: Record<string, unknown>;
}

/** F07: the server's verdict on reviving a fallen hero. */
export interface ReviveState {
  available: boolean;
  /** false: never possible in this game (permadeath, a solo party with no ally) */
  possible?: boolean;
  /** alive | permadeath | game_over | no_revives_left | no_ally | not_here | revive_unavailable | null */
  reason: string | null;
  attempts_left: number;
}

export interface ExitView {
  transition: string;
  point: string;
  x: number | null;
  y: number | null;
  to_scene_name: string | null;
  condition_met: boolean;
  /** per hero of this device: whether the exit's condition holds for that hero (fallback: condition_met) */
  condition_met_by?: Record<string, boolean>;
  /** F20: living heroes of the party this exit lets through (who to hand the turn to; no item is named) */
  can_pass?: string[];
  to_scene?: string;
  /** D37: living heroes standing at / away from this exit (every one must be near and agree) */
  party_near?: string[];
  party_far?: string[];
}

/** `view.names[ref]`: the name, the pack icon (if the pack has it) and what kind of thing it is (for own pictograms). */
export interface NameEntry { name: string; icon?: string | null; flavor?: string; kind?: string; subtype?: string; slot?: string; category?: string }

export interface QuestView {
  id: string;
  status?: string;
  secret?: boolean;
  optional?: boolean;
  name?: string;
  title?: string;
  description?: string;
  /** U08: where to look next (active quests), what the completion changed (done quests) — the author's words */
  hint?: string;
  done_text?: string;
  /** F01 (GM view): whether the GM may fail this quest now, and why not (failing it would leave no reachable ending) */
  gm_fail?: { allowed: boolean; reason: string | null; /** E1: the search stopped before an answer */ undecided?: boolean } | null;
  /** F01 (hero and GM view): whether the quest may be abandoned (no abandon button in this UI yet) */
  abandon?: { allowed: boolean; reason: string | null; undecided?: boolean } | null;
  progress?: unknown;
  count?: number;
  hero?: string;
  /** E3: a «deliver» goal, for every hero of this device: whether the thing can be handed over right here. */
  deliver_by?: Record<string, { allowed: boolean; reason: string | null }>;
  /** D38: the goal from the pinned definition (target by name, real progress). */
  goal?: { type: string; target: string | null; count: number; done: number | null; instruction: string | null };
}

/** `batch` (this client only, useGame): the delivery the entry came with — what one answer of the server told together */
/** `narrate` lines carry a SpokenLine in `data`; `cue` is a moment without words: {key, play, cues}, live only. */
export interface LogEntry { seq: number; kind: string; audience?: string; data: Record<string, unknown>; batch?: number }
/** D23: a saved chronicle line — kept with the playthrough, filtered per viewer by the server. */
export interface ChronicleEntry extends LogEntry { round: number; scene: string | null }

/** U07: why something is closed, from the server's rules (never guessed by the client). */
export interface UnmetReason { code: string; item?: string | null; stat?: string; value?: number; quest?: string | null }
export interface DialogueOptionView { id: string; text: string; available?: boolean; risky?: boolean; secret?: boolean; done?: boolean; tried?: boolean;
  stat?: string; difficulty?: string; reason?: UnmetReason | null;
  /** U1: the server's own answer «go on here»: back to what else this hero can do in the same window */
  more?: boolean }
/** world.dialogue (app.game.world_systems.world_view_fragments). */
export interface DialogueView extends SpokenLine {
  session: string;
  step: string | number;
  npc: string;
  hero: string;
  private: boolean;
  awaiting_check: boolean;
  speaker?: string | null;
  text?: string | null;
  /** U10: the NPC line's voice-over (games without a GM, on the computer) */
  audio?: string | null;
  /** the talk came back to a line already told: it is shown, but neither spoken nor played again */
  again?: boolean;
  /** what only the speaking hero understands of this line: sent to that player's own screen, never spoken aloud */
  aside?: string;
  /** U1: the turn is spent and something here is still open — for the next opportunity */
  later?: boolean;
  /** a question to the whole party: `options` are then the list of this screen's first hero (none on a shared screen) */
  party?: PartyQuestionView;
  /** an event spoke to the party by itself: this is answered, not closed */
  forced?: boolean;
  /** the speaking hero's own word: only who plays that hero answers it, not the GM for a player with a phone */
  own?: boolean;
  options: DialogueOptionView[];
}

/** One question for everybody. `any`: whoever answers first answers for all. `vote`: one voice each, and nobody sees
 * what the others chose until it is decided. */
export interface PartyQuestionView {
  mode: 'any' | 'vote';
  heroes: string[];
  voted: string[];
  /** the heroes this screen answers for, each with its own list; `vote` is the voice given on the hero's own phone. The
   * computer of the party is everybody's screen: a hero who has answered there has no seat any more */
  seats: { hero: string; options: DialogueOptionView[]; vote: string | null }[];
  /** the computer goes on without these heroes; until it is decided their phones may still answer */
  left_out?: string[];
  /** the computer only: these are awaited and their phones are not connected */
  offline?: string[];
  /** the voices parted equally: these heroes throw the dice */
  dispute?: string[];
}

export interface NarrativeView extends SpokenLine { point: string; text_id?: string | null; text: string; audio?: string | null; awaiting: string[] }

/** hero view: own challenges only; gm view: full records. */
export interface ChallengeView {
  id: string;
  instruction: string;
  status: string;
  performer: string;
  role?: 'performer' | 'judge';
  can_vote?: boolean;
  judges?: string[];
  votes?: Record<string, boolean>;
  self_confirm?: boolean;
}

/** A training fight of the heroes: whose bout is going on (`fighters` in the order of their turns), and with whom
 * (`foe` — the trainer; none when two heroes fight each other). Nobody dies in it. */
export interface SparView { fighters: string[]; foe: string | null; bout: number; bouts: number }

export interface WorldView {
  spar?: SparView | null;
  narrative: NarrativeView | null;
  dialogue: DialogueView | null;
  challenges: ChallengeView[];
  event_pools?: Record<string, { order: string[]; cursor: number; cycle: number; used: string[]; exhausted: boolean }>;
}

/** public_view (+ hero_view / gm_view extras). */
/** The heroes this computer plays in a party with phones (their phones are gone): what `hero_view` tells about them, without
 * anything only their player knew — everybody looks at this screen. */
export interface HandView {
  mine: NonNullable<GameView['mine']>;
  names: NonNullable<GameView['names']>;
  exits: GameView['exits'];
  legal_moves_by_hero: Record<string, [number, number][]>;
  actions_by_hero: Record<string, HeroActions>;
  abilities_by_hero: Record<string, AbilityOption[]>;
  /** a talk one of them held in private: not shown, it can only be ended */
  private_talk?: { session: string; hero: string };
  /** a secret answer of one of them still waits for its real dice: only how many to throw and of which kind */
  my_pending?: MyPending;
}

export interface GameView {
  hand?: HandView;
  /** B5.4: what is heard where the party stands; only for the screens of this computer, in a game with a set of sounds */
  sound?: SoundView;
  /** D19/D22: this computer's shared display settings (Settings → Game), the same for every screen and phone. */
  display?: { show_moves: boolean; projector_correction: boolean; grid_contrast?: number; figure_highlight_s?: number; event_hide_grid?: boolean; projector_text?: boolean; projector_text_mode?: 'auto' | 'hide' | 'top' | 'bottom'; projector_text_size?: number; projector_text_back?: number; dice_look?: 'bone' | 'wood' | 'magic'; language?: 'ru' | 'en' };
  /** D2: the physical table (lobby figures, the current entry onto the map, placement repeat / ready) — public. */
  table?: { figures: 'virtual' | 'physical'; entry: string; place_seq: number; ready: boolean; voice?: 'voice' | 'text' };
  format: number;
  id: string;
  mode: 'gm' | 'no_gm' | 'solo' | 'test';
  dice_mode: 'digital' | 'physical';
  death_mode: 'permadeath' | 'lenient';
  started: boolean;
  outcome: 'victory' | 'defeat' | 'neutral' | null;
  combat: boolean;
  enemy_control: 'auto' | 'manual';
  round: number;
  /** acted: a meaningful check was made, the turn is ending; end_blocked: why "end turn" is refused now (P5/P6). */
  turn: { side: 'heroes' | 'enemies'; active: string | null; movement_left: number | null; acted?: boolean;
    end_blocked?: 'over' | 'not_your_turn' | 'paused' | 'check_pending' | 'dialogue_active' | 'turn_ending' | null;
    /** U18: the fixed order of this combat round (living heroes, then the engaged enemies this viewer can see) */
    order?: { id: string; side: 'hero' | 'enemy' }[] };
  pause: PauseView | null;
  pending: Pending | null;
  scene: SceneView | null;
  heroes: CharView[];
  enemies: CharView[];
  npcs: CharView[];
  objects: ObjView[];
  quests: QuestView[];
  logs: LogEntry[];
  /** D23: the persistent game chronicle (reload-safe), already filtered for this viewer */
  chronicle?: ChronicleEntry[];
  exits?: ExitView[];
  world?: WorldView | null;
  /** definition ref -> {name, icon media id} for every ref the view itself carries */
  names?: Record<string, NameEntry>;
  // hero_view
  viewer?: string;
  me?: MeView;
  legal_moves?: [number, number][];
  my_pending?: MyPending | null;
  legal_moves_by_hero?: Record<string, [number, number][]>;
  /** D17: the server's action set for each hero this device controls (hero view) or every hero (GM view). */
  actions_by_hero?: Record<string, HeroActions>;
  abilities_by_hero?: Record<string, AbilityOption[]>;
  // several heroes on one device (solo with 2+ heroes): own blocks without legal moves
  mine?: Record<string, MeView>;
  // gm_view
  enemy_control_requested?: 'auto' | 'manual' | null;
  state?: Record<string, unknown>;
  // GM remote phone (app/play/hub.py remote_block)
  remote?: {
    events: { id: string; name: string; category?: string }[];
    /** D3/C-FTS-03: a prepared trigger of the current scene and what it does, in names (app/play/hub.py _trigger_info) */
    triggers: { id: string; source?: string; once?: boolean; used?: boolean; object?: string | null;
      ops?: { op: string; name?: string | null; text?: string | null; area?: string }[] }[];
    pause: { kind: string; id: string; awaiting: string[]; proposal?: string | null; data?: Record<string, unknown> } | null;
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

export interface StateResponse extends PlaythroughInfo {
  state: GameView | null;
  state_unavailable?: string;
  /** S1: only for a closed game — is there a save to continue it from */
  has_save?: boolean;
}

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

export interface AbilityOption {
  id: string;
  context: 'combat' | 'exploration' | 'any' | 'passive';
  target: string;
  range: number;
  cooldown: number;
  cooldown_turns: number;
  usable: boolean;
  reason: string | null;
  /** an attack or a check: it ends the turn whatever the result */
  ends_turn?: boolean;
  /** U10: the attack's own correction of the roll, on top of the hero's stat (attacks only) */
  accuracy?: number;
}

export interface ActAvail { available: boolean; reason: string | null }
export interface TakeOption extends ActAvail { item: string; count: number }
/** Where to go for a too-far target (server-chosen legal moves): `approach` — from there it is in reach this turn;
 *  `toward` — out of reach this turn, the step with the shortest remaining walk to it. */
export interface Reach { approach?: [number, number]; toward?: [number, number] }
export interface CharAction extends ActAvail, Reach { type: 'attack' | 'unarmed' | 'talk' | 'revive'; weapon?: string; range?: number; accuracy?: number
  /** revive: the check its one attempt depends on */
  check?: { stat: string; difficulty: string } }
export interface HeroActions {
  hero: string;
  blocked: string | null;
  objects: Record<string, { interactions: ObjAction[]; take: TakeOption[] } & Reach>;
  characters: Record<string, CharAction[]>;
  /** exits the hero sees but stands away from (travel happens from the exit area) */
  exits: Record<string, Reach>;
  /** U9: every ability aimed at an enemy, judged against each enemy in sight (an older server sends none) */
  abilities?: Record<string, Record<string, ActAvail & Reach>>;
}

export interface ItemAction extends ActAvail { type: 'equip' | 'use'; slot?: string; replaces?: string | null; changes?: Record<string, number>; target?: string; range?: number; heals?: boolean; /** a help for one's own side: whom it would do nothing for now, and why */ idle?: Record<string, string> }
export interface ItemOptions {
  carried: { item: string; count: number; kind: string | null; actions: ItemAction[] }[];
  equipped: ({ slot: string; item: string; changes: Record<string, number> } & ActAvail)[];
}
