/** Heroes this device controls and the definition ids their panels name (shared by the phone and the solo PC). */
import type { GameView, MeView } from './types';

export function myHeroes(view: GameView): MeView[] {
  // several heroes on one device: hero_view of the first one (viewer/me) + `mine` cards for all of them
  if (view.mine && Object.keys(view.mine).length) return view.heroes.filter((h) => view.mine![h.id]).map((h) => ({ ...h, ...view.mine![h.id] }));
  if (view.me) return [view.me];
  return [];
}

export function defIds(view: GameView, mine: MeView[]): string[] {
  const ids: string[] = [];
  for (const m of mine) {
    ids.push(...m.inventory, ...m.abilities, ...Object.values(m.equipped ?? {}).filter(Boolean) as string[], ...m.statuses.map((s) => s.effect));
    if (m.class_id) ids.push(m.class_id);
  }
  for (const h of view.heroes) if (h.class_id) ids.push(h.class_id);
  for (const o of view.objects) ids.push(...(o.contents ?? []));
  return ids;
}
