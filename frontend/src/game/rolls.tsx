/**
 * Night task §2: every check a player makes is SEEN — a roll card with the real dice, the modifier, the total
 * against the number to reach, success/failure and what it changed. The numbers are always the server's own
 * (`check` log entries); the short tumble before them is decoration and never stands in for a result. A queue keeps
 * every own result of a command (the engine may already have ended the turn and moved the enemies in the same
 * answer): own checks first, then the checks made against this player's heroes. Only results that arrive while the
 * screen is open are queued (a reload does not replay the history — the journal keeps it).
 */
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useT } from '../i18n';
import { charName, logLine, type Cmd, type NameOf } from './panels';
import type { GameView, LogEntry } from './types';

type T = ReturnType<typeof useT>;

// ------------------------------------------------------------------ dice

const PIPS: Record<number, [number, number][]> = {
  1: [[2, 2]], 2: [[1, 1], [3, 3]], 3: [[1, 1], [2, 2], [3, 3]], 4: [[1, 1], [3, 1], [1, 3], [3, 3]],
  5: [[1, 1], [3, 1], [2, 2], [1, 3], [3, 3]], 6: [[1, 1], [3, 1], [1, 2], [3, 2], [1, 3], [3, 3]],
};

/** One original SVG die: pips for a d6, the number on a faceted shape for any other die. */
export function Die({ value, sides = 6, size = 46, tone = 'plain', rolling = false }: { value: number | null; sides?: number; size?: number; tone?: 'plain' | 'ok' | 'err'; rolling?: boolean }) {
  const pips = sides === 6 && value != null ? PIPS[value] : null;
  return (
    <svg className={`die die-${tone}${rolling ? ' rolling' : ''}`} viewBox="0 0 48 48" width={size} height={size} role="img" aria-label={value == null ? '?' : String(value)}>
      {sides === 6
        ? <rect x="3" y="3" width="42" height="42" rx="10" className="die-body" />
        : <path d="M24 2 44 14v20L24 46 4 34V14Z" className="die-body" />}
      {pips ? pips.map(([cx, cy], i) => <circle key={i} cx={6 + cx * 9} cy={6 + cy * 9} r="4.2" className="die-pip" />)
        : <text x="24" y="25" textAnchor="middle" dominantBaseline="middle" className="die-num">{value ?? '?'}</text>}
    </svg>
  );
}

/** Reduced motion: the computer's own setting (data-motion on <html>, see i18n applyMotion) or the system one. */
const reduced = () => typeof window !== 'undefined' && (document.documentElement.dataset.motion === 'reduce'
  || document.documentElement.dataset.dice === 'still'
  || !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches);

/** The dice of a resolved check: a short tumble (decoration, ~0.8 s; none with reduced motion or own physical
 * faces), then the real faces. */
function DiceRow({ faces, sides, tone, animate, onSettled }: { faces: number[]; sides: number; tone: 'ok' | 'err'; animate: boolean; onSettled?: () => void }) {
  const [shown, setShown] = useState<(number | null)[]>(() => (animate ? faces.map(() => null) : faces));
  const [rolling, setRolling] = useState(animate);
  const settledRef = useRef(onSettled);
  settledRef.current = onSettled;
  useEffect(() => {
    if (!animate) {
      settledRef.current?.();
      return;
    }
    let n = 0;
    const id = window.setInterval(() => {
      n += 1;
      if (n >= 8) {
        window.clearInterval(id);
        setShown(faces);
        setRolling(false);
        settledRef.current?.();
        return;
      }
      setShown(faces.map((_, i) => 1 + ((n * 7 + i * 3) % sides)));   // a visual spin only, never a result
    }, 95);
    return () => window.clearInterval(id);
  }, [animate, faces, sides]);
  return (
    <span className="dice-row" data-testid="roll-dice" data-rolling={rolling ? '1' : '0'}>
      {shown.map((v, i) => <Die key={i} value={v ?? 1} sides={sides} tone={rolling ? 'plain' : tone} rolling={rolling} />)}
    </span>
  );
}

// ------------------------------------------------------------------ one result

/** What a check was about, from the entry itself (the server named the visible target when it happened). */
export function checkTitle(view: GameView, d: Record<string, unknown>, t: T, nameOf?: NameOf): string {
  const kind = String(d.kind ?? '');
  const key = `roll.kind.${kind}`;
  const k = t(key) === key ? t('roll.kind.other') : t(key);
  const who = (d.who_names as Record<string, string> | undefined) ?? {};
  const person = typeof d.against === 'string' ? d.against : typeof d.on === 'string' ? d.on : null;
  const subject = person ? (who[person] ?? charName(view, person))
    : typeof d.npc_name === 'string' ? d.npc_name
    : typeof d.object_name === 'string' ? d.object_name
      : typeof d.item_name === 'string' ? d.item_name
        : typeof d.ability_name === 'string' ? d.ability_name
          : typeof d.ability === 'string' && nameOf ? nameOf(d.ability).name : '';
  return subject ? `${k}: ${subject}` : k;
}

