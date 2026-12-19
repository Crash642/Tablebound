/**
 * Server calls of a content draft: the dry run (POST /library/validate — schema, references, uniqueness,
 * autobalance; nothing written), the server's name suggestion and the uniqueness check of a typed name.
 */
import { useEffect, useState } from 'react';
import { subtypeOf } from '../../api/schema';
import type { Definition, Kind } from '../../api/types';
import { v2, type LibraryValidation } from '../../api/v2';
import { isMissing } from '../../app/ui';
import { normName } from './model';

/** The dry run, or 'missing' when this backend has none (the store still validates on save). */
export async function dryRun(def: Definition): Promise<LibraryValidation | 'missing'> {
  try {
    return await v2.library.validate(def);
  } catch (e) {
    if (isMissing(e)) return 'missing';
    throw e;
  }
}

/** Re-run the dry run while the draft changes (debounced). */
export function useDryRun(def: Definition | null, enabled: boolean, placeholderId: string): { report: LibraryValidation | null; missing: boolean; busy: boolean; error: unknown } {
  const [state, setState] = useState<{ report: LibraryValidation | null; missing: boolean; busy: boolean; error: unknown }>({ report: null, missing: false, busy: false, error: null });
  const key = enabled && def ? JSON.stringify(def) : '';
  useEffect(() => {
    if (!key || !def) return;
    let live = true;
    setState((s) => ({ ...s, busy: true }));
    const timer = window.setTimeout(() => {
      dryRun({ ...def, id: def.id || placeholderId })
        .then((r) => live && setState({ report: r === 'missing' ? null : r, missing: r === 'missing', busy: false, error: null }),
          (error) => live && setState({ report: null, missing: false, busy: false, error }));
    }, 500);
    return () => { live = false; window.clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return state;
}

export async function suggestName(d: Definition): Promise<string> {
  return v2.library.suggestName(d.kind as Kind, { subtype: subtypeOf(d), role: typeof d.role === 'string' && d.role ? d.role : undefined });
}

/** The stored definition (other than `exceptId`) that already has this name, by the server's normalisation. */
export async function nameTaken(name: string, exceptId?: string): Promise<string | null> {
  const key = normName(name);
  if (!key) return null;
  const page = await v2.library.page({ q: name.trim(), limit: 50 });
  return page.items.find((i) => i.id !== exceptId && normName(i.name) === key)?.name ?? null;
}
