/**
 * 0.3.0 rework §2/§3.1 (U06, U18, U32): ONE presentation of what the server confirmed, in the order it happened.
 *
 * The engine already writes an ordered, audience-filtered log (`seq`): «hero attacks → check → damage → turn of the
 * skeleton → it attacks → check → damage». `buildBeats` cuts that stream into beats — one actor doing one thing and
 * its consequences — and `ResultQueue` shows them one by one: the hero's result stays until «Понятно» before the
 * enemy's turn is shown, whatever the server already computed in the same answer. Nothing is inferred from a changed
 * HP bar: every line comes from a log entry (damage carries the HP after and the max; before = after + amount).
 * Small actions without consequence get a short non-blocking reaction; the journal keeps everything.
 *
 * Idempotent by `seq`: a repeated REST/WS delivery or a reconnect never replays a beat, and an unread one survives a
 * tab switch, a reload and a reconnect (F04: the state is kept per playthrough + viewer, see resultQueue.ts).
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useT } from '../i18n';
import { charName, logLine, type NameOf } from './panels';
import { CheckResult, Die, reduced } from './rolls';
import { acknowledge as acknowledge_, initialState, loadState, maxSeq, saveState, staleFor, storageKey, unreadBeats, withSaved, type QueueState } from './resultQueue';
import type { GameView, LogEntry } from './types';

type T = ReturnType<typeof useT>;

export interface Beat {
  /** first seq of the beat (stable key) */
  id: number;
  actor: string | null;
  side: 'hero' | 'enemy' | 'world';
  kind: 'attack' | 'check' | 'action' | 'enemy_turn' | 'world';
  check: LogEntry | null;
  entries: LogEntry[];
}

/** Entries that close the current beat and are not shown themselves. */
const CLOSE = new Set(['round_started', 'end_turn', 'turn_ended', 'started', 'scene_entered', 'pause_ended', 'ack',
  'narrative_done', 'transition', 'transition_proposed', 'transition_declined', 'transition_cancelled', 'combat_started']);
/** Entries that begin a new action of a character. */
const START = new Set(['interact_attempt', 'ability', 'item_used', 'revive_attempt', 'equipped', 'unequipped', 'item_taken']);
/** Consequences: attached to the current beat. */
const CONSEQ = new Set(['damage', 'heal', 'death', 'item_gained', 'interaction_result', 'interact_failed', 'revived', 'revive_failed',
  'buff_applied', 'debuff_applied', 'status_resisted', 'status_ended', 'trap_triggered', 'trap_found', 'trap_save', 'quest_started',
  'quest_progress', 'quest_done', 'quest_failed', 'quest_rewarded', 'item_delivered', 'item_removed', 'enemy_out_of_reach', 'combat_ended', 'event', 'event_save', 'narrate',
  'enemy_moved', 'item_used_up', 'outcome', 'interacted', 'encounter_spawned', 'enemy_spotted', 'world_refused', 'dialogue_already_done']);

const actorOf = (e: LogEntry): string | null => {
  const d = e.data;
  for (const k of ['attacker', 'actor', 'hero', 'character']) if (typeof d[k] === 'string') return d[k] as string;
  return null;
};

