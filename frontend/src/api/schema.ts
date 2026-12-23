/**
 * Form descriptors for every definition kind, derived by hand from backend/app/game/catalog.py.
 * The creation card walks the steps in order and shows only the fields of the current step;
 * the edit card shows every applicable field at once. Bounds mirror the Pydantic Field limits
 * so the inputs refuse obviously wrong values early; the server stays the validator.
 * Mechanics come only from these typed fields: names, tags and sets never create mechanics.
 */
import {
  BEHAVIOUR_PROFILES, DIFFICULTIES, INTERACTION_ACTIONS, OBJECTIVE_TYPES, POLARITIES, SCENE_ROLES, STATS, TARGETS, TRIGGER_SOURCES,
  type Definition, type Kind,
} from './types';

export const STEPS = ['type', 'mechanics', 'balance', 'describe', 'states', 'links', 'review'] as const;
export type Step = (typeof STEPS)[number];

/** Closed value lists used by enum fields; labels are `enum.<list>.<value>` in the i18n catalogs. */
export const ENUMS = {
  stat: STATS,
  difficulty: DIFFICULTIES,
  target: TARGETS,
  polarity: POLARITIES,
  effect_mode: ['instant', 'modifier', 'periodic', 'control'],
  control: ['none', 'stun', 'root', 'silence'],
  weapon_category: ['melee', 'ranged', 'magic'],
  npc_role: ['villager', 'guard', 'traveler', 'quest_giver', 'sage', 'companion', 'story'],
  enemy_role: ['minion', 'brute', 'skirmisher', 'archer', 'caster', 'support', 'elite', 'boss'],
  gear_slot: ['armor', 'shield', 'accessory'],
  object_subtype: ['container', 'door', 'obstacle', 'mechanism', 'trap', 'transition', 'story_object', 'environment', 'key'],
  event_category: ['positive', 'negative', 'neutral', 'story'],
  event_scope: ['global', 'local', 'any'],
  quest_activation: ['initial', 'trigger'],
  group_purpose: ['open', 'fill', 'encounter', 'event_pool', 'dialogue_pool', 'reward', 'quest_target', 'loot', 'tool'],
  behaviour_profile: BEHAVIOUR_PROFILES,
  interaction_action: INTERACTION_ACTIONS,
  objective_type: OBJECTIVE_TYPES,
  def_status: ['supported', 'research_candidate', 'needs_mechanic', 'invalid'],
  scene_role: SCENE_ROLES,
  trigger_source: TRIGGER_SOURCES,
} as const;
export type EnumName = keyof typeof ENUMS;

/** Enemy subtypes offered as choices (the contract allows any `^[a-z_]{1,32}$`). */
export const ENEMY_SUBTYPES = ['skeleton', 'goblin', 'orc', 'undead', 'beast', 'bandit', 'mage', 'spider', 'cultist', 'construct'];

export type FieldSpec = { name: string; step: Step } & (
  | { k: 'text'; max: number; multiline?: boolean; pattern?: string; suggestions?: string[] }
  | { k: 'int'; min: number; max: number }
  | { k: 'float'; min: number; max: number; stepBy?: number }
  | { k: 'bool' }
  | { k: 'enum'; list: EnumName; optional?: boolean }
  | { k: 'enumList'; list: EnumName }
  | { k: 'ref'; kinds: Kind[]; purpose?: string; optional?: boolean }
  | { k: 'refList'; kinds: Kind[]; purpose?: string }
  | { k: 'stats'; min: number; max: number; all?: boolean }
  | { k: 'ops' }
  | { k: 'check'; optional: boolean }
  | { k: 'attack'; optional: boolean }
  | { k: 'body'; optional: boolean }
  | { k: 'behaviour' }
  | { k: 'interactions' }
  | { k: 'states' }
  | { k: 'effect' }
  | { k: 'dialogue' }
  | { k: 'members' }
  | { k: 'objective' }
  | { k: 'strList'; max?: number }
  | { k: 'query' }
  | { k: 'media' }
);

const ITEM_KINDS: Kind[] = ['weapon', 'gear', 'consumable', 'tool', 'item', 'world_object'];

const COMMON_DESCRIBE: FieldSpec[] = [
  { name: 'name', step: 'describe', k: 'text', max: 80 },
  { name: 'flavor', step: 'describe', k: 'text', max: 400, multiline: true },
  { name: 'description', step: 'describe', k: 'text', max: 2000, multiline: true },
  { name: 'media', step: 'describe', k: 'media' },
];
const COMMON_LINKS: FieldSpec[] = [
  { name: 'tags', step: 'links', k: 'strList', max: 16 },
  { name: 'sets', step: 'links', k: 'strList', max: 16 },
  { name: 'setting', step: 'links', k: 'text', max: 32, pattern: '^[a-z0-9_\\-]{1,32}$' },
  { name: 'status', step: 'links', k: 'enum', list: 'def_status' },
];

