/**
 * F04: the state of the result queue of one viewer of one playthrough, kept OUTSIDE the screen that shows it.
 *
 * Before, the queue lived in the map tab: opening «Задания» unmounted it and coming back started a new queue at the
 * newest log seq, so a result the player had not read yet (the enemy's answer) silently vanished. Now the panel keeps
 * one state per (playthrough, viewer) — the seq the queue started from, the seqs the player already acknowledged and a
 * copy of the beats still unread — in memory and in sessionStorage (this browser tab only). A tab switch, a remount, a
 * page reload or a WS reconnect restores the unread beats, from the live log when the client still has it and from the
 * saved copy when it does not (a reloaded page starts with an empty log; the server sends no history on connect).
 *
 * «Seen» is tracked per log seq, not per beat id: a beat is done when every entry it consists of was acknowledged, so
 * a log tail delivered again after a reconnect (whole or starting in the middle of a beat) never shows a beat twice.
 * Acknowledging is local presentation only: it never sends a game command.
 */
import type { Beat } from './results';
import type { LogEntry } from './types';

export interface QueueState {
  v: 1;
  /** entries with seq <= start are not results for this queue (they happened before it was opened) */
  start: number;
  /** acknowledged log seqs (> start), ascending */
  seen: number[];
  /** a copy of the unread beats, so a reload (empty log) still shows them */
  saved: Beat[];
}

/** at most this many acknowledged seqs are kept before the start moves forward over them */
export const MAX_SEEN = 600;
/** at most this many unread beats are saved (a player who never reads them keeps the newest) */
export const MAX_SAVED = 40;

const PREFIX = 'tb.results.v1:';

export const storageKey = (pid: string, who: string): string => `${PREFIX}${pid}:${who}`;

export const maxSeq = (logs: LogEntry[]): number => logs.reduce((m, e) => Math.max(m, e.seq), 0);

/** Every log seq a beat consists of (its opening entry, its check, its consequences). */
export function beatSeqs(b: Beat): number[] {
  const s = new Set<number>([b.id]);
  if (b.check) s.add(b.check.seq);
  for (const e of b.entries) s.add(e.seq);
  return [...s].sort((a, c) => a - c);
}

/** Read: its opening entry was acknowledged (a beat that grew after it was read stays read), or every entry it consists
 * of was (the same action delivered again from its middle, so under another id). */
export function isSeen(b: Beat, seen: ReadonlySet<number>, start: number): boolean {
  return b.id <= start || seen.has(b.id) || beatSeqs(b).every((q) => q <= start || seen.has(q));
}

/** The state a queue opens with: the saved one, else a fresh one that starts after everything the client has now. */
export function initialState(stored: QueueState | null, logs: LogEntry[]): QueueState {
  if (stored) return stored;
  return { v: 1, start: maxSeq(logs), seen: [], saved: [] };
}

/**
 * The beats to consider: the ones built from the live log, plus saved copies the live log no longer has. A live beat
 * replaces its saved copy (same id: the live one may have grown); a saved copy whose entries are all inside a live beat
 * is the same action and is dropped. Ordered by seq.
 */
export function mergeBeats(live: Beat[], saved: Beat[]): Beat[] {
  const byId = new Map(live.map((b) => [b.id, b]));
  const liveSeqs = new Set(live.flatMap(beatSeqs));
  const out = [...live];
  for (const s of saved) {
    if (byId.has(s.id)) continue;
    if (beatSeqs(s).every((q) => liveSeqs.has(q))) continue;
    out.push(s);
  }
  return out.sort((a, b) => a.id - b.id);
}

/**
 * F09: the queue state no longer fits the server's log numbering — the seq numbers started over (a resume: `epoch`
 * moved) or the server's cursor is below our start (a fresh page after a resume). Then the queue opens again after
 * what the client has now; the old saved copies are dropped (their seqs would collide with the new ones).
 */
export function staleFor(st: QueueState, cursorSeq: number | null, epochChanged: boolean): boolean {
  return epochChanged || (cursorSeq != null && cursorSeq < st.start);
}

/** The unread beats of a queue: live + saved copies, minus everything acknowledged, kept by `keep` (whose results). */
export function unreadBeats(st: QueueState, live: Beat[], keep: (b: Beat) => boolean): Beat[] {
  const seen = new Set(st.seen);
  return mergeBeats(live, st.saved).filter((b) => !isSeen(b, seen, st.start) && keep(b));
}

/** The player read this beat: its seqs are seen; the saved copy goes. Pure. */
export function acknowledge(st: QueueState, b: Beat): QueueState {
  const seen = new Set(st.seen);
  for (const q of beatSeqs(b)) if (q > st.start) seen.add(q);
  return compact({ ...st, seen: [...seen].sort((a, c) => a - c), saved: st.saved.filter((s) => s.id !== b.id) });
}

/** Remember the unread beats (the newest MAX_SAVED). Returns the same object when nothing changed. */
export function withSaved(st: QueueState, unread: Beat[]): QueueState {
  const next = unread.slice(-MAX_SAVED);
  if (next.length === st.saved.length && next.every((b, i) => sameBeat(b, st.saved[i]))) return st;
  return { ...st, saved: next };
}

function sameBeat(a: Beat, b: Beat | undefined): boolean {
  if (!b || a.id !== b.id) return false;
  const x = beatSeqs(a), y = beatSeqs(b);
  return x.length === y.length && x.every((q, i) => q === y[i]);
}

/**
 * Keep the seen list bounded: once it grows past MAX_SEEN, the start moves forward to just before the oldest seq
 * still unread (or over everything seen when nothing is unread) and the seen seqs up to it are forgotten.
 */
export function compact(st: QueueState): QueueState {
  if (st.seen.length <= MAX_SEEN) return st;
  const unreadSeqs = st.saved.flatMap(beatSeqs);
  const oldestUnread = unreadSeqs.length ? Math.min(...unreadSeqs) : Infinity;
  const bound = Math.min(oldestUnread - 1, st.seen[st.seen.length - 1]);
  const start = Math.max(st.start, bound);
  return { ...st, start, seen: st.seen.filter((q) => q > start) };
}

const isNum = (x: unknown): x is number => typeof x === 'number' && Number.isFinite(x);

/** A stored state, validated (anything malformed is ignored: the queue then opens fresh). */
export function parseState(raw: string | null): QueueState | null {
  if (!raw) return null;
  try {
    const o = JSON.parse(raw) as Partial<QueueState>;
    if (o?.v !== 1 || !isNum(o.start) || !Array.isArray(o.seen) || !o.seen.every(isNum) || !Array.isArray(o.saved)) return null;
    const saved = o.saved.filter((b): b is Beat => !!b && isNum((b as Beat).id) && Array.isArray((b as Beat).entries));
    return { v: 1, start: o.start, seen: o.seen, saved };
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
