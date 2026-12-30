/** B5.4: what the parts of a page tell its sound: the pictures that are open and the deeds the board shows. The sound itself (a pack of
 * code of its own) comes later or never; nobody waits for it. */
import type { SceneHost } from '../scene/host';
import type { Deed } from '../strikes';

/** `at`: when the deed begins on the board, ms of the page's clock; `arrive`: ms after that until it lands */
export interface Shown { deed: Deed; at: number; arrive: number }
type Listener = { scene?(h: SceneHost | null): void; deeds?(list: Shown[]): void; refused?(): void };
const ears = new Set<Listener>(), hosts: SceneHost[] = [];

export const sceneNow = (): SceneHost | null => hosts.at(-1) ?? null;
export function hearScene(h: SceneHost): () => void {
  hosts.push(h);
  for (const e of ears) e.scene?.(sceneNow());
  return () => { hosts.splice(hosts.indexOf(h), 1); for (const e of ears) e.scene?.(sceneNow()); };
}
export const tellDeeds = (list: Shown[]): void => { if (list.length) for (const e of ears) e.deeds?.(list); };
/** The server has refused what the hand on this very screen has asked for. */
export const tellRefused = (): void => { for (const e of ears) e.refused?.(); };
export function listen(e: Listener): () => void { ears.add(e); return () => { ears.delete(e); }; }
