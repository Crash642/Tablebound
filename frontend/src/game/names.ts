/**
 * Human names/kinds of definition ids shown in a view (inventory, abilities, effects, classes).
 * Sources, in order: names the view itself carries (`view.names`, if the backend adds them); on the
 * computer (loopback) the library entry of that id; otherwise a readable form of the id. Never a
 * made-up description.
 */
import { useEffect, useState, useSyncExternalStore } from 'react';
import { call, V2 } from './api';
import type { NameEntry } from './types';

/** `flavor`: the player-facing line (D28). `description` is the Workshop's technical reference: never shown in play. */
export interface DefInfo { id: string; name: string; kind?: string; subtype?: string | null; description?: string; flavor?: string; slot?: string | null; icon?: string | null }

const cache = new Map<string, DefInfo | null>();
const pending = new Set<string>();
const listeners = new Set<() => void>();
let tick = 0;
let libraryAllowed = true;

export function disableLibraryNames(): void {
  libraryAllowed = false;
}

function notify() {
  tick++;
  listeners.forEach((f) => f());
}

export function readable(id: string): string {
  const last = id.split('.').pop() ?? id;
  return last.replace(/[_-]+/g, ' ');
}

async function fetchDef(id: string): Promise<void> {
  pending.add(id);
  try {
    const r = await call<{ definition?: Record<string, unknown>; name?: string; kind?: string }>('GET', `${V2}/library/definitions/${encodeURIComponent(id)}`);
    const d = (r.definition ?? {}) as Record<string, unknown>;
    cache.set(id, {
      id, name: String(r.name ?? d.name ?? readable(id)), kind: String(r.kind ?? d.kind ?? ''), subtype: (d.subtype as string) ?? null,
      description: (d.description as string) ?? undefined, flavor: (d.flavor as string) || undefined, slot: (d.slot as string) ?? null, icon: (d.icon as string) ?? null,
    });
  } catch {
    cache.set(id, null);
  } finally {
    pending.delete(id);
    notify();
  }
}

/** `view.names[ref]` is {name, icon}; tolerate a bare string from an older server, never render an object. */
function viewName(viewNames: Record<string, NameEntry | string> | undefined, id: string): NameEntry | null {
  const v = viewNames?.[id];
  if (!v) return null;
  if (typeof v === 'string') return { name: v };
  if (typeof v === 'object' && typeof v.name === 'string') return { name: v.name, icon: typeof v.icon === 'string' ? v.icon : null, flavor: typeof v.flavor === 'string' ? v.flavor : undefined };
  return null;
}

export function useDefs(ids: string[], viewNames?: Record<string, NameEntry | string>): (id: string) => DefInfo {
  useSyncExternalStore((f) => (listeners.add(f), () => listeners.delete(f)), () => tick);
  const key = [...new Set(ids)].sort().join('|');
  const [, force] = useState(0);
  useEffect(() => {
    if (!libraryAllowed) return;
    const missing = key.split('|').filter((id) => id && !cache.has(id) && !pending.has(id) && !viewName(viewNames, id));
    missing.forEach((id) => void fetchDef(id));
    if (missing.length) force((x) => x + 1);
  }, [key, viewNames]);
  return (id: string) => {
    const c = cache.get(id);
    const v = viewName(viewNames, id);
    if (v) return { ...(c ?? { id }), id, name: v.name, icon: v.icon ?? c?.icon ?? null, flavor: v.flavor ?? c?.flavor };
    return c ?? { id, name: readable(id) };
  };
}
