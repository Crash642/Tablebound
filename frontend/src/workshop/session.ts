/**
 * The Workshop session (D4): what the author is working on now (the sidebar's «Текущая работа» box),
 * where a nested editor returns to, and the in-app «unsaved changes» question that replaces the
 * browser's native confirm. An editor with a draft calls `useWork`; while the draft is dirty a move
 * to another path is held until the author saves, discards or stays.
 */
import { useEffect, useRef, useSyncExternalStore } from 'react';
import { navigate, setNavigationGuard } from '../app/router';
import { holdWindow } from '../app/windowGuard';
import { t } from '../i18n';

export interface WorkInfo {
  /** The name of what is edited («Затерянная застава»). */
  title: string;
  /** What it is («Карта», «Кампания», «Предмет»…). */
  what: string;
  /** Path + query of the editor, to come back to it. */
  href: string;
  dirty: boolean;
}

interface Pending { go: () => void; save: () => Promise<boolean>; discard?: () => void; title: string }
interface State { work: WorkInfo | null; pending: Pending | null }

let state: State = { work: null, pending: null };
const listeners = new Set<() => void>();
const emit = (next: Partial<State>) => {
  state = { ...state, ...next };
  listeners.forEach((f) => f());
};

const TITLES = 'tb.ws.titles';
let saved = false;

/** Move on right after an explicit save: the editor's guard still sees the old dirty flag until it renders. */
export function leaveSaved(to: string, replace = false): void {
  saved = true;
  try {
    navigate(to, replace);
  } finally {
    saved = false;
  }
}

/** Remember the human name of an editor address, so a nested editor can say where it returns to. */
function remember(href: string, title: string) {
  try {
    const all = JSON.parse(sessionStorage.getItem(TITLES) ?? '{}') as Record<string, string>;
    all[new URL(href, location.origin).pathname] = title;
    sessionStorage.setItem(TITLES, JSON.stringify(all));
  } catch { /* storage is optional */ }
}

export function titleOf(href: string): string | null {
  try {
    const all = JSON.parse(sessionStorage.getItem(TITLES) ?? '{}') as Record<string, string>;
    return all[new URL(href, location.origin).pathname] ?? null;
  } catch {
    return null;
  }
}

export function useWorkshopSession(): State {
  return useSyncExternalStore((f) => (listeners.add(f), () => listeners.delete(f)), () => state);
}

/**
 * Register the open editor. `save` must resolve true when the draft was stored; `discard` drops a
 * session copy if the editor keeps one. Pass `null` while nothing is loaded yet.
 */
export function useWork(info: WorkInfo | null, save: () => Promise<boolean>, discard?: () => void): void {
  const acts = useRef({ save, discard });
  useEffect(() => {
    acts.current = { save, discard };
  });
  const key = info ? JSON.stringify(info) : '';
  useEffect(() => {
    if (!info) return;
    emit({ work: info });
    if (info.title) remember(info.href, info.title);
    return () => {
      if (state.work?.href === info.href) emit({ work: null });
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  const dirty = !!info?.dirty;
  const title = info?.title ?? '';
  useEffect(() => {
    if (!dirty) return;
    const off = setNavigationGuard((_to, go) => {
      if (saved) return false;
      emit({ pending: { go, title, save: () => acts.current.save(), discard: acts.current.discard } });
      return true;
    });
    const unload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', unload);
    const release = holdWindow(t('ws.leave.window', { name: title || t('ws.untitled') }));
    return () => {
      off();
      release();
      window.removeEventListener('beforeunload', unload);
    };
  }, [dirty, title]);
}

/** The author's answer to the «unsaved changes» question. */
export async function answerLeave(choice: 'save' | 'discard' | 'stay'): Promise<void> {
  const p = state.pending;
  if (!p) return;
  if (choice === 'stay') {
    emit({ pending: null });
    return;
  }
  if (choice === 'save' && !(await p.save())) {
    emit({ pending: null });            // the editor shows why saving failed; the author stays
    return;
  }
  if (choice === 'discard') p.discard?.();
  emit({ pending: null, work: null });
  // the editor's guard is still set until it renders or goes away: a held «Back» moves by `navigate` and would be asked again
  saved = true;
  try {
    p.go();
  } finally {
    saved = false;
  }
}