const KIND_FIELDS: Record<Kind, FieldSpec[]> = {
  class: [
    { name: 'stat_mods', step: 'mechanics', k: 'stats', min: -5, max: 5 },
    { name: 'hp_bonus', step: 'mechanics', k: 'int', min: -5, max: 10 },
    { name: 'weapon_categories', step: 'mechanics', k: 'enumList', list: 'weapon_category' },
    { name: 'abilities', step: 'mechanics', k: 'refList', kinds: ['ability'] },
    { name: 'starting_items', step: 'mechanics', k: 'refList', kinds: ITEM_KINDS },
  ],
  hero_template: [
    { name: 'class_id', step: 'type', k: 'ref', kinds: ['class'] },
    { name: 'base_stats', step: 'mechanics', k: 'stats', min: -3, max: 20, all: true },
    { name: 'items', step: 'mechanics', k: 'refList', kinds: ITEM_KINDS },
    { name: 'equipped', step: 'mechanics', k: 'refList', kinds: ['weapon', 'gear'] },
  ],
  npc: [
    { name: 'role', step: 'type', k: 'enum', list: 'npc_role' },
    { name: 'body', step: 'mechanics', k: 'body', optional: true },
    { name: 'dialogues', step: 'states', k: 'refList', kinds: ['dialogue'] },
    { name: 'campaign_bound', step: 'links', k: 'bool' },
  ],
  enemy: [
    { name: 'subtype', step: 'type', k: 'text', max: 32, pattern: '^[a-z_]{1,32}$', suggestions: ENEMY_SUBTYPES },
    { name: 'role', step: 'type', k: 'enum', list: 'enemy_role' },
    { name: 'body', step: 'mechanics', k: 'body', optional: false },
    { name: 'behaviour', step: 'mechanics', k: 'behaviour' },
    { name: 'loot_group', step: 'links', k: 'ref', kinds: ['group'], purpose: 'loot', optional: true },
    { name: 'campaign_bound', step: 'links', k: 'bool' },
  ],
  weapon: [
    { name: 'category', step: 'type', k: 'enum', list: 'weapon_category' },
    { name: 'attack', step: 'mechanics', k: 'attack', optional: false },
    { name: 'two_handed', step: 'mechanics', k: 'bool' },
    { name: 'movement_mod', step: 'mechanics', k: 'int', min: -3, max: 0 },
  ],
  gear: [
    { name: 'slot', step: 'type', k: 'enum', list: 'gear_slot' },
    { name: 'defense', step: 'mechanics', k: 'int', min: -3, max: 6 },
    { name: 'stat_mods', step: 'mechanics', k: 'stats', min: -5, max: 5 },
    { name: 'movement_mod', step: 'mechanics', k: 'int', min: -3, max: 2 },
    { name: 'resist', step: 'mechanics', k: 'strList' },
  ],
  consumable: [
    { name: 'target', step: 'type', k: 'enum', list: 'target' },
    { name: 'range', step: 'mechanics', k: 'int', min: 0, max: 8 },
    { name: 'ops', step: 'mechanics', k: 'ops' },
    { name: 'attack', step: 'mechanics', k: 'attack', optional: true },
    { name: 'risk_check', step: 'mechanics', k: 'check', optional: true },
    { name: 'risk', step: 'mechanics', k: 'ops' },
  ],
  tool: [
    { name: 'bonus', step: 'mechanics', k: 'int', min: 0, max: 3 },
    { name: 'consumed_on_use', step: 'mechanics', k: 'bool' },
  ],
  item: [
    { name: 'material', step: 'describe', k: 'text', max: 40 },
  ],
  world_object: [
    { name: 'subtype', step: 'type', k: 'enum', list: 'object_subtype' },
    { name: 'portable', step: 'type', k: 'bool' },
    { name: 'fill_group', step: 'mechanics', k: 'ref', kinds: ['group'], purpose: 'fill', optional: true },
    { name: 'fill_count', step: 'mechanics', k: 'int', min: 0, max: 10 },
    { name: 'trap', step: 'mechanics', k: 'ops' },
    { name: 'trap_detect', step: 'mechanics', k: 'check', optional: true },
    { name: 'states', step: 'states', k: 'states' },
    { name: 'interactions', step: 'states', k: 'interactions' },
    { name: 'campaign_bound', step: 'links', k: 'bool' },
  ],
  effect: [
    { name: 'effect', step: 'mechanics', k: 'effect' },
  ],
  ability: [
    { name: 'target', step: 'type', k: 'enum', list: 'target' },
    { name: 'passive', step: 'type', k: 'bool' },
    { name: 'range', step: 'mechanics', k: 'int', min: 0, max: 12 },
    { name: 'attack', step: 'mechanics', k: 'attack', optional: true },
    { name: 'check', step: 'mechanics', k: 'check', optional: true },
    { name: 'ops', step: 'mechanics', k: 'ops' },
    { name: 'cooldown_turns', step: 'mechanics', k: 'int', min: 0, max: 10 },
  ],
  event: [
    { name: 'category', step: 'type', k: 'enum', list: 'event_category' },
    { name: 'scope', step: 'type', k: 'enum', list: 'event_scope' },
    { name: 'ops', step: 'mechanics', k: 'ops' },
    { name: 'impact', step: 'mechanics', k: 'float', min: 0, max: 10, stepBy: 0.1 },
    { name: 'repeatable', step: 'mechanics', k: 'bool' },
    { name: 'contexts', step: 'links', k: 'strList' },
  ],
  encounter: [
    { name: 'members', step: 'mechanics', k: 'members' },
    { name: 'difficulty', step: 'mechanics', k: 'enum', list: 'difficulty' },
    { name: 'min_cells', step: 'mechanics', k: 'int', min: 1, max: 400 },
    { name: 'reward_group', step: 'links', k: 'ref', kinds: ['group'], purpose: 'reward', optional: true },
  ],
  quest: [
    { name: 'activation', step: 'type', k: 'enum', list: 'quest_activation' },
    { name: 'secret', step: 'type', k: 'bool' },
    { name: 'optional', step: 'type', k: 'bool' },
    { name: 'objective', step: 'mechanics', k: 'objective' },
    { name: 'rewards', step: 'mechanics', k: 'ops' },
  ],
  dialogue: [
    { name: 'universal', step: 'type', k: 'bool' },
    { name: 'nodes', step: 'states', k: 'dialogue' },
  ],
  group: [
    { name: 'purpose', step: 'type', k: 'enum', list: 'group_purpose' },
    { name: 'members', step: 'mechanics', k: 'refList', kinds: [] },
    { name: 'query', step: 'mechanics', k: 'query' },
  ],
};