/** Cut the ordered log (entries with seq > since) into beats. Pure: the same log gives the same beats. */
export function buildBeats(logs: LogEntry[], since: number, enemyIds: (id: string) => boolean): Beat[] {
  const out: Beat[] = [];
  let cur: Beat | null = null;
  const close = () => {
    if (cur && (cur.check || cur.entries.length)) out.push(cur);
    cur = null;
  };
  const open = (e: LogEntry, kind: Beat['kind'], actor: string | null): Beat => {
    close();
    const side: Beat['side'] = actor == null ? 'world' : enemyIds(actor) ? 'enemy' : 'hero';
    cur = { id: e.seq, actor, side, kind, check: null, entries: [] };
    return cur;
  };
  const sorted = [...logs].filter((e) => e.seq > since).sort((a, b) => a.seq - b.seq);
  for (const e of sorted) {
    const k = e.kind;
    if (CLOSE.has(k)) { close(); continue; }
    if (k === 'turn_started') {
      const who = typeof e.data.character === 'string' ? e.data.character : null;
      close();
      if (who && e.data.side === 'enemies') open(e, 'enemy_turn', who);
      continue;
    }
    if (k === 'moved') { if (cur && (cur as Beat).actor !== e.data.hero) close(); continue; }
    if (k === 'attack') {
      const a = actorOf(e);
      const c = cur as Beat | null;
      if (c && c.kind === 'enemy_turn' && c.actor === a && !c.check) { c.kind = 'attack'; c.entries.push(e); continue; }
      open(e, 'attack', a).entries.push(e);
      continue;
    }
    if (k === 'check') {
      const a = actorOf(e);
      const c = cur as Beat | null;
      if (c && !c.check && c.actor === a) { c.check = e; if (c.kind === 'action' || c.kind === 'enemy_turn') c.kind = c.kind === 'enemy_turn' ? 'attack' : 'check'; continue; }
      open(e, 'check', a).check = e;
      continue;
    }
    if (START.has(k)) {
      const a = actorOf(e);
      const c = cur as Beat | null;
      // an enemy's ability inside its own turn stays in that turn's beat
      if (c && c.kind === 'enemy_turn' && c.actor === a) { c.entries.push(e); continue; }
      open(e, 'action', a).entries.push(e);
      continue;
    }
    if (CONSEQ.has(k)) {
      if (!cur) open(e, 'world', null);
      (cur as unknown as Beat).entries.push(e);
      continue;
    }
    // dialogue_*, check_pending, event checks, debug, … : not a result by themselves (their own panels show them)
  }
  close();
  return out;
}

/** A beat that only reports a minor change (an item put on, a door simply opened): a short reaction, not a card. */
export function isMinor(b: Beat): boolean {
  if (b.check || b.kind === 'enemy_turn' || b.kind === 'attack') return false;
  const big = new Set(['damage', 'heal', 'death', 'item_gained', 'quest_started', 'quest_progress', 'quest_done', 'quest_failed',
    'quest_rewarded', 'event', 'narrate', 'trap_triggered', 'revived', 'revive_failed', 'item_delivered', 'item_removed', 'enemy_out_of_reach', 'combat_ended', 'outcome', 'encounter_spawned']);
  // a take names its item itself (`item_gained` with `told`): that gain is not a reward of its own
  if (b.entries.some((e) => big.has(e.kind) && !(e.kind === 'item_gained' && e.data.told))) return false;
  if (b.entries.some((e) => (e.kind === 'interaction_result' || e.kind === 'interact_failed') && typeof e.data.text === 'string' && e.data.text)) return false;
  return true;
}

/** Whether this viewer should see the beat as a result card (own heroes, attacks on them, things of the world). */
export function concernsMe(b: Beat, heroIds: string[]): boolean {
  if (b.actor && heroIds.includes(b.actor)) return true;
  if (b.side === 'world') return true;
  return b.entries.some((e) => ['target', 'hero', 'against', 'on'].some((k) => typeof e.data[k] === 'string' && heroIds.includes(e.data[k] as string)))
    || (!!b.check && ['against', 'on', 'target'].some((k) => typeof b.check!.data[k] === 'string' && heroIds.includes(b.check!.data[k] as string)));
}

/** The lines of a beat: HP before→after for damage/heal, the author's text for reads and finds, the rest from logLine. */
export function beatLines(view: GameView, b: Beat, nameOf: NameOf, t: T): { lines: string[]; texts: string[] } {
  const who = (e: LogEntry) => {
    const names = (e.data.who_names as Record<string, string> | undefined) ?? {};
    const id = String(e.data.target ?? e.data.character ?? '');
    return names[id] ?? charName(view, id);
  };
  const lines: string[] = [], texts: string[] = [];
  for (const e of b.entries) {
    if (e.kind === 'attack' || e.kind === 'interacted' && b.entries.some((x) => x.kind === 'interaction_result')) continue;
    if (e.kind === 'damage' || e.kind === 'heal') {
      const n = Number(e.data.amount ?? 0), after = Number(e.data.hp ?? 0);
      const before = e.kind === 'damage' ? after + n : after - n;
      if (e.kind === 'heal' && n === 0) continue;
      lines.push(t(e.kind === 'damage' ? 'result.damage' : 'result.heal', { who: who(e), n, from: before, to: after }));
      continue;
    }
    if (e.kind === 'enemy_moved') { lines.push(t('result.enemy_moved', { who: charName(view, String(e.data.enemy ?? e.data.character ?? b.actor ?? '')) })); continue; }
    if ((e.kind === 'interaction_result' || e.kind === 'interact_failed' || e.kind === 'narrate') && typeof e.data.text === 'string' && e.data.text) {
      texts.push(e.data.text);
      if (e.kind === 'narrate') continue;
      if (e.kind === 'interaction_result' && e.data.nothing_visible) continue;
    }
    // a portable object picked up by its «take» interaction: the item is named here (no `item_taken` line tells it)
    const told = e.kind === 'item_gained' && e.data.told && !b.entries.some((x) => x.kind === 'item_taken');
    const l = logLine(view, told ? { ...e, data: { ...e.data, told: false } } : e, nameOf, t);
    if (l && !lines.includes(l)) lines.push(l);
  }
  return { lines, texts };
}

