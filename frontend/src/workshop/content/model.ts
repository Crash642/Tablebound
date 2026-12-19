/**
 * Shared draft helpers of the content constructor and the edit card: the creation body of a consciously chosen
 * type (no preset role / subtype / category reaches the screen as a choice the author did not make), the
 * uniqueness key of a name (the same normalisation as backend catalog.normalize_name), small record helpers.
 */
import { blankDefinition } from '../../api/schema';
import type { Definition, Kind } from '../../api/types';
import type { TypeDef } from './taxonomy';

export type Rec = Record<string, unknown>;

export function deepEqual(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (a == null || b == null) return (a ?? null) === (b ?? null);
  if (typeof a !== 'object' || typeof b !== 'object') return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const ka = Object.keys(a as Rec), kb = Object.keys(b as Rec);
  if (ka.length !== kb.length) return false;
  return ka.every((k) => deepEqual((a as Rec)[k], (b as Rec)[k]));
}

/** backend catalog.normalize_name: NFKC, casefold, ё→е, one kind of dash, collapsed whitespace. */
export function normName(name: string): string {
  let s = name.normalize('NFKC').toLocaleLowerCase().replaceAll('ё', 'е');
  for (const ch of '‐‑‒–—―−') s = s.replaceAll(ch, '-');
  return s.split(/\s+/).filter(Boolean).join(' ').replaceAll(' -', '-').replaceAll('- ', '-');
}

/** Read / write a nested value (`effect.damage`, `body.stats`). */
export function getPath(d: Rec, path: string): unknown {
  return path.split('.').reduce<unknown>((x, k) => (x && typeof x === 'object' ? (x as Rec)[k] : undefined), d);
}
export function setPath(d: Rec, path: string, v: unknown): Rec {
  const [head, ...rest] = path.split('.');
  if (!rest.length) {
    const out = { ...d };
    if (v === undefined) delete out[head];
    else out[head] = v;
    return out;
  }
  return { ...d, [head]: setPath(((d[head] as Rec | null | undefined) ?? {}), rest.join('.'), v) };
}

/**
 * Fields a type step must NOT preset: each is a conscious choice on the «Особенности» step (the card stays
 * unselected and «Далее» waits for it). blankDefinition() fills them for the API contract; they are cleared here.
 */
const UNCHOSEN: Partial<Record<Kind, string[]>> = {
  enemy: ['subtype', 'role'],
  npc: ['role'],
  weapon: ['category'],
  gear: ['slot'],
  consumable: ['target'],
  ability: ['target', 'passive'],
  hero_template: ['class_id'],
  event: ['scope'],
  encounter: ['difficulty'],
  quest: ['activation', 'optional'],
  dialogue: ['universal'],
  group: ['purpose'],
};

/** The draft of a new definition of a consciously chosen type: the kind's contract minus every unchosen choice. */
export function makeBody(type: TypeDef, attackName: string): Definition {
  const d = { ...blankDefinition(type.kind, attackName), flavor: '' } as Rec;
  for (const f of UNCHOSEN[type.kind] ?? []) delete d[f];
  const p = type.preset;
  if (type.kind === 'world_object') {
    d.subtype = p.subtype;
    if (p.subtype === 'key' || p.subtype === 'story_object') delete d.portable;   // carried or not: a choice
  }
  if (type.kind === 'effect') {
    const mode = String(p.effect_mode);
    d.effect = { ...(d.effect as Rec), mode, polarity: '', duration_turns: mode === 'instant' ? 0 : 1, control: mode === 'control' ? '' : 'none' };
  }
  if (type.kind === 'event') d.category = p.category;
  if (type.kind === 'quest') {
    if (p.secret) d.secret = true;
    if (p.objective_type) d.objective = { type: p.objective_type, count: 1, instruction: '' };
  }
  return d as unknown as Definition;
}

/** The library contract wants an id and a version; a draft has neither until it is saved. */
export function forValidation(d: Definition, id: string): Definition {
  return { ...d, id: d.id || id };
}
