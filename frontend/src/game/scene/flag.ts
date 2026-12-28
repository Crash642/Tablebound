/**
 * B4 is off until this browser is told otherwise: `?b4=1` in an address turns it on for every window of the same address
 * (the game, the table, the Game Master), `?b4=0` turns it off. An ordinary start never sees it.
 */
import { useSyncExternalStore } from 'react';

const KEY = 'tb.b4.scene', EVENT = 'tb-b4';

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

/** The word of an address: '1' | '0' | none, and the address without it. */
export function asked(url: string): { on: boolean | null; rest: string } {
  const u = new URL(url), v = u.searchParams.get('b4');
  u.searchParams.delete('b4');
  return { on: v === '1' ? true : v === '0' ? false : null, rest: u.pathname + u.search + u.hash };
}

function subscribe(fn: () => void): () => void {
  const other = (e: StorageEvent) => { if (!e.key || e.key === KEY) fn(); };
  window.addEventListener(EVENT, fn);
  window.addEventListener('storage', other);
  return () => {
    window.removeEventListener(EVENT, fn);
    window.removeEventListener('storage', other);
  };
}
export const useSceneOn = (): boolean => useSyncExternalStore(subscribe, sceneOn, () => false);

if (typeof window !== 'undefined' && window.location?.search.includes('b4=')) {
  const { on, rest } = asked(window.location.href);
  if (on !== null) {
    setSceneOn(on);
    history.replaceState(history.state, '', rest);
  }
}