function beatTitle(view: GameView, b: Beat, t: T): string {
  const a = b.actor ? charName(view, b.actor) : '';
  const atk = b.entries.find((e) => e.kind === 'attack');
  if (atk) return t('result.attacks', { a, b: charName(view, String(atk.data.target ?? '')) });
  if (b.kind === 'enemy_turn') return t('result.enemy_turn', { name: a });
  if (b.kind === 'world') return t('result.world');
  return a;
}

export function BeatCard({ view, beat, nameOf, action, logs, heroIds = [] }: { view: GameView; beat: Beat; nameOf: NameOf; action: React.ReactNode; logs: LogEntry[]; heroIds?: string[] }) {
  const t = useT();
  // the viewer's own digital roll is thrown on the card once (reduced motion: shown still); the result is the same
  const [settled, setSettled] = useState(false);
  const own = !!beat.check && heroIds.includes(String(beat.check.data.actor ?? ''));
  const animate = own && beat.check?.data.source !== 'physical' && !settled && !reduced();
  const { lines, texts } = beatLines(view, beat, nameOf, t);
  const enemy = beat.side === 'enemy';
  const nothing = !beat.check && lines.length === 0 && texts.length === 0;
  return (
    <section className={`beat-card beat-${beat.side} beat-${beat.kind}`} data-testid="beat-card" data-beat={beat.id} data-side={beat.side}
      data-own={beat.actor && heroIds.includes(beat.actor) ? '1' : '0'} aria-live="polite">
      <div className="beat-head">
        {enemy && <span className="beat-badge" aria-hidden="true">!</span>}
        <strong className="beat-title" data-testid="beat-title">{beatTitle(view, beat, t)}</strong>
        <span className="beat-action">{action}</span>
      </div>
      {beat.check && <CheckResult view={view} entry={beat.check} logs={logs} nameOf={nameOf} compact={!own} lines={lines}
        against={enemy} animate={animate} onSettled={() => setSettled(true)} />}
      {!beat.check && lines.length > 0 && <ul className="roll-fx beat-lines" data-testid="beat-lines">{lines.map((l) => <li key={l}>{l}</li>)}</ul>}
      {texts.map((x, i) => <blockquote key={i} className="beat-text" data-testid="beat-text">{x}</blockquote>)}
      {nothing && <p className="muted beat-nothing" data-testid="beat-nothing">{t('result.nothing')}</p>}
    </section>
  );
}

/** A beat with nothing to tell: a minor one without lines that is not an answer to the player's own search/read
 * (where «nothing new» IS the result). A step that only revealed a cell is not announced. */
export function silent(view: GameView, b: Beat, nameOf: NameOf, t: T): boolean {
  if (!isMinor(b)) return false;
  if (b.entries.some((e) => e.kind === 'interaction_result' || e.kind === 'interact_failed')) return false;
  const { lines, texts } = beatLines(view, b, nameOf, t);
  return lines.length === 0 && texts.length === 0;
}

export interface ResultQueueHandle {
  /** the beats to show, in order (a superseded minor reaction is left out) */
  shown: Beat[];
  /** the player read this beat (local only: never a game command) */
  acknowledge: (b: Beat) => void;
}

/**
 * F04: the result queue state of one viewer, held by the panel that stays mounted (not by the tab that shows the
 * card) and persisted per playthrough + viewer (resultQueue.ts): a tab switch, a reload or a reconnect keeps the
 * unread results, and a result once acknowledged never comes back.
 */
