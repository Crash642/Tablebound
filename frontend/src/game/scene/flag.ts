/**
 * The living scenes. Where the server has files of a stage for the campaign (`scene.stage` in its view) they are on by themselves
 * (B5.4: an ordinary start and the desktop build); where it has none the board is what it always was. A word in an address changes that
 * for every window of the same browser (the game, the table, the Game Master): `?b5=0` leaves only the layers of B4, `?b4=0` takes
 * everything off, `?b5=1` and `?b4=1` put them back, and the layers of B4 on a map without a stage too.
 */
import { useSyncExternalStore } from 'react';

const KEY = 'tb.b4.scene', STORY = 'tb.b5.story', EVENT = 'tb-b4';

/** What this browser was told: '1', '0' or nothing. */
const word = (key: string): string | null => { try { return localStorage.getItem(key); } catch { return null; } };
export const sceneOn = (staged = false): boolean => (word(KEY) ?? (staged ? '1' : '0')) === '1';

export function setSceneOn(on: boolean): void {
  try { localStorage.setItem(KEY, on ? '1' : '0'); } catch { return; }
  window.dispatchEvent(new Event(EVENT));
}

export const storyOn = (staged = false): boolean => sceneOn(staged) && (word(STORY) ?? (staged ? '1' : '0')) === '1';

export function setStoryOn(on: boolean): void {
  try { localStorage.setItem(STORY, on ? '1' : '0'); } catch { return; }
  if (on) setSceneOn(true);
  else window.dispatchEvent(new Event(EVENT));
}

/** The word of an address: '1' | '0' | none, and the address without it. */
export function asked(url: string, name: 'b4' | 'b5' = 'b4'): { on: boolean | null; rest: string } {
  const u = new URL(url), v = u.searchParams.get(name);
  u.searchParams.delete(name);
  return { on: v === '1' ? true : v === '0' ? false : null, rest: u.pathname + u.search + u.hash };
}

function subscribe(fn: () => void): () => void {
  const other = (e: StorageEvent) => { if (!e.key || e.key === KEY || e.key === STORY) fn(); };
  window.addEventListener(EVENT, fn);
  window.addEventListener('storage', other);
  return () => {
    window.removeEventListener(EVENT, fn);
    window.removeEventListener('storage', other);
  };
}
/** `staged`: the server has a stage for the map that is shown */
export const useSceneOn = (staged = false): boolean => useSyncExternalStore(subscribe, () => sceneOn(staged), () => false);
export const useStoryOn = (staged = false): boolean => useSyncExternalStore(subscribe, () => storyOn(staged), () => false);

if (typeof window !== 'undefined' && /[?&]b[45]=/.test(window.location?.search ?? '')) {
  for (const [name, set] of [['b4', setSceneOn], ['b5', setStoryOn]] as const) {
    const { on, rest } = asked(window.location.href, name);
    if (on === null) continue;
    set(on);
    history.replaceState(history.state, '', rest);
  }
}
