/**
 * U3: the ORDER and the TEMPO of the public dice, and what a page may already show of their results.
 *
 * One command of a hero runs the enemies' answer too, so a screen receives a whole exchange at once: the hero's roll,
 * the rolls of every enemy, the new health, the next round and the hero's next turn. The dice are shown one by one, so
 * everything else on the page has to wait for them, and a player who is already in the next round must not watch the
 * strikes of the previous one as if they came first. The rules, all here and all pure:
 *
 * - the server's order (`seq`) is never changed and every open check is shown once;
 * - a result stands alone for RESULT_MS before the next roll starts and stays readable for READ_MS in all: a roll that
 *   gives way becomes a line above the next one, it does not vanish;
 * - what the game has already left behind (a newer command, a newer round, a story text waiting) loses only its motion
 *   and its waiting, never its result: it is put up as a finished line, STEP_MS after the one before it;
 * - health and fallen figures follow the shown dice (`stagedView`): `cutOf` is the first check whose dice have not landed
 *   yet, and nothing after it is on the screen; the end of the game and the words of the story are told after the roll that
 *   decided them. Turns, rounds, pauses, answers and the buttons of a running game are never held back.
 *
 * The page has one shared map, so there is one stage: `PublicRolls` drives it, the other parts only read it. On a page
 * without a shared map (a phone, the GM's screen) it is closed and everything behaves as if it did not exist.
 */
import { useMemo, useState, useSyncExternalStore } from 'react';
import type { CharView, GameView, LogEntry } from './types';

/** The motion before the server's faces (decoration; none for physical dice and with reduced motion). */
export const TUMBLE_MS = 600;
/** A landed result is alone in the big card at least this long before the next roll starts. */
export const RESULT_MS = 2000;
/** A landed result can be read, big or as a line, at least this long in all. */
export const READ_MS = 3000;
/** Between two rolls the game has already left behind (they appear landed, as lines). */
export const STEP_MS = 600;
/** Lines above the current roll; a full panel holds the next roll back until the oldest line was readable long enough. */
export const MAX_LINES = 4;

const NONE: ReadonlySet<number> = new Set();

// ------------------------------------------------------------------ which rolls

/** The open checks to show: after `start`, not yet shown, after the latest scene entry, with real faces. */
export function publicChecks(logs: LogEntry[], start: number, shown: ReadonlySet<number>): LogEntry[] {
  let sceneFrom = start;
  for (const e of logs) if (e.kind === 'scene_entered' && e.seq > sceneFrom) sceneFrom = e.seq;
  const seen = new Set<number>();
  return logs
    .filter((e) => {
      if (e.kind !== 'check' || e.seq <= sceneFrom || shown.has(e.seq) || seen.has(e.seq)) return false;
      if (e.audience !== undefined && e.audience !== 'all') return false;
      const faces = e.data.faces;
      if (!Array.isArray(faces) || !faces.length) return false;
      seen.add(e.seq);
      return true;
    })
    .sort((a, b) => a.seq - b.seq);
}

const ROUND = new Set(['round_started', 'turn_started', 'turn_ended']);

/** The round a check was rolled in, from the entries around it: the view that came with it may already be a round ahead. */
export function roundOf(logs: LogEntry[], seq: number): number | null {
  let before: number | null = null, after: number | null = null, afterSeq = Infinity, beforeSeq = -1;
  for (const e of logs) {
    const n = e.data.round;
    if (typeof n !== 'number' || !ROUND.has(e.kind)) continue;
    if (e.seq < seq && e.seq > beforeSeq) { before = n; beforeSeq = e.seq; }
    if (e.seq > seq && e.seq < afterSeq) { after = e.kind === 'round_started' ? n - 1 : n; afterSeq = e.seq; }
  }
  return before ?? after;
}

export interface Roll { seq: number; round: number | null; actor: string; target: string | null; still: boolean }

/** The rolls of the stage in the server's order. `still`: no motion (physical dice, reduced motion). */
export function stageRolls(logs: LogEntry[], start: number, still: boolean): Roll[] {
  return publicChecks(logs, start, NONE).map((e) => {
    const d = e.data;
    const on = typeof d.against === 'string' ? d.against : typeof d.on === 'string' ? d.on : null;
    return { seq: e.seq, round: roundOf(logs, e.seq), actor: String(d.actor ?? ''), target: on, still: still || d.source === 'physical' };
  });
}

// ------------------------------------------------------------------ the tempo

