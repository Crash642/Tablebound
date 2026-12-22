/**
 * Minimal client-side router (no dependency): the path and query live in the address bar,
 * so browser back/forward and reloads keep the author where they were.
 *
 * S3 (0.3.3): the system «Back» (the mouse's side button, Alt+←, the browser's arrow, a phone's gesture) arrives as
 * `popstate`, past `navigate` and its guard. It is answered here first: a live game holds it (`holdBack`), an editor
 * with an unsaved draft asks its usual question, everything else moves as before.
 */
import { useEffect, useRef, useSyncExternalStore } from 'react';

const EVENT = 'tb:navigate';
const HELD = 'tbHeld';

function subscribe(fn: () => void): () => void {
  window.addEventListener('popstate', fn);
  window.addEventListener(EVENT, fn);
  return () => {
    window.removeEventListener('popstate', fn);
    window.removeEventListener(EVENT, fn);
  };
}

const snapshot = () => location.pathname + location.search;
const pathOf = (url: string) => new URL(url, location.origin).pathname;

export interface Route {
  path: string;
  parts: string[];
  query: URLSearchParams;
}

export function useRoute(): Route {
  const href = useSyncExternalStore(subscribe, snapshot);
  const u = new URL(href, location.origin);
  const path = u.pathname.replace(/\/+$/, '') || '/';
  return { path, parts: path.split('/').filter(Boolean), query: u.searchParams };
}

/** A guard sees every move to another path; returning true holds the move (it may call `go` later). */
export type NavigationGuard = (to: string, go: () => void) => boolean;
let guard: NavigationGuard | null = null;

/** One guard at a time: the editor with an unsaved draft. Returns the remover. */
export function setNavigationGuard(g: NavigationGuard): () => void {
  guard = g;
  return () => {
    if (guard === g) guard = null;
  };
}

export function navigate(to: string, replace = false): void {
  if (to === snapshot()) return;
  const go = () => {
    if (held() && pathOf(to) !== location.pathname) {
      leave(to);
      return;
    }
    if (replace) history.replaceState(null, '', to);
    else history.pushState(null, '', to);
    moved();
  };
  if (guard && pathOf(to) !== location.pathname && guard(to, go)) return;
  go();
}

let here = typeof location === 'undefined' ? '' : snapshot();      // the address before a `popstate`
function moved() {
  here = snapshot();
  window.dispatchEvent(new Event(EVENT));
}

/** Correct the current address in place (a used-up query parameter): no history entry, no new screen. */
export function replaceAddress(to: string): void {
  history.replaceState(history.state, '', to);
  here = snapshot();
}

// ------------------------------------------------------------------ the system «Back»

/**
 * What «Back» closes, the innermost last. The game screen itself is the first: it opens the way out with a choice.
 * One extra history entry with the same address takes the press and is put back at once, so the history keeps its
 * length and nothing on the screen is unmounted; it leaves the history together with the game.
 */
interface Layer { back: () => void }
const layers: Layer[] = [];
let heldUrl = '';
let leaving: string | null = null;
let dropping = false;      // our own step back from an extra entry nobody needs any more
let passing = false;       // our own step back after an editor had nothing to ask

function held(): boolean {
  return Boolean((history.state as Record<string, unknown> | null)?.[HELD]);
}

function hold() {
  if (!held()) history.pushState({ [HELD]: true }, '', heldUrl);
  here = snapshot();
}

/** `base`: the screen itself (always asked last). Returns the remover. */
export function holdBack(back: () => void, base = false): () => void {
  const layer = { back };
  if (!layers.length) heldUrl = snapshot();
  if (base) layers.unshift(layer);
  else layers.push(layer);
  hold();
  return () => {
    const at = layers.indexOf(layer);
    if (at >= 0) layers.splice(at, 1);
    // the last one is closed and the screen stays (the game has ended): the extra entry must not swallow a press
    window.setTimeout(() => {
      if (layers.length || leaving !== null || dropping || !held()) return;
      dropping = true;
      history.back();
    }, 0);
  };
}

/** While `active`, «Back» runs `back` instead of leaving the screen. */
export function useBack(active: boolean, back: () => void, base = false): void {
  const fn = useRef(back);
  useEffect(() => {
    fn.current = back;
  });
  useEffect(() => (active ? holdBack(() => fn.current(), base) : undefined), [active, base]);
}

/** Leave a held screen: its extra entry goes first, then the entry under it becomes the new address, so «Back» in the
 * menu does not open the closed game again. */
function leave(to: string) {
  leaving = to;
  history.back();
  window.setTimeout(arrive, 400);      // the browser refused to step back: go on without it
}

function arrive() {
  if (leaving === null) return;
  const to = leaving;
  leaving = null;
  history.replaceState(null, '', to);
  moved();
}

if (typeof window !== 'undefined') {
  // registered before any screen subscribes: an answered «Back» is undone before the screens look at the address
  window.addEventListener('popstate', () => {
    if (leaving !== null) {
      arrive();
      return;
    }
    if (dropping) {
      dropping = false;
      if (layers.length) hold();      // something was opened meanwhile
      here = snapshot();
      return;
    }
    if (layers.length) {
      // a fragment is a link followed on this page (a phone's new pairing code), not a step back
      if (held() || location.hash) return;
      hold();
      layers[layers.length - 1].back();
      return;
    }
    const to = snapshot();
    const from = here;
    if (guard && !passing && pathOf(to) !== pathOf(from)) {
      history.pushState(null, '', from);      // first the editor's own address, then its question
      if (guard(to, () => navigate(to))) return;
      passing = true;
      history.back();
      return;
    }
    passing = false;
    here = to;
  });
}

/** Update one query parameter of the current address (tabs, filters) without a new history entry. */
export function setQuery(key: string, value: string | null): void {
  const u = new URL(location.href);
  if (value === null || value === '') u.searchParams.delete(key);
  else u.searchParams.set(key, value);
  navigate(u.pathname + u.search, true);
}

/** `onClick` for <a href> links that stay inside the SPA. */
export function linkTo(to: string) {
  return (e: React.MouseEvent) => {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    navigate(to);
  };
}
