/** Heroes this device controls and the definition ids their panels name (shared by the phone and the solo PC). */
import type { Lobby } from './api';
import type { GameView, MeView } from './types';

/** The heroes whose phone is not connected now, by the server's last word (it comes with every phone that comes or goes). */
export function lostPhones(lobby: Lobby | null, view: GameView): string[] {
  const seats = (lobby?.status === 'started' ? lobby.seats : []).filter((s) => s.owner_kind === 'device' && !s.connected).map((s) => s.seat);
  return view.outcome ? [] : view.heroes.filter((h) => !h.by_pc && seats.includes(h.id)).map((h) => h.id);
}

/** Whether this hero's own phone is there again. The seat says it: a hero just given to the computer has left the list of
 * the lost as well, and the news of the seats comes a moment before the view that shows who plays the hero. */
export function phoneIsBack(lobby: Lobby | null, hero: string): boolean {
  return !!lobby?.seats.some((s) => s.seat === hero && s.owner_kind === 'device' && s.connected);
}

/** The view of the party's computer as the panel of a player reads it: with the cards and moves of the heroes it plays. */
export function withHand(view: GameView): GameView {
  const { hand, ...rest } = view;
  if (!hand) return view;
  const { names, private_talk: _, ...own } = hand;
  return { ...rest, ...own, names: { ...names, ...view.names } };
}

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
