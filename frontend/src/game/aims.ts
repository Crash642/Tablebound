/**
 * Whom an ability reaches, before the command: the server judges every ability against each enemy and each ally
 * (`actions_by_hero[hero].abilities`), and the panel and the map only repeat its words. Nothing is worked out here from
 * distances, so what is promised and what is accepted cannot part.
 */
import type { ActAvail, CharView, GameView, Reach } from './types';

export interface Aim {
  id: string; name: string; self: boolean; x: number; y: number;
  /** the command would be accepted from where the hero stands now */
  ready: boolean;
  /** it would be after this step (a cell the hero can walk to this turn) */
  step?: [number, number];
  reason: string | null;
}

/** Everybody the server judged this ability against and the viewer sees, the ready ones first, oneself before the others. */
export function aimsOf(view: GameView, hero: string | null | undefined, ability: string | null | undefined): Aim[] {
  const verdicts = hero && ability ? view.actions_by_hero?.[hero]?.abilities?.[ability] : undefined;
  if (!verdicts) return [];
  const all = new Map<string, CharView>([...view.heroes, ...view.enemies].map((c) => [c.id, c]));
  const out: Aim[] = [];
  for (const [id, v] of Object.entries(verdicts)) {
    const c = all.get(id);
    if (!c || c.pos.x == null || c.pos.y == null) continue;
    out.push({ id, name: c.name, self: id === hero, x: c.pos.x, y: c.pos.y, ready: v.available, reason: v.reason,
      ...(!v.available && v.reason === 'out_of_range' && v.approach ? { step: v.approach } : {}) });
  }
  const rank = (a: Aim) => (a.ready ? 0 : a.step ? 2 : 4) + (a.self ? 0 : 1);
  return out.sort((a, b) => rank(a) - rank(b));
}

/** What the server says NOW of an action that waited for a story to be read: the walk to it may have been cut short by that
 * very story. Null when the view does not judge this command (the server judges it when it comes, as ever). */
export function verdictOf(view: GameView, hero: string, type: string, payload: Record<string, unknown>): (ActAvail & Reach) | null {
  const acts = view.actions_by_hero?.[hero], id = (k: string) => String(payload[k] ?? '');
  if (!acts) return null;
  if (acts.blocked) return { available: false, reason: acts.blocked };
  if (type === 'use_ability') return acts.abilities?.[id('ability')]?.[id('target')] ?? null;
  if (type === 'attack') return acts.characters[id('target')]?.find((a) => a.type === (payload.unarmed ? 'unarmed' : 'attack')) ?? null;
  if (type === 'dialogue_start') return acts.characters[id('npc')]?.find((a) => a.type === 'talk') ?? null;
  if (type === 'revive') return acts.characters[id('target')]?.find((a) => a.type === 'revive') ?? null;
  const object = acts.objects[id('object')];
  const own = type === 'interact' ? object?.interactions.find((a) => a.action === payload.action) : type === 'take_item' ? object?.take.find((a) => a.item === payload.item) : undefined;
  return object && own ? { approach: object.approach, toward: object.toward, ...own } : null;
}
