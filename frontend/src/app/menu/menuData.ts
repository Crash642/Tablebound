/**
 * 0.3.2 owner's remark 2 («при нажатиях мелькает промежуточное меню»). The cause: every menu step (`/start`,
 * `/settings`, the lobby, a notice) rendered its own `<MainMenu modal=…/>` under a different route component, so each
 * click REMOUNTED the whole book and its `useLoad` started again from nothing — a painted frame of «Загрузка…» on the
 * light page and a dark page without «Продолжить игру» / «Другие сохранения», then the real menu again.
 *
 * Two small stores fix it at the cause, not with a timer or a veil:
 * - the menu data (saves + launch catalog) lives here, outside any component: a remount, a step or a return from the
 *   game reads the last consistent pair at once; a refresh replaces it only when BOTH answers are in (one update),
 *   a late answer of an older request is dropped, and a failed request keeps the last good data (an error is never
 *   shown as «no saves»);
 * - the claims of the book: the route components no longer draw the book, they claim it (with or without a step
 *   window); the one MenuHost under Root draws it while any claim exists and puts the step window into its slot, so
 *   the same book stays mounted across `/`, `/start`, `/settings`, the lobby and the notices.
 */
import { useSyncExternalStore } from 'react';
import { v2, type LaunchItem, type SaveSummary } from '../../api/v2';

// ------------------------------------------------------------------ data

export interface MenuData {
  /** 'initial': nothing answered yet (first start); 'ready': the saves are known; 'error': the first load failed */
  status: 'initial' | 'ready' | 'error';
  saves?: SaveSummary[];
  catalog?: LaunchItem[];
  /** the last refresh of the saves failed (the shown list, if any, is the previous good one) */
  error?: unknown;
  /** the last refresh of the catalog failed (the shown catalog, if any, is the previous good one) */
  catalogError?: unknown;
  refreshing: boolean;
}

type Fetchers = { saves: (s: AbortSignal) => Promise<SaveSummary[]>; catalog: (s: AbortSignal) => Promise<LaunchItem[]> };
const defaultFetchers = (): Fetchers => ({ saves: (s) => v2.saves(s), catalog: (s) => v2.launchCatalog(s) });
let fetchers: Fetchers = defaultFetchers();

let data: MenuData = { status: 'initial', refreshing: false };
let seq = 0;
const dataListeners = new Set<() => void>();
const setData = (next: MenuData) => {
  data = next;
  dataListeners.forEach((f) => f());
};

/** Ask the server again; the shown book stays as it is until both answers are in. */
export function refreshMenuData(): Promise<void> {
  const my = ++seq;
  const ctl = new AbortController();
  if (!data.refreshing) setData({ ...data, refreshing: true });
  return Promise.allSettled([fetchers.saves(ctl.signal), fetchers.catalog(ctl.signal)]).then(([s, c]) => {
    if (my !== seq) return;               // a newer request was made: this late answer never brings an old record back
    const next: MenuData = { ...data, refreshing: false };
    if (s.status === 'fulfilled') {
      next.saves = s.value;
      remember(s.value);
      next.error = undefined;
      next.status = 'ready';
    } else {
      next.error = s.reason;
      if (next.saves === undefined) next.status = 'error';
    }
    if (c.status === 'fulfilled') {
      next.catalog = c.value;
      next.catalogError = undefined;
    } else {
      next.catalogError = c.reason;
    }
    setData(next);
  });
}

/** The current pair, as the hook reads it. */
export function menuDataSnapshot(): MenuData {
  return data;
}

/**
 * Did the menu show saves the last time? A cookie, because the desktop program's page has another port (another local
 * storage) at every start and cookies do not look at the port. It only keeps the place of two rows for the first
 * milliseconds; a wrong or missing hint costs one move of the commands, as before.
 */
const HINT = 'tb_menu_saves';
export function expectsSaves(): boolean {
  return typeof document !== 'undefined' && document.cookie.split('; ').includes(`${HINT}=1`);
}
function remember(saves: SaveSummary[]) {
  if (typeof document !== 'undefined') document.cookie = `${HINT}=${saves.length ? 1 : 0}; path=/; max-age=31536000; SameSite=Strict`;
}

export function useMenuData(): MenuData {
  return useSyncExternalStore((f) => (dataListeners.add(f), () => dataListeners.delete(f)), () => data);
}

/** Tests only: other fetchers and a clean state. */
export function _resetMenuData(f?: Partial<Fetchers>) {
  fetchers = { ...defaultFetchers(), ...f };
  seq++;
  data = { status: 'initial', refreshing: false };
}

// ------------------------------------------------------------------ claims of the book

interface HostState { shown: boolean; modal: boolean; slot: HTMLElement | null }
const claims = new Map<object, boolean>();
let slot: HTMLElement | null = null;
let host: HostState = { shown: false, modal: false, slot: null };
const hostListeners = new Set<() => void>();

function recompute() {
  const shown = claims.size > 0;
  const modal = [...claims.values()].some(Boolean);
  if (shown === host.shown && modal === host.modal && slot === host.slot) return;
  host = { shown, modal, slot };
  hostListeners.forEach((f) => f());
}

/** A route component wants the book (with a step window when `modal`). */
export function claimMenu(owner: object, modal: boolean): void {
  claims.set(owner, modal);
  recompute();
}
export function releaseMenu(owner: object): void {
  claims.delete(owner);
  recompute();
}
export function setMenuSlot(el: HTMLElement | null): void {
  slot = el;
  recompute();
}
/** Is the book on screen right now (a game page opened from it keeps it while it loads). */
export function menuShown(): boolean {
  return host.shown;
}
/** Does a route hold the book for a step: its window, or the loading veil before the next window (windows.ts). */
export function stepClaimed(): boolean {
  return host.modal;
}
export function onClaims(f: () => void): () => void {
  hostListeners.add(f);
  return () => hostListeners.delete(f);
}

export function useMenuHost(): HostState {
  return useSyncExternalStore((f) => (hostListeners.add(f), () => hostListeners.delete(f)), () => host);
}
