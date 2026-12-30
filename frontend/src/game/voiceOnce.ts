/**
 * B5.3: a recorded line is begun once in the room. All windows of this computer (the game, the table, a second game window, the same
 * game continued after a restart) share one note per game: the line that was begun last. Whoever begins a line writes it down
 * first; another window, a packet that comes again and a game that is continued find it there and stay silent. A line that could not be begun
 * (no gesture yet, no file) is taken off the note, so that another window may say it.
 *
 * Only the last line is kept: an earlier save that is loaded says its own lines again.
 */
type Store = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;
const slot = (pid: string) => `tb.voice.${pid}`;
const store = (): Store | null => { try { return window.localStorage; } catch { return null; } };

/** Recordings of the campaign and of a trial package (`vt.`, on this computer only): each line of them is said once. */
export const recorded = (audio: string): boolean => /^(sp\.v|vt)\./.test(audio);

export function begun(pid: string, key: string, s: Store | null = store()): boolean {
  try { return s?.getItem(slot(pid)) === key; } catch { return false; }
}
/** Write the line down; false: it has been begun already, here or elsewhere. Without a store every window speaks for itself. */
export function begin(pid: string, key: string, s: Store | null = store()): boolean {
  if (begun(pid, key, s)) return false;
  try { s?.setItem(slot(pid), key); } catch { /* a full or closed store: the line is said all the same */ }
  return true;
}
export function forget(pid: string, key: string, s: Store | null = store()): void {
  if (begun(pid, key, s)) try { s?.removeItem(slot(pid)); } catch { /* nothing to do */ }
}
/** `begin`, one window at a time: two windows that got the packet together must not both find the note empty. */
export async function beginAlone(pid: string, key: string): Promise<boolean> {
  const locks = typeof navigator === 'undefined' ? undefined : navigator.locks;
  try { return locks ? await locks.request('tb-voice', () => begin(pid, key)) : begin(pid, key); } catch { return begin(pid, key); }
}