export function useResultQueue(pid: string, who: string, view: GameView | null, logs: LogEntry[], heroIds: string[], nameOf: NameOf,
  cursor: { seq: number | null; epoch: number } = { seq: null, epoch: 0 }): ResultQueueHandle {
  const t = useT();
  const key = storageKey(pid, who);
  const [st, setSt] = useState<{ key: string; q: QueueState; epoch: number }>(() => ({ key, q: initialState(loadState(key), logs), epoch: cursor.epoch }));
  let q = st.q;
  if (st.key !== key) {
    q = initialState(loadState(key), logs);
    setSt({ key, q, epoch: cursor.epoch });
  } else if (staleFor(q, cursor.seq, st.epoch !== cursor.epoch)) {
    // F09: the server's seq numbers started over (resume): open the queue again after what the client has now
    q = { v: 1, start: st.epoch !== cursor.epoch ? maxSeq(logs) : Math.min(cursor.seq ?? 0, maxSeq(logs)), seen: [], saved: [] };
    setSt({ key, q, epoch: cursor.epoch });
  }
  const enemyList = view?.enemies;
  const enemies = useMemo(() => new Set((enemyList ?? []).map((e) => e.id)), [enemyList]);
  const start = q.start;
  const live = useMemo(() => buildBeats(logs, start, (id) => enemies.has(id) || id.startsWith('enc')), [logs, start, enemies]);
  // a minor reaction gives way to the next result at once (the player already acted again): only the newest minor one
  // and every real result (they wait for «Понятно») stay in the queue
  const unread = useMemo(() => (view ? unreadBeats(q, live, (b) => concernsMe(b, heroIds) && !silent(view, b, nameOf, t)) : []),
    [q, live, heroIds, view, nameOf, t]);
  const shown = useMemo(() => unread.filter((b, i) => i === unread.length - 1 || !isMinor(b)), [unread]);
  // the unread beats are copied into the saved state (a reload has no log to rebuild them from)
  // (the React state keeps start + seen; the stored copy carries the unread beats as well)
  useEffect(() => {
    if (st.key === key) saveState(key, withSaved(st.q, shown));
  }, [shown, key, st]);
  const acknowledge = useCallback((b: Beat) => {
    setSt((cur) => {
      const next = acknowledge_(cur.q, b);
      saveState(cur.key, next);
      return { ...cur, q: next };
    });
  }, []);
  return { shown, acknowledge };
}

/** The ordered queue of results for the player's own device (phone or solo PC); its state comes from useResultQueue. */
export function ResultQueue({ view, logs, heroIds, nameOf, waiting, queue }: { view: GameView; logs: LogEntry[]; heroIds: string[]; nameOf: NameOf; waiting: boolean; queue: ResultQueueHandle }) {
  const t = useT();
  const { shown, acknowledge } = queue;
  const cur = shown[0] ?? null;
  const curId = cur?.id ?? null;
  const minor = !!cur && isMinor(cur);
  // a minor reaction disappears by itself (and with the next action); a real result waits for «Понятно». Keyed by the
  // beat's id: a new view rebuilds the beat objects, which must not restart the timer (the reaction would never go)
  const curRef = useRef(cur);
  useEffect(() => { curRef.current = cur; });
  useEffect(() => {
    if (curId == null || !minor) return;
    const id = window.setTimeout(() => { if (curRef.current?.id === curId) acknowledge(curRef.current); }, 3500);
    return () => window.clearTimeout(id);
  }, [curId, minor, acknowledge]);
  if (!cur) {
    return waiting ? (
      <section className="roll-card waiting" data-testid="roll-waiting" role="status" aria-live="polite">
        <span className="dice-row"><Die value={null} rolling /><Die value={null} rolling /></span>
        <span>{t('roll.waiting')}</span>
      </section>
    ) : null;
  }
  const next = () => acknowledge(cur);
  if (minor) {
    const { lines } = beatLines(view, cur, nameOf, t);
    return (
      <section className="act-feedback" data-testid="action-feedback" role="status" aria-live="polite" onClick={next}>
        <span className="act-feedback-mark" aria-hidden="true">✓</span>
        <ul>{(lines.length ? lines : [t('result.nothing')]).map((l) => <li key={l}>{l}</li>)}</ul>
      </section>
    );
  }
  return (
    <BeatCard key={cur.id} view={view} beat={cur} nameOf={nameOf} logs={logs} heroIds={heroIds}
      action={<button className="roll-next primary" onClick={next} data-testid="roll-next">
        {shown.length > 1 ? t('roll.next', { n: shown.length - 1 }) : t('roll.ok')}
      </button>} />
  );
}
