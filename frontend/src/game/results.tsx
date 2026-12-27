/**
 * 0.3.0 rework §2/§3.1 (U06, U18, U32), 0.3.3 U2: ONE presentation of what the server confirmed, in the order it happened.
 *
 * The engine already writes an ordered, audience-filtered log (`seq`): «hero attacks → check → damage → turn of the
 * skeleton → it attacks → check → damage». `buildBeats` cuts that stream into beats — one actor doing one thing and
 * its consequences — and `ResultQueue` shows the newest delivery of them in ONE card: the hero's own dice first, what
 * the enemies did about it below once the dice have landed, one «Got it». Nothing is inferred from a changed HP bar:
 * every line comes from a log entry (damage carries the HP after and the max; before = after + amount). Small actions
 * without consequence get a short non-blocking reaction; the journal keeps everything.
 *
 * Idempotent by `seq`: a repeated REST/WS delivery or a reconnect never replays a beat, and the open card survives a
 * tab switch, a reload and a reconnect (F04: the state is kept per playthrough + viewer, see resultQueue.ts).
 */
import { useCallback, useEffect, useLayoutEffect, useMemo, useState } from 'react';
import { useT } from '../i18n';
import { charName, logLine, type NameOf } from './panels';
import { CheckResult, Die, isContest, reduced } from './rolls';
import { closeUpTo, currentBeats, initialState, lastSeq, loadState, maxSeq, saveState, staleFor, storageKey, withSaved, type QueueState } from './resultQueue';
import { rollStage, sceneFrom, useFarCut, useRollStage, useToldBeats } from './rollStage';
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
  /** the delivery it came with (LogEntry.batch of its newest entry) */
  batch?: number;
}

/** Entries that close the current beat and are not shown themselves. */
const CLOSE = new Set(['round_started', 'end_turn', 'turn_ended', 'started', 'scene_entered', 'pause_ended', 'ack',
  'narrative_done', 'transition', 'transition_proposed', 'transition_declined', 'transition_cancelled', 'combat_started', 'spar_started', 'spar_over']);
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
    if (cur && (cur.check || cur.entries.length)) out.push({ ...cur, batch: Math.max(0, ...[cur.check, ...cur.entries].map((e) => e?.batch ?? 0)) });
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
    if (k === 'area_revealed') { (cur as Beat | null)?.entries.push(e); continue; }     // what the hero's own action opened; no card of its own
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
export function beatLines(view: GameView, b: Beat, nameOf: NameOf, t: T, named?: string): { lines: string[]; texts: string[] } {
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
      if (named && e.kind === 'damage' && named === String(e.data.target ?? e.data.character ?? '')) { lines.push(t('result.line_damage', { n, from: before, to: after })); continue; }
      lines.push(t(e.kind === 'damage' ? 'result.damage' : 'result.heal', { who: who(e), n, from: before, to: after }));
      continue;
    }
    // a blow says it all: that the enemy walked up first is seen on the map and stays in the journal (V14: room for the outcome)
    if (e.kind === 'enemy_moved' && b.entries.some((x) => x.kind === 'attack')) continue;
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

/** The dice of a result are thrown on the personal screen once: a tab switch or a reload shows them lying still. */
const THROWN = new Set<string>();

/** One more result of the same delivery (an enemy's answer, what the world did): its numbers in a line, no dice. */
function BeatLine({ view, beat, nameOf }: { view: GameView; beat: Beat; nameOf: NameOf }) {
  const t = useT();
  const d = beat.check?.data;
  const ok = !!d?.success, foe = beat.side === 'enemy';
  const blow = beat.entries.find((e) => e.kind === 'attack');
  const { lines, texts } = beatLines(view, beat, nameOf, t, blow && beat.actor ? String(blow.data.target ?? '') : undefined);     // the line has named the one who was struck
  const verdict = !d ? '' : t(blow ? (ok ? 'result.line_hit' : 'result.line_miss') : ok ? 'roll.success' : 'roll.fail');
  return (
    <li className={`beat-line beat-${beat.side}`} data-testid="beat-line" data-beat={beat.id} data-side={beat.side}>
      <strong>{blow && beat.actor ? t('result.line_attack', { a: charName(view, beat.actor), b: charName(view, String(blow.data.target ?? '')) }) : beatTitle(view, beat, t)}</strong>
      {d && (isContest(d) ? <span data-testid="beat-line-roll">{t('roll.contest_total', { total: Number(d.total) })}</span>
        : <span className={(foe ? !ok : ok) ? 'ok' : 'err'} data-testid="beat-line-roll">{t('result.roll', { total: Number(d.total), target: Number(d.target) })}, {verdict}</span>)}
      {lines.map((l) => <span key={l}>{l}</span>)}
      {texts.map((x, i) => <em key={i} data-testid="beat-text">{x}</em>)}
    </li>
  );
}

