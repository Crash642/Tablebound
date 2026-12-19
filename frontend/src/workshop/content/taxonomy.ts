/**
 * The Workshop's catalogue taxonomy (D4 v3): seven categories, each with the TYPES an author picks on cards.
 * A type is a human choice («Контейнер», «Противник») that maps onto one rules-v2 kind plus a preset of fields
 * (e.g. world_object + subtype=container). Labels: `d4.cat.<id>`, `d4.type.<id>` (name), `d4.type.<id>.what`
 * (what it means in play) in the Workshop catalogs — never an internal id on screen.
 * Groups (open / fill / loot / encounter pools) are listed under «Объекты мира» as «Группа связей»: they are
 * not a game object themselves, but chests, doors and random filling are where an author meets them.
 * Narration has no library kind: story points are written on the scene map (see the campaign workspace).
 */
import type { Kind } from '../../api/types';

export interface TypeDef {
  id: string;
  kind: Kind;
  /** fields set on a new definition of this type (the author chose the type consciously; nothing else is preset) */
  preset: Record<string, unknown>;
  glyph: string;
  /** how a stored definition is recognised as this type */
  match?: (d: Record<string, unknown>) => boolean;
}

export interface CategoryDef { id: CategoryId; icon: string; types: TypeDef[] }
export type CategoryId = 'items' | 'characters' | 'world' | 'abilities' | 'events' | 'quests' | 'dialogue';

const obj = (id: string, subtype: string, glyph: string): TypeDef => ({
  id, kind: 'world_object', glyph, preset: { subtype }, match: (d) => d.subtype === subtype,
});
const effect = (id: string, mode: string, glyph: string): TypeDef => ({
  id, kind: 'effect', glyph, preset: { effect_mode: mode },
  match: (d) => ((d.effect as Record<string, unknown> | undefined)?.mode ?? 'instant') === mode,
});
const event = (id: string, category: string, glyph: string): TypeDef => ({
  id, kind: 'event', glyph, preset: { category }, match: (d) => d.category === category,
});

export const CATEGORIES: CategoryDef[] = [
  { id: 'items', icon: '⚔', types: [
    { id: 'weapon', kind: 'weapon', glyph: '⚔', preset: {} },
    { id: 'gear', kind: 'gear', glyph: '⛨', preset: {} },
    { id: 'consumable', kind: 'consumable', glyph: '⚗', preset: {} },
    { id: 'tool', kind: 'tool', glyph: '⚒', preset: {} },
    { id: 'item', kind: 'item', glyph: '◆', preset: {} },
  ] },
  { id: 'characters', icon: '♙', types: [
    { id: 'class', kind: 'class', glyph: '♜', preset: {} },
    { id: 'hero_template', kind: 'hero_template', glyph: '♙', preset: {} },
    { id: 'npc', kind: 'npc', glyph: '♟', preset: {} },
    { id: 'enemy', kind: 'enemy', glyph: '☠', preset: {} },
  ] },
  { id: 'world', icon: '▣', types: [
    obj('container', 'container', '▣'),
    obj('door', 'door', '▥'),
    obj('obstacle', 'obstacle', '▦'),
    obj('mechanism', 'mechanism', '⚙'),
    obj('trap', 'trap', '△'),
    obj('transition', 'transition', '⇥'),
    obj('key', 'key', '⚿'),
    obj('story_object', 'story_object', '✉'),
    obj('environment', 'environment', '♧'),
    { id: 'group', kind: 'group', glyph: '⧉', preset: {} },
  ] },
  { id: 'abilities', icon: '✦', types: [
    { id: 'ability', kind: 'ability', glyph: '✦', preset: {} },
    effect('effect_instant', 'instant', '✚'),
    effect('effect_modifier', 'modifier', '◈'),
    effect('effect_periodic', 'periodic', '✧'),
    effect('effect_control', 'control', '⊘'),
  ] },
  { id: 'events', icon: '✧', types: [
    event('event_positive', 'positive', '✚'),
    event('event_negative', 'negative', '⚠'),
    event('event_neutral', 'neutral', '○'),
    event('event_story', 'story', '✧'),
    { id: 'encounter', kind: 'encounter', glyph: '♞', preset: {} },
  ] },
  { id: 'quests', icon: '◇', types: [
    { id: 'quest', kind: 'quest', glyph: '◇', preset: { secret: false }, match: (d) => !d.secret && (d.objective as Record<string, unknown> | undefined)?.type !== 'real_world' },
    { id: 'motive', kind: 'quest', glyph: '◈', preset: { secret: true }, match: (d) => !!d.secret },
    { id: 'trial', kind: 'quest', glyph: '☷', preset: { objective_type: 'real_world' }, match: (d) => (d.objective as Record<string, unknown> | undefined)?.type === 'real_world' },
  ] },
  { id: 'dialogue', icon: '☰', types: [
    { id: 'dialogue', kind: 'dialogue', glyph: '☰', preset: {} },
  ] },
];

export const ALL_TYPES: TypeDef[] = CATEGORIES.flatMap((c) => c.types);

/** Kinds of a category, for the server filter (`kind=a,b`). */
export const kindsOf = (cat: CategoryId): Kind[] => [...new Set(CATEGORIES.find((c) => c.id === cat)!.types.map((t) => t.kind))];

/** The type of a stored definition (full body) or of a catalogue row ({kind, subtype}). */
export function typeOf(d: { kind: Kind } & Record<string, unknown>): TypeDef | undefined {
  const cands = ALL_TYPES.filter((t) => t.kind === d.kind);
  if (cands.length <= 1) return cands[0];
  if (d.kind === 'world_object' && typeof d.subtype === 'string') return cands.find((t) => t.preset.subtype === d.subtype) ?? cands[0];
  if (d.kind === 'event' && typeof d.subtype === 'string' && !d.category) return cands.find((t) => t.preset.category === d.subtype) ?? cands[0];
  return cands.find((t) => t.match?.(d)) ?? cands[0];
}

export function categoryOf(kind: Kind): CategoryDef | undefined {
  return CATEGORIES.find((c) => c.types.some((t) => t.kind === kind));
}

export function glyphOf(d: { kind: Kind } & Record<string, unknown>): string {
  return typeOf(d)?.glyph ?? '◇';
}

/** Kinds that can stand on a map cell (placement picker). */
export const PLACEABLE_KINDS: Kind[] = ['world_object', 'npc', 'enemy', 'weapon', 'gear', 'consumable', 'tool', 'item'];