/** Kinds whose numbers the autobalance service can assess (when the endpoint exists). */
/** Kinds the server's autobalance supports (app.game.autobalance.SUPPORTED_KINDS). */
export const BALANCED_KINDS: Kind[] = ['enemy', 'weapon', 'gear', 'consumable', 'event', 'effect'];

export function fieldsOf(kind: Kind): FieldSpec[] {
  return [...KIND_FIELDS[kind], ...COMMON_DESCRIBE, ...COMMON_LINKS];
}

/** Steps that have something to show for this kind (balance only when it can apply). */
export function stepsOf(kind: Kind, autobalance: boolean): Step[] {
  const f = fieldsOf(kind);
  return STEPS.filter((s) => s === 'review' || (s === 'balance' ? autobalance && BALANCED_KINDS.includes(kind) : f.some((x) => x.step === s)));
}

/** The subtype/role that drives name suggestions and list filters. */
export function subtypeOf(d: Pick<Definition, 'kind'> & Record<string, unknown>): string | undefined {
  for (const k of ['subtype', 'role', 'category', 'slot', 'purpose', 'target'] as const) {
    if (typeof d[k] === 'string' && d[k]) return d[k] as string;
  }
  return undefined;
}

const allStats = (v: number) => Object.fromEntries(STATS.map((s) => [s, v]));

