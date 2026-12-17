/**
 * One shared, lazily loaded index of the library (id → kind/name/subtype) for every reference
 * picker in the Workshop. Pickers show the unique human name, never a bare id; saving any
 * definition invalidates the index so new entities can be bound right away.
 */
import { useEffect, useSyncExternalStore } from 'react';
import type { Kind } from '../api/types';
import { v2, type LibraryItem } from '../api/v2';

interface IndexState { items: LibraryItem[] | null; error: unknown; loading: boolean }

let state: IndexState = { items: null, error: null, loading: false };
const listeners = new Set<() => void>();
const emit = (next: IndexState) => {
  state = next;
  listeners.forEach((f) => f());
};

async function load(): Promise<void> {
  if (state.loading) return;
  emit({ ...state, loading: true });
  try {
    emit({ items: await v2.library.all(), error: null, loading: false });   // D12: every page, not the first 1000
  } catch (error) {
    emit({ items: state.items, error, loading: false });
  }
}

export function invalidateLibrary(): void {
  void load();
}

export function useLibraryIndex(): IndexState & { byId: (id: string) => LibraryItem | undefined; ofKinds: (kinds: Kind[], purpose?: string) => LibraryItem[] } {
  const s = useSyncExternalStore((f) => (listeners.add(f), () => listeners.delete(f)), () => state);
  useEffect(() => {
    if (state.items === null && !state.loading && !state.error) void load();
  }, []);
  const items = s.items ?? [];
  return {
    ...s,
    byId: (id) => items.find((i) => i.id === id),
    ofKinds: (kinds, purpose) => items
      .filter((i) => (kinds.length === 0 || kinds.includes(i.kind)) && (!purpose || i.kind !== 'group' || !i.subtype || i.subtype === purpose))
      .sort((a, b) => a.name.localeCompare(b.name)),
  };
}
