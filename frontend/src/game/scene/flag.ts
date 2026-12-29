/**
 * B4 is off until this browser is told otherwise: `?b4=1` in an address turns it on for every window of the same address
 * (the game, the table, the Game Master), `?b4=0` turns it off. An ordinary start never sees it.
 * B5 (the pictures of «The Seventh Spoon») is the same with `?b5=1`, which turns on B4 under it too; `?b5=0` leaves B4.
 */
import { useSyncExternalStore } from 'react';

const KEY = 'tb.b4.scene', STORY = 'tb.b5.story', EVENT = 'tb-b4';

export function sceneOn(): boolean {
  try { return localStorage.getItem(KEY) === '1'; } catch { return false; }
}

export function setSceneOn(on: boolean): void {
  try {
    if (on) localStorage.setItem(KEY, '1');
    else localStorage.removeItem(KEY);
  } catch { return; }
  window.dispatchEvent(new Event(EVENT));
}

export function storyOn(): boolean {
  try { return localStorage.getItem(KEY) === '1' && localStorage.getItem(STORY) === '1'; } catch { return false; }
}

export function setStoryOn(on: boolean): void {
  try {
    if (on) localStorage.setItem(STORY, '1');
    else localStorage.removeItem(STORY);
  } catch { return; }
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
export const useSceneOn = (): boolean => useSyncExternalStore(subscribe, sceneOn, () => false);
export const useStoryOn = (): boolean => useSyncExternalStore(subscribe, storyOn, () => false);

if (typeof window !== 'undefined' && /[?&]b[45]=/.test(window.location?.search ?? '')) {
  for (const [name, set] of [['b4', setSceneOn], ['b5', setStoryOn]] as const) {
    const { on, rest } = asked(window.location.href, name);
    if (on === null) continue;
    set(on);
    history.replaceState(history.state, '', rest);
  }
}