export interface Slot extends Omit<Roll, 'still'> {
  /** when it appeared; when its result landed (planned until `landed`) */
  from: number; due: number; landed: boolean;
  /** put up as a finished line: the game had already gone on */
  line: boolean;
}

export interface Stage {
  /** a shared map is on this page and shows the rolls after `start` */
  open: boolean; start: number;
  /** what stands on the map now, oldest first; the last one is the current roll */
  slots: Slot[];
  started: ReadonlySet<number>; landed: ReadonlySet<number>;
  /** the newest roll known, when it came, and the newest one of the commands before it */
  top: number; since: number; left: number;
  /** the player has opened this roll on a card of this page: the ones before it need no more waiting */
  want: number;
  /** no shared map here (a phone): the viewer's own roll whose dice are still falling on their card */
  hand?: number;
}

export const CLOSED: Stage = { open: false, start: 0, slots: [], started: NONE, landed: NONE, top: 0, since: 0, left: 0, want: 0 };

/**
 * One step of the stage at the time `now`: what stands on the map and when to look again (null = nothing to wait for).
 * `event`: a story text or the end of the game waits for these dice. `room`: the lines this field has place for.
 */
export function advance(s: Stage, rolls: Roll[], now: number, event = false, room = MAX_LINES): { stage: Stage; wake: number | null } {
  const last = rolls.length ? rolls[rolls.length - 1] : null;
  let { slots, started, landed, top, since, left } = s;
  if (last && last.seq > top) { left = top; top = last.seq; since = now; }
  // a scene left behind takes its rolls out of the list: nothing of them stays over the new map
  if (slots.some((x) => !rolls.some((r) => r.seq === x.seq))) slots = slots.filter((x) => rolls.some((r) => r.seq === x.seq));
  const behind = (r: { seq: number; round: number | null }) => r.seq <= left || r.seq < s.want || (event && r.seq < top)
    || (r.round !== null && last !== null && last.round !== null && r.round < last.round);
  let wake: number | null = null;
  for (;;) {
    const cur = slots.length ? slots[slots.length - 1] : null;
    const next = rolls.find((r) => !started.has(r.seq)) ?? null;
    if (cur && !cur.landed) {
      // an entry that was missed until now belongs before the roll in motion: that roll starts again after it
      if (next && next.seq < cur.seq) {
        slots = slots.slice(0, -1);
        started = new Set([...started].filter((q) => q !== cur.seq));
        continue;
      }
      if (now < cur.due && !behind(cur)) { wake = cur.due; break; }
      slots = [...slots.slice(0, -1), { ...cur, due: now, landed: true }];
      landed = new Set(landed).add(cur.seq);
      continue;
    }
    if (next) {
      const free = cur ? cur.due + (behind(cur) ? STEP_MS : RESULT_MS) : now;
      if (now < free) { wake = free; break; }
      // the lines of this round stay as the story of the exchange; older ones leave once they were readable long enough
      let keep = slots.filter((x) => x.round === next.round || now - x.due < READ_MS);
      while (keep.length > room && now - keep[0].due >= READ_MS) keep = keep.slice(1);
      if (keep.length > room) { wake = keep[0].due + READ_MS; break; }
      const line = behind(next);
      slots = [...keep, { seq: next.seq, round: next.round, actor: next.actor, target: next.target, from: now,
        due: line || next.still ? now : now + TUMBLE_MS, landed: false, line }];
      started = new Set(started).add(next.seq);
      continue;
    }
    if (!cur) break;
    const end = cur.due + (event ? RESULT_MS : READ_MS);
    if (now < end) { wake = end; break; }
    slots = [];
  }
  const same = slots === s.slots && started === s.started && landed === s.landed && top === s.top && left === s.left;
  return { stage: same ? s : { ...s, slots, started, landed, top, since, left }, wake };
}

/** The first check whose dice have not landed on this page's map yet; Infinity = everything that happened is shown. */
export function cutOf(logs: LogEntry[], s: Stage): number {
  if (!s.open) return s.hand ?? Infinity;
  const waiting = publicChecks(logs, s.start, s.landed);
  return waiting.length ? waiting[0].seq : Infinity;
}

/**
 * The results (results.tsx, one per action) whose dice have landed: what a card next to the shared map may already tell.
 * One answer of the server carries the hero's blow and every enemy's reply; without this the card would list the replies
 * while the map still shows the blow. A strike is judged by its check: its `turn_started` and `attack` come earlier in
 * the log, right after the roll before it.
 */
