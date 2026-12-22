/**
 * U2 (0.3.3): the state of the information card of one viewer of one playthrough, kept OUTSIDE the screen that shows it.
 *
 * Information about what happened is for now only. The newest delivery that concerns the viewer — the hero's own result
 * together with everything the same answer of the server told about the enemies — stands in one card. It closes with
 * one «Got it», with the viewer's next action or with a newer result; an older one is history: the journal keeps it,
 * and it never comes back — not after a tab switch, a reload, a reconnect or a change of hero. What needs the player
 * (the physical dice, a passage to confirm, a scene of the story, a conversation) is never information: it has panels
 * of its own and does not go through here.
 *
 * F04 stays true for the card that is still open: a tab switch and a reload show it again, the latter from a saved copy
 * (this browser tab only) while the game still stands in the same scene and round. Closing is local presentation: it
 * never sends a game command.
 */
import type { Beat } from './results';
import type { LogEntry } from './types';

export interface QueueState {
  v: 2;
  /** entries with seq <= start are over for this viewer: read, left behind by an action, or older than the screen */
  start: number;
  /** a copy of the open card, so a reload (empty log) shows it again … */
  saved: Beat[];
  /** … while the game stands where the copy was made (scene and round) */
  at: string;
}

/** at most this many results in one card (a reconnect may deliver a long tail at once): the newest ones */
export const MAX_SHOWN = 6;

const PREFIX = 'tb.results.v2:';      // the older queue (v1: one card after another, each kept until read) is not read back

export const storageKey = (pid: string, who: string): string => `${PREFIX}${pid}:${who}`;

export const maxSeq = (logs: LogEntry[]): number => logs.reduce((m, e) => Math.max(m, e.seq), 0);

/** Every log seq a beat consists of (its opening entry, its check, its consequences). */
export function beatSeqs(b: Beat): number[] {
  const s = new Set<number>([b.id]);
  if (b.check) s.add(b.check.seq);
  for (const e of b.entries) s.add(e.seq);
  return [...s].sort((a, c) => a - c);
}
export const lastSeq = (b: Beat): number => beatSeqs(b).at(-1)!;

/** The state a screen opens with: the saved one, else a fresh one that starts after everything the client has now. */
export function initialState(stored: QueueState | null, logs: LogEntry[]): QueueState {
  return stored ?? { v: 2, start: maxSeq(logs), saved: [], at: '' };
}

/**
 * F09: the state no longer fits the server's log numbering — the seq numbers started over (a resume: `epoch` moved) or
 * the server's cursor is below our start and nothing this client holds is above it (a fresh page after a resume; a
 * cursor that merely lags behind a command's own answer is not that).
 */
export function staleFor(st: QueueState, cursorSeq: number | null, epochChanged: boolean, logs: LogEntry[]): boolean {
  return epochChanged || (cursorSeq != null && cursorSeq < st.start && maxSeq(logs) < st.start);
}

/** What the card shows now: the newest delivery of the live log with results of this viewer (`keep`), else — a reloaded
 * page has no log — the saved copy, as long as the game has not moved on from it. */
export function currentBeats(st: QueueState, live: Beat[], keep: (b: Beat) => boolean, at: string): Beat[] {
  const fresh = live.filter((b) => lastSeq(b) > st.start && keep(b));
  if (fresh.length) return fresh.filter((b) => b.batch === fresh.at(-1)!.batch).slice(-MAX_SHOWN);
  return st.at === at ? st.saved.filter((b) => lastSeq(b) > st.start && keep(b)) : [];
}

/** Everything up to `seq` is over: read, or left behind by the viewer's own next action. Pure. */
export function closeUpTo(st: QueueState, seq: number): QueueState {
  const start = Math.max(st.start, seq);
  const saved = st.saved.filter((b) => lastSeq(b) > start);
  return start === st.start && saved.length === st.saved.length ? st : { ...st, start, saved };
}

/** Remember the open card. Returns the same object when nothing changed. */
export function withSaved(st: QueueState, shown: Beat[], at: string): QueueState {
  if (st.at === at && shown.length === st.saved.length && shown.every((b, i) => sameBeat(b, st.saved[i]))) return st;
  return { ...st, saved: shown, at };
}

function sameBeat(a: Beat, b: Beat | undefined): boolean {
  if (!b || a.id !== b.id) return false;
  const x = beatSeqs(a), y = beatSeqs(b);
  return x.length === y.length && x.every((q, i) => q === y[i]);
}

const isNum = (x: unknown): x is number => typeof x === 'number' && Number.isFinite(x);

/** A stored state, validated (anything malformed or of an older kind is ignored: the screen then opens fresh). */
export function parseState(raw: string | null): QueueState | null {
  if (!raw) return null;
  try {
    const o = JSON.parse(raw) as Partial<QueueState>;
    if (o?.v !== 2 || !isNum(o.start) || !Array.isArray(o.saved) || typeof o.at !== 'string') return null;
    return { v: 2, start: o.start, at: o.at, saved: o.saved.filter((b): b is Beat => !!b && isNum((b as Beat).id) && Array.isArray((b as Beat).entries)) };
  } catch {
    return null;
  }
}

// ---------------------------------------------------------------- persistence: memory first, sessionStorage behind it

const memory = new Map<string, QueueState>();

function session(): Storage | null {
  try {
    return typeof sessionStorage === 'undefined' ? null : sessionStorage;
  } catch {
    return null;
  }
}

export function loadState(key: string): QueueState | null {
  const m = memory.get(key);
  if (m) return m;
  const s = parseState(session()?.getItem(key) ?? null);
  if (s) memory.set(key, s);
  return s;
}

export function saveState(key: string, st: QueueState): void {
  memory.set(key, st);
  try {
    session()?.setItem(key, JSON.stringify(st));
  } catch { /* storage full or disabled: the in-memory copy still covers tab switches */ }
}

/** tests only */
export function _resetMemory(): void {
  memory.clear();
}