/** A minimal object that satisfies the required fields of the kind (the author completes it). */
export function blankDefinition(kind: Kind, attackName: string): Definition {
  const base = { id: '', kind, name: '', description: '', tags: [], sets: [], media: {}, status: 'supported' } as Definition;
  const attack = { name: attackName, stat: 'strength', range: 1, damage: 2, accuracy: 0, on_hit: [] };
  switch (kind) {
    case 'class': return { ...base, stat_mods: {}, abilities: [], weapon_categories: ['melee', 'ranged', 'magic'], starting_items: [], hp_bonus: 0 };
    case 'hero_template': return { ...base, class_id: '', base_stats: allStats(1), items: [], equipped: [] };
    case 'npc': return { ...base, role: 'villager', body: null, dialogues: [], campaign_bound: false };
    case 'enemy': return { ...base, subtype: 'skeleton', role: 'minion', body: { stats: allStats(1), hp: null, attacks: [attack], abilities: [] },
      behaviour: { profile: 'aggressive', weights: { attack: 1, advance: 1 } }, loot_group: null, campaign_bound: false };
    case 'weapon': return { ...base, category: 'melee', attack, two_handed: false, movement_mod: 0 };
    case 'gear': return { ...base, slot: 'armor', defense: 1, stat_mods: {}, movement_mod: 0, resist: [] };
    case 'consumable': return { ...base, target: 'self', range: 0, ops: [{ op: 'heal', amount: 3, target: 'self' }], attack: null, risk: [], risk_check: null };
    case 'tool': return { ...base, bonus: 1, consumed_on_use: false };
    case 'item': return { ...base, material: '' };
    case 'world_object': return { ...base, subtype: 'container', portable: false, states: ['default'], initial_state: 'default', blocks_movement: {},
      interactions: [], fill_group: null, fill_count: 0, trap: [], trap_detect: null, campaign_bound: false };
    case 'effect': return { ...base, effect: { canonical: '', polarity: 'debuff', mode: 'instant', potency: 1, duration_turns: 0, damage: 0, heal: 0,
      stat_mods: {}, defense_mod: 0, movement_mod: 0, damage_mod: 0, control: 'none', exit_check: null, cleanses: [] } };
    case 'ability': return { ...base, target: 'enemy', range: 1, attack: null, check: null, ops: [], cooldown_turns: 0, passive: false };
    case 'event': return { ...base, category: 'neutral', scope: 'any', impact: 1, ops: [], repeatable: false, contexts: [] };
    case 'encounter': return { ...base, members: [], difficulty: 'normal', min_cells: 9, reward_group: null };
    case 'quest': return { ...base, activation: 'trigger', objective: { type: 'visit', count: 1, instruction: '' }, rewards: [], secret: false, optional: true };
    case 'dialogue': return { ...base, universal: true, start: 'start', nodes: [{ id: 'start', speaker: '', text: '', options: [] }] };
    case 'group': return { ...base, purpose: 'open', members: [], query: null, combine: 'any' };
  }
}

/** Fields of an op by its name: which inputs the op editor shows. */
export const OP_FIELDS: Record<string, { name: string; k: 'int' | 'target' | 'ref' | 'text' | 'bool' | 'choice' | 'area'; kinds?: Kind[]; purpose?: string; optional?: boolean; min?: number; max?: number; choices?: readonly string[] }[]> = {
  damage: [{ name: 'amount', k: 'int', min: 0, max: 50 }, { name: 'target', k: 'target' }],
  heal: [{ name: 'amount', k: 'int', min: 0, max: 50 }, { name: 'target', k: 'target' }],
  apply_effect: [{ name: 'effect', k: 'ref', kinds: ['effect'] }, { name: 'target', k: 'target' }],
  remove_effect: [{ name: 'canonical', k: 'text' }, { name: 'target', k: 'target' }],
  give_item: [{ name: 'item', k: 'ref', kinds: ITEM_KINDS, optional: true }, { name: 'group', k: 'ref', kinds: ['group'], optional: true }, { name: 'count', k: 'int', min: 1, max: 20 }],
  remove_item: [{ name: 'item', k: 'ref', kinds: ITEM_KINDS }, { name: 'count', k: 'int', min: 1, max: 20 }, { name: 'from', k: 'choice', choices: ['actor', 'party'] }],
  spawn_encounter: [{ name: 'encounter', k: 'ref', kinds: ['encounter'] }],
  set_flag: [{ name: 'flag', k: 'text' }, { name: 'value', k: 'bool' }],
  start_quest: [{ name: 'quest', k: 'ref', kinds: ['quest'] }],
  narrate: [{ name: 'text_id', k: 'text' }],
  reveal_area: [{ name: 'area', k: 'area' }],
  atmosphere: [{ name: 'asset', k: 'text' }],
  npc_state: [{ name: 'npc', k: 'text' }, { name: 'state', k: 'choice', choices: ['silent', 'gone', 'active'] }, { name: 'scene', k: 'text', optional: true }],
  end_turn: [],
};

export function blankOp(op: string): Record<string, unknown> {
  switch (op) {
    case 'damage': return { op, amount: 1, target: 'enemy' };
    case 'heal': return { op, amount: 1, target: 'self' };
    case 'apply_effect': return { op, effect: '', target: 'enemy' };
    case 'remove_effect': return { op, canonical: '', target: 'self' };
    case 'give_item': return { op, item: null, group: null, count: 1 };
    case 'remove_item': return { op, item: '', count: 1, from: 'actor' };
    case 'set_flag': return { op, flag: '', value: true };
    case 'spawn_encounter': return { op, encounter: '' };
    case 'start_quest': return { op, quest: '' };
    case 'narrate': return { op, text_id: '' };
    case 'reveal_area': return { op, area: '' };
    case 'atmosphere': return { op, asset: '' };
    case 'npc_state': return { op, npc: '', state: 'silent' };
    default: return { op };
  }
}