export function toldBeats<B extends { id: number; check: LogEntry | null }>(beats: B[], cut: number): B[] {
  return cut === Infinity ? beats : beats.filter((b) => (b.check?.seq ?? b.id) < cut);
}

// ------------------------------------------------------------------ health follows the dice

/**
 * The view with the health and the fallen figures as they were before the check `cut`: every pending damage or heal
 * carries the value after it, so the first pending one of a figure gives the value before. Only what is drawn changes:
 * nobody is ever shown as fallen who is not (a control is never withdrawn), turns and answers stay the server's.
 */
export function stagedView<V extends GameView>(view: V, logs: LogEntry[], cut: number): V {
  if (cut === Infinity) return view;
  const before = new Map<string, { hp?: number; up?: boolean }>();
  for (const e of logs) {
    if (e.seq < cut) continue;
    const id = e.data.target ?? e.data.character;
    if (typeof id !== 'string') continue;
    if ((e.kind === 'damage' || e.kind === 'heal') && !before.has(id)) {
      const after = Number(e.data.hp), n = Number(e.data.amount ?? 0);
      if (Number.isFinite(after) && Number.isFinite(n)) before.set(id, { hp: e.kind === 'damage' ? after + n : after - n, up: e.kind === 'damage' });
    } else if (e.kind === 'death') before.set(id, { ...before.get(id), up: true });
  }
  if (!before.size) return view;
  let changed = false;
  const fix = <C extends CharView>(c: C): C => {
    const b = before.get(c.id);
    if (!b) return c;
    const hp = b.hp ?? c.hp, alive = c.alive || !!b.up;
    if (hp === c.hp && alive === c.alive) return c;
    changed = true;
    return { ...c, hp, alive };
  };
  const out: V = { ...view, heroes: view.heroes.map(fix), enemies: view.enemies.map(fix), npcs: view.npcs.map(fix) };
  if (view.me) out.me = fix(view.me);
  if (view.mine) out.mine = Object.fromEntries(Object.entries(view.mine).map(([k, m]) => [k, fix(m)]));
  return changed ? out : view;
}

/** A finished game whose last dice have not landed: nothing says yet that it is over, and nobody has a turn any more. */
export function beforeTheEnd<V extends GameView>(view: V): V {
  return view.outcome ? { ...view, outcome: null, turn: { ...view.turn, active: null } } : view;
}

// ------------------------------------------------------------------ where the panel stands

export interface Box { x: number; y: number; w: number; h: number }
export const PLACES = ['bottom', 'top', 'bottom-left', 'bottom-right', 'top-left', 'top-right'] as const;
export type Place = (typeof PLACES)[number];

/** How many lines fit above the current card on a field `h` px high with `em` px text (publicRolls.css has a short card
 * for fields below 300 px): a small field shows fewer lines at a time, never a card that is cut off. */
export function roomFor(h: number, em: number): number {
  return Math.max(1, Math.min(MAX_LINES, Math.floor(((h * 0.92) / em - (h < 300 ? 7 : 11)) / 2.1)));
}

/** The place that hides neither who rolls nor whom, then the fewest other figures; it does not move without a reason. */
export function placeFor(field: { w: number; h: number }, panel: { w: number; h: number }, fighters: Box[], others: Box[], now: Place): Place {
  const gap = field.h * 0.04;
  const covers = (p: Place, b: Box) => {
    const x = p.endsWith('left') ? gap : p.endsWith('right') ? field.w - panel.w - gap : (field.w - panel.w) / 2;
    const y = p.startsWith('top') ? gap : field.h - panel.h - gap;
    return b.x < x + panel.w && b.x + b.w > x && b.y < y + panel.h && b.y + b.h > y;
  };
  const cost = (p: Place, i: number) => 100 * fighters.filter((b) => covers(p, b)).length + 10 * others.filter((b) => covers(p, b)).length + (p === now ? 0 : 3) + i;
  return PLACES.map((p, i) => [cost(p, i), p] as const).sort((a, b) => a[0] - b[0])[0][1];
}

// ------------------------------------------------------------------ the page's one stage

let stage: Stage = CLOSED;
const listeners = new Set<() => void>();
function put(next: Stage) {
  if (next === stage) return;
  stage = next;
  listeners.forEach((f) => f());
}

