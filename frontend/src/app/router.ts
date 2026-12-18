/**
 * Minimal client-side router (no dependency): the path and query live in the address bar,
 * so browser back/forward and reloads keep the author where they were.
 */
import { useSyncExternalStore } from 'react';

const EVENT = 'tb:navigate';

function subscribe(fn: () => void): () => void {
  window.addEventListener('popstate', fn);
  window.addEventListener(EVENT, fn);
  return () => {
    window.removeEventListener('popstate', fn);
    window.removeEventListener(EVENT, fn);
  };
}

const snapshot = () => location.pathname + location.search;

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
    if (replace) history.replaceState(null, '', to);
    else history.pushState(null, '', to);
    window.dispatchEvent(new Event(EVENT));
  };
  if (guard && new URL(to, location.origin).pathname !== location.pathname && guard(to, go)) return;
  go();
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