/** Everything one delivery told this viewer, in one card with one button. */
export function BeatCard({ view, beats, nameOf, action, logs, heroIds = [] }: { view: GameView; beats: Beat[]; nameOf: NameOf; action: React.ReactNode; logs: LogEntry[]; heroIds?: string[] }) {
  const t = useT();
  const beat = beats[0];
  // the viewer's own digital roll is thrown on the card once (reduced motion: shown still); the result is the same. A card
  // kept over a reload is not in this page's log: its dice fell before
  const own = !!beat.check && heroIds.includes(String(beat.check.data.actor ?? ''));
  const throwKey = `${view.id}:${beat.check?.seq ?? ''}`;
  const [animate] = useState(() => own && beat.check?.data.source !== 'physical' && !THROWN.has(throwKey) && !reduced() && logs.some((e) => e.seq === beat.check!.seq));
  const [settled, setSettled] = useState(!animate);
  useEffect(() => { if (own) THROWN.add(throwKey); }, [own, throwKey]);
  const inHand = settled ? null : beat.check?.seq ?? null;       // no shared map (a phone): its health waits for these dice
  useLayoutEffect(() => { rollStage.hold(inHand); return () => rollStage.hold(null); }, [inHand]);
  const { lines, texts } = beatLines(view, beat, nameOf, t);
  const more = useToldBeats(beats, logs).slice(1);     // U3: next to the shared map an answer is told when its dice have landed there
  const enemy = beat.side === 'enemy';
  const nothing = !beat.check && lines.length === 0 && texts.length === 0;
  return (
    <section className={`beat-card beat-${beat.side} beat-${beat.kind}`} data-testid="beat-card" data-beat={beat.id} data-side={beat.side} data-count={beats.length}
      data-own={beat.actor && heroIds.includes(beat.actor) ? '1' : '0'} aria-live="polite">
      <div className="beat-head">
        {enemy && <span className="beat-badge" aria-hidden="true">!</span>}
        <strong className="beat-title" data-testid="beat-title">{beatTitle(view, beat, t)}</strong>
        <span className="beat-action">{action}</span>
      </div>
      {beat.check && <CheckResult view={view} entry={beat.check} logs={logs} nameOf={nameOf} compact={!own} lines={lines}
        against={enemy} animate={animate && !settled} onSettled={() => setSettled(true)} />}
      {!beat.check && lines.length > 0 && <ul className="roll-fx beat-lines" data-testid="beat-lines">{lines.map((l) => <li key={l}>{l}</li>)}</ul>}
      {texts.map((x, i) => <blockquote key={i} className="beat-text" data-testid="beat-text">{x}</blockquote>)}
      {nothing && <p className="muted beat-nothing" data-testid="beat-nothing">{t('result.nothing')}</p>}
      {/* the answer of the others waits for the hero's own dice */}
      {settled && more.length > 0 && <ol className="beat-more" data-testid="beat-more">{more.map((b) => <BeatLine key={b.id} view={view} beat={b} nameOf={nameOf} />)}</ol>}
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
  /** what the card shows, in order: the results of the newest delivery that concerns this viewer */
  shown: Beat[];
  /** the player read the card (local only: never a game command) */
  close: () => void;
  /** the newest thing this viewer knows (the log, or a card kept over a reload) */
  end: number;
  /** the viewer's own next action: what was known before it (up to `seq`) is history */
  moveOn: (seq: number) => void;
}

/**
 * The state of the information card of one viewer, held by the panel that stays mounted (not by the tab that shows the
 * card) and persisted per playthrough + viewer (resultQueue.ts): the open card survives a tab switch, a reload and a
 * reconnect, an older one never comes back.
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
  } else if (staleFor(q, cursor.seq, st.epoch !== cursor.epoch, logs)) {
    // F09: the server's seq numbers started over (resume): open again after what the client has now
    q = { v: 2, start: st.epoch !== cursor.epoch ? maxSeq(logs) : Math.min(cursor.seq ?? 0, maxSeq(logs)), saved: [], at: '' };
    setSt({ key, q, epoch: cursor.epoch });
  }
  const enemyList = view?.enemies;
  const enemies = useMemo(() => new Set((enemyList ?? []).map((e) => e.id)), [enemyList]);
  // the results of a scene the party has left are history (the journal has them); a throw whose dice are still falling is
  // not finished: its card stays until they have landed
  const { hand } = useRollStage();
  const left = useMemo(() => sceneFrom(logs), [logs]);
  const start = hand !== undefined && hand <= left ? q.start : Math.max(q.start, left);
  const live = useMemo(() => buildBeats(logs, start, (id) => enemies.has(id) || id.startsWith('enc')), [logs, start, enemies]);
  const at = view ? `${view.scene?.id ?? ''}|${view.round}` : '';
  const far = useFarCut(logs);             // a phone: the strike of an enemy opens no card before the shared map has shown its dice
  const shown = useMemo(() => {
    const now = view ? currentBeats(q, live, (b) => concernsMe(b, heroIds) && !silent(view, b, nameOf, t), at) : [];
    // next to a real result a minor reaction («puts on a cloak») is noise; alone, the newest one is the reaction
    const real = now.filter((b) => !isMinor(b));
    const card = real.length ? real : now.slice(-1);
    const first = far === Infinity ? 0 : card.findIndex((b) => (b.check?.seq ?? b.id) < far || heroIds.includes(String(b.check?.data.actor ?? '')));
    return first < 0 ? [] : card.slice(first);
  }, [q, live, heroIds, view, nameOf, t, at, far]);
  // the open card is copied into the saved state (a reload has no log to rebuild it from)
  useEffect(() => {
    if (st.key === key && view) saveState(key, withSaved(st.q, shown, at));
  }, [shown, key, st, at, view]);
  const upTo = useCallback((seq: number) => {
    setSt((cur) => {
      const next = closeUpTo(cur.q, seq);
      saveState(cur.key, next);
      return next === cur.q ? cur : { ...cur, q: next };
    });
  }, []);
  const end = Math.max(maxSeq(logs), ...shown.map(lastSeq));
  // … and «Got it» closes what was told: the answer that is still in the air comes as a card of its own
  const close = useCallback(() => upTo(Math.min(end, far - 1)), [upTo, end, far]);
  return { shown, close, end, moveOn: upTo };
}

/** Commands that only answer what the game itself asked: the card about the last action stays beside them. */
export const PASSIVE_COMMANDS = new Set(['ack', 'narrative_skip_wait', 'dialogue_skip_wait', 'challenge_vote', 'challenge_refuse', 'challenge_close']);

/** The dice of the viewer's own action are in the air. The push with the news may overtake the answer to the command:
 * what it brings — the reply, the health, the sound — is held back from now on (`hold`: a throw is really due), until the
 * card of the roll takes the dice over. */
function InTheAir({ hold, after }: { hold: boolean; after: number }) {
  const t = useT();
  const [cut] = useState(hold ? after + 1 : null);
  useLayoutEffect(() => { rollStage.hold(cut); return () => rollStage.hold(null); }, [cut]);
  return (
    <section className="roll-card waiting" data-testid="roll-waiting" role="status" aria-live="polite">
      <span className="dice-row"><Die value={null} rolling /><Die value={null} rolling /></span>
      <span>{t('roll.waiting')}</span>
    </section>
  );
}

/** The information card for the player's own device (phone or solo PC); its state comes from useResultQueue. */
export function ResultQueue({ view, logs, heroIds, nameOf, waiting, thrown = false, queue }: { view: GameView; logs: LogEntry[]; heroIds: string[]; nameOf: NameOf; waiting: boolean; thrown?: boolean; queue: ResultQueueHandle }) {
  const t = useT();
  const { shown, close } = queue;
  const cur = shown[0] ?? null;
  const curId = cur?.id ?? null;
  const curEnd = cur ? lastSeq(cur) : 0;
  const minor = !!cur && isMinor(cur);
  const { moveOn } = queue;
  // a minor reaction disappears by itself (and with the next action); a real result waits for «Got it». Keyed by the
  // beat's id: a new view rebuilds the beat objects, which must not restart the timer (the reaction would never go)
  useEffect(() => {
    if (curId == null || !minor) return;
    const id = window.setTimeout(() => moveOn(curEnd), 3500);
    return () => window.clearTimeout(id);
  }, [curId, curEnd, minor, moveOn]);
  // the dice of the next action are in the air: the previous result is over
  if (waiting) return <InTheAir hold={thrown} after={queue.end} />;
  if (!cur) return null;
  if (minor) {
    const { lines } = beatLines(view, cur, nameOf, t);
    return (
      <section className="act-feedback" data-testid="action-feedback" role="status" aria-live="polite" onClick={close}>
        <span className="act-feedback-mark" aria-hidden="true">✓</span>
        <ul>{(lines.length ? lines : [t('result.nothing')]).map((l) => <li key={l}>{l}</li>)}</ul>
      </section>
    );
  }
  return (
    <BeatCard key={cur.id} view={view} beats={shown} nameOf={nameOf} logs={logs} heroIds={heroIds}
      action={<button className="roll-next primary" onClick={close} data-testid="roll-next">{t('roll.ok')}</button>} />
  );
}