export const rollStage = {
  get: () => stage,
  subscribe: (f: () => void) => { listeners.add(f); return () => { listeners.delete(f); }; },
  open: (start: number) => put({ ...CLOSED, open: true, start }),
  close: () => put(CLOSED),
  /** A page without a shared map throws the viewer's own dice on their card: until they land (null) it holds the rest back too. */
  hold: (seq: number | null) => { if (!stage.open && (stage.hand ?? null) !== seq) put(seq === null ? CLOSED : { ...CLOSED, hand: seq }); },
  /** Bring the stage to `now`; returns when to look again. */
  run(rolls: Roll[], now: number, event: boolean, room: number): number | null {
    const r = advance(stage, rolls, now, event, room);
    put(r.stage);
    return r.wake;
  },
  /** A card of this page stands at this roll. One that came together with the rolls is only a card; one that was opened
   * later means that the player pressed «next» and does not want to wait for the rolls before it. */
  want(seq: number, now = performance.now()) {
    if (stage.open && seq > stage.want && now - stage.since > 250) put({ ...stage, want: seq });
  },
};

export const useRollStage = (): Stage => useSyncExternalStore(rollStage.subscribe, rollStage.get, rollStage.get);

/** The first check this page's shared map has not shown yet (Infinity: nothing is pending, or no shared map here). */
export function useStageCut(logs: LogEntry[]): number {
  const s = useRollStage();
  return useMemo(() => cutOf(logs, s), [logs, s]);
}

/** The log a page may already tell: up to the first check whose dice have not landed on its shared map (else all of it). */
export function useShownLogs(logs: LogEntry[]): LogEntry[] {
  const cut = useStageCut(logs);
  return useMemo(() => (cut === Infinity ? logs : logs.filter((e) => e.seq < cut)), [logs, cut]);
}

/** `toldBeats` of this page: all of them where it has no shared map (a phone). */
export function useToldBeats<B extends { id: number; check: LogEntry | null }>(beats: B[], logs: LogEntry[]): B[] {
  const cut = useStageCut(logs);
  return useMemo(() => toldBeats(beats, cut), [beats, cut]);
}

/** Dice stand on this page's shared map or are about to: a story text waits for them. */
export function useDiceBusy(logs: LogEntry[]): boolean {
  const { slots } = useRollStage(), cut = useStageCut(logs);
  return cut !== Infinity || slots.length > 0;
}

/** A talk goes on with its check: until the dice land on this page's shared map it stays where the player left it, and
 * `waiting` says so (nothing on the old step may be answered). Without any dice in motion the talk goes on at once. */
export function useAfterDice<T>(now: T, logs: LogEntry[]): { told: T; waiting: boolean } {
  const cut = useStageCut(logs), waiting = cut !== Infinity;
  const [told, setTold] = useState<Told<T>>({ v: now, top: -1, before: now });
  if (!waiting && told.v !== now) setTold(tell(told, now, logs));          // adjusted during render: never a frame behind
  return { told: waiting ? toldAt(told, cut) : now, waiting };
}

/** What a page has told: `v` with the log up to `top`, and what stood there `before` that log grew. */
export interface Told<T> { v: T; top: number; before: T }
export function tell<T>(told: Told<T>, now: T, logs: LogEntry[]): Told<T> {
  const top = logs.reduce((m, e) => Math.max(m, e.seq), -1);
  return { v: now, top, before: top > told.top ? told.v : told.before };
}
/** A phone takes its dice in hand (`hold`) only when the card of the roll is drawn, one render after the answer has come
 * with it: what is told while they fall is the last thing told BEFORE that roll, not the answer itself. */
export const toldAt = <T>(told: Told<T>, cut: number): T => (told.top >= cut ? told.before : told.v);

/** The view a page draws: health, fallen figures and the end of the game follow the dice on its shared map. */
export function useShown<V extends GameView | null>(view: V, logs: LogEntry[]): V {
  const cut = useStageCut(logs);
  return useMemo(() => (view && cut !== Infinity ? beforeTheEnd(stagedView(view, logs, cut)) : view), [view, logs, cut]) as V;
}

/** A check whose dice this page shows on its shared map: true until they land there, false afterwards; null = shown here itself. */
export function useAwaited(entry: LogEntry, logs: LogEntry[]): boolean | null {
  const s = useRollStage();
  return useMemo(() => {
    if (!s.open || !publicChecks(logs, s.start, NONE).some((e) => e.seq === entry.seq)) return null;
    return !s.landed.has(entry.seq);
  }, [s, logs, entry.seq]);
}