/** Log kinds that are the consequence of a check (shown on its card); everything else belongs to the journal. */
const CONSEQUENCE = new Set(['damage', 'heal', 'death', 'item_taken', 'interaction_result', 'interact_failed', 'revived', 'revive_failed',
  'effect_applied', 'status_applied', 'trap_triggered', 'item_delivered', 'quest_progress', 'quest_done', 'quest_failed', 'dialogue_ended']);
const BOUNDARY = new Set(['check', 'check_pending', 'turn_started', 'round_started', 'end_turn', 'scene_entered']);

export function consequences(view: GameView, logs: LogEntry[], check: LogEntry, nameOf: NameOf, t: T): string[] {
  const out: string[] = [];
  const i = logs.findIndex((e) => e.seq === check.seq && e.kind === 'check');
  for (let j = i + 1; j >= 1 && j < logs.length; j++) {
    const e = logs[j];
    if (BOUNDARY.has(e.kind)) break;
    if (!CONSEQUENCE.has(e.kind)) continue;
    const line = logLine(view, e, nameOf, t);
    if (line && !out.includes(line)) out.push(line);
  }
  return out;
}

export function CheckResult({ view, entry, logs, nameOf, compact, animate, onSettled, action, against, lines }: {
  view: GameView; entry: LogEntry; logs: LogEntry[]; nameOf: NameOf; compact?: boolean; animate?: boolean; onSettled?: () => void;
  /** the card's one control (next / close), at the end of the title line so the card stays short in a phone dock */
  action?: ReactNode;
  /** someone else's roll against the viewer's hero: told and coloured from the viewer's side (their hit is bad news) */
  against?: boolean;
  /** the consequences already worked out by the caller (results.tsx beat lines: HP before → after) */
  lines?: string[];
}) {
  const t = useT();
  const d = entry.data;
  const faces = useMemo(() => ((d.faces as number[] | undefined) ?? []), [d.faces]);
  const sides = Number(d.sides ?? 6);
  const mod = Number(d.modifier ?? 0);
  const ok = !!d.success;
  const good = against ? !ok : ok;
  const verdict = against && d.kind === 'attack' ? (ok ? 'roll.hit_you' : 'roll.missed_you')
    : ok ? (d.crit ? 'roll.crit' : 'roll.success') : (d.fumble ? 'roll.fumble' : 'roll.fail');
  const [settled, setSettled] = useState(!animate);
  const fx = lines ?? consequences(view, logs, entry, nameOf, t);
  const stat = d.stat ? t(`stat.${String(d.stat)}`) : '';
  return (
    <div className={`roll-result ${compact ? 'compact' : ''} ${settled ? (good ? 'ok' : 'err') : 'pending'}`} data-testid="roll-result" data-seq={entry.seq}>
      <div className="roll-head">
        <strong className="roll-title" data-testid="roll-title">{compact ? `${charName(view, String(d.actor ?? ''))} · ` : ''}{checkTitle(view, d, t, nameOf)}</strong>
        {action && <span className="roll-action">{action}</span>}
      </div>
      <div className="roll-math" data-testid="last-check-math">
        <DiceRow faces={faces} sides={sides} tone={good ? 'ok' : 'err'} animate={!!animate} onSettled={() => { setSettled(true); onSettled?.(); }} />
        <span className="roll-sum">
          {mod !== 0 && <span className="roll-mod">{mod > 0 ? '+' : '−'}{Math.abs(mod)}</span>}
          <span className="roll-eq">=</span>
          <span className="roll-score">
            <b className="roll-total" data-testid="roll-total">{settled ? String(d.total ?? '?') : '…'}</b>
            <span className="roll-need">{t('roll.need', { n: String(d.target ?? '?') })}{stat ? ` · ${stat}` : ''}</span>
          </span>
        </span>
        {settled && (
          <span className={`roll-verdict ${good ? 'ok' : 'err'}`} data-testid="last-check-result" data-success={ok ? '1' : '0'} role="status">
            <span aria-hidden="true">{good ? '✓' : '✕'}</span> {t(verdict)}
          </span>
        )}
      </div>
      {settled && (
        <>
          {fx.length > 0 && <ul className="roll-fx" data-testid="roll-fx">{fx.map((l) => <li key={l}>{l}</li>)}</ul>}
          {fx.length === 0 && !compact && <div className="roll-fx-none">{t(ok ? 'roll.no_fx_ok' : d.kind === 'attack' ? 'roll.no_fx_miss' : 'roll.no_fx_fail')}</div>}
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ the queue

/** Commands that may roll: while one is on its way the card says «rolling…» (no fake result). */
export const ROLLING_COMMANDS = new Set(['attack', 'interact', 'use_ability', 'use_item', 'revive', 'dialogue_choose', 'roll']);

export function RollQueue({ view, logs, heroIds, nameOf, waiting }: { view: GameView; logs: LogEntry[]; heroIds: string[]; nameOf: NameOf; waiting: boolean }) {
  const t = useT();
  // results that arrive while this screen is open; the history before it is in the journal
  const start = useRef<number>(logs.reduce((m, e) => Math.max(m, e.seq), 0));
  const [done, setDone] = useState<Set<number>>(() => new Set());
  const [animated, setAnimated] = useState<Set<number>>(() => new Set());
  const queue = useMemo(() => {
    const mine: LogEntry[] = [], aboutMine: LogEntry[] = [];
    for (const e of logs) {
      if (e.kind !== 'check' || e.seq <= start.current || done.has(e.seq)) continue;
      const actor = String(e.data.actor ?? '');
      if (heroIds.includes(actor)) mine.push(e);
      else if (typeof e.data.against === 'string' && heroIds.includes(e.data.against)) aboutMine.push(e);
      else if (typeof e.data.on === 'string' && heroIds.includes(e.data.on)) aboutMine.push(e);   // an ally's roll on my hero
    }
    return [...mine, ...aboutMine];
  }, [logs, heroIds, done]);
  const cur = queue[0] ?? null;
  const ownCur = !!cur && heroIds.includes(String(cur.data.actor ?? ''));
  const hostile = !!cur && !ownCur && typeof cur.data.against === 'string';
  if (!cur) {
    return waiting ? (
      <section className="roll-card waiting" data-testid="roll-waiting" role="status" aria-live="polite">
        <span className="dice-row"><Die value={null} rolling /><Die value={null} rolling /></span>
        <span>{t('roll.waiting')}</span>
      </section>
    ) : null;
  }
  const animate = ownCur && cur.data.source !== 'physical' && !animated.has(cur.seq) && !reduced();
  const next = () => setDone((s) => new Set(s).add(cur.seq));
  return (
    <section className={`roll-card ${ownCur ? 'own' : 'other'}`} data-testid="roll-card" data-own={ownCur ? '1' : '0'} aria-live="polite"
      onClick={() => animate && setAnimated((s) => new Set(s).add(cur.seq))}>
      <CheckResult key={cur.seq} view={view} entry={cur} logs={logs} nameOf={nameOf} compact={!ownCur} against={hostile} animate={animate}
        onSettled={() => setAnimated((s) => (s.has(cur.seq) ? s : new Set(s).add(cur.seq)))}
        action={<button className="roll-next primary" onClick={(e) => { e.stopPropagation(); next(); }} data-testid="roll-next">
          {queue.length > 1 ? t('roll.next', { n: queue.length - 1 }) : t('roll.ok')}
        </button>} />
    </section>
  );
}

// ------------------------------------------------------------------ physical dice

/** «Roll N dice»: the hero's owner taps the face of each real die (no keyboard), confirms once; the server applies
 * the result exactly once (a repeated or late answer for another check is refused). */
export function PhysicalRoll({ view, heroIds, cmd }: { view: GameView; heroIds: string[]; cmd: Cmd }) {
  const t = useT();
  const p = view.pending;
  const mp = view.my_pending;
  const mine = !!p && heroIds.includes(p.hero);
  const [count, sides] = (p?.dice ?? '2d6').split('d').map(Number);
  const n = mp?.dice_count ?? count ?? 2, s = mp?.dice_sides ?? sides ?? 6;
  const [faces, setFaces] = useState<(number | null)[]>([]);
  const [sent, setSent] = useState(false);
  useEffect(() => {
    setFaces(Array.from({ length: n }, () => null));
    setSent(false);
  }, [p?.check, n]);
  if (!p) return null;
  const valid = faces.length === n && faces.every((f) => f != null && f >= 1 && f <= s);
  const title = `${t(`roll.kind.${p.kind}`) === `roll.kind.${p.kind}` ? t('roll.kind.other') : t(`roll.kind.${p.kind}`)}${p.subject_name ? `: ${p.subject_name}` : ''}`;
  return (
    <section className="roll-card physical" data-testid="pending-check" role="alert">
      <div className="roll-head"><strong className="roll-title">{mine ? title : t('roll.wait_other', { name: charName(view, p.hero) })}</strong>{p.stat && <span className="roll-stat">{t(`stat.${p.stat}`)}</span>}</div>
      {mine && (
        <>
          <p className="roll-ask">{t('roll.throw', { n, sides: s })} <span className="muted">{t('roll.throw_need', { target: p.target, mod: `${p.modifier >= 0 ? '+' : '−'}${Math.abs(p.modifier)}` })}</span></p>
          <form onSubmit={(e) => {
            e.preventDefault();
            if (valid && !sent) {
              setSent(true);
              void Promise.resolve(cmd('roll', { hero: p.hero, check_id: p.check, faces: faces.map(Number) })).finally(() => setSent(false));
            }
          }}>
            {faces.map((f, i) => (
              <div key={i} className="face-pick" role="radiogroup" aria-label={t('play.face_n', { n: i + 1, sides: s })}>
                <span className="face-label">{t('roll.die_n', { n: i + 1 })}</span>
                {s <= 12 ? Array.from({ length: s }, (_, k) => k + 1).map((v) => (
                  <button key={v} type="button" role="radio" aria-checked={f === v} className={f === v ? 'on' : ''} data-testid={`face-${i}-${v}`}
                    onClick={() => setFaces((old) => old.map((x, j) => (j === i ? v : x)))}>
                    {s === 6 ? <Die value={v} size={30} /> : v}
                  </button>
                )) : (
                  <input className="num face" inputMode="numeric" type="number" min={1} max={s} value={f ?? ''} data-testid={`face-${i}`}
                    onChange={(e) => setFaces((old) => old.map((x, j) => (j === i ? (e.target.value ? Number(e.target.value) : null) : x)))} />
                )}
              </div>
            ))}
            <button className="primary roll-submit" type="submit" disabled={!valid || sent} data-testid="roll-submit">
              {valid ? t('roll.submit_sum', { sum: faces.reduce<number>((a, b) => a + (b ?? 0), 0) }) : t('roll.pick_faces')}
            </button>
          </form>
        </>
      )}
      {!mine && <p className="muted">{t('play.check_wait')}</p>}
    </section>
  );
}

// ------------------------------------------------------------------ the GM / host screens

/** D33 on the GM and host screens: the latest resolved check (any participant), same card, no queue — the GM sees
 * everything in the journal anyway. Dismissing hides it here only. */
export function LastCheck({ view, logs, nameOf }: { view: GameView; logs: LogEntry[]; nameOf: NameOf }) {
  const t = useT();
  const [hidden, setHidden] = useState<number | null>(null);
  const last = [...logs].reverse().find((e) => e.kind === 'check');
  if (!last || last.seq === hidden) return null;
  return (
    <section className="roll-card last" data-testid="last-check" data-seq={last.seq}>
      <CheckResult view={view} entry={last} logs={logs} nameOf={nameOf} compact
        action={<button className="ghost small roll-close" onClick={() => setHidden(last.seq)} aria-label={t('play.dismiss')} data-testid="last-check-close">×</button>} />
    </section>
  );
}

// ------------------------------------------------------------------ what an action without a roll did

const QUIET = new Set(['moved', 'turn_started', 'end_turn', 'round_started', 'started', 'check_pending', 'narrative',
  'scene_entered', 'transition_proposed', 'dialogue_started', 'dialogue_choice', 'enemy_spotted', 'combat_started']);

/** Night task §2: the visible result of the player's own action that needed no roll (an item taken, a door unlocked,
 * a potion drunk, equipment changed): one short card from the server's own log lines, gone after a few seconds or
 * with the next action. A check's result has its roll card instead. */
export function ActionFeedback({ view, entries, nameOf, onDone }: { view: GameView; entries: LogEntry[]; nameOf: NameOf; onDone: () => void }) {
  const t = useT();
  const lines = useMemo(() => {
    const out: string[] = [];
    for (const e of entries) {
      if (QUIET.has(e.kind)) continue;
      const l = logLine(view, e, nameOf, t);
      if (l && !out.includes(l)) out.push(l);
    }
    return out;
  }, [entries, view, nameOf, t]);
  useEffect(() => {
    if (!lines.length) return;
    const id = window.setTimeout(onDone, 6000);
    return () => window.clearTimeout(id);
  }, [lines, onDone]);
  if (!lines.length) return null;
  return (
    <section className="act-feedback" data-testid="action-feedback" role="status" aria-live="polite" onClick={onDone}>
      <span className="act-feedback-mark" aria-hidden="true">✓</span>
      <ul>{lines.map((l) => <li key={l}>{l}</li>)}</ul>
    </section>
  );
}
