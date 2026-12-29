/**
 * Whom an ability reaches, before the command: the server judges every ability against each enemy and each ally
 * (`actions_by_hero[hero].abilities`), and the panel and the map only repeat its words. Nothing is worked out here from
 * distances, so what is promised and what is accepted cannot part.
 */
import type { CharView, GameView } from './types';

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
