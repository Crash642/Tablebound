/**
 * 0.3.2 §3: one light 2D roll animation over the PUBLIC map — the solo PC's field, the no-GM host's field and the
 * table / projector window. Every open check the server resolved is shown once, in the server's order (an attack,
 * the enemy's answer, their effects): who rolled (hero / enemy colours), what for, the real faces of every die, the
 * modifier, the total against the number to reach, the verdict and WHY (the total against the number, or the
 * all-ones / all-max rule), then what it changed.
 *
 * - The numbers are the server's `check` entries only; the short tumble is decoration over them. A physical roll
 *   shows the faces the player confirmed, without a tumble. A check without faces is not drawn (nothing invented).
 * - Only entries for everyone (`audience` «all»): a private answer, a GM-only roll and the neutral copy of a private
 *   scope never reach the queue or the DOM, so not even the fact of a hidden choice shows.
 * - Each check once: the history a screen receives when it opens is never replayed (the queue starts after it); a
 *   log tail delivered again after a reconnect is recognised by seq; a resume (new seq numbering) restarts the queue.
 *   A scene change drops the rolls of the scene left behind.
 * - It sits over the canvas, takes no pointer, never resizes or redraws the field, and leaves when done: no
 *   permanent HUD. Reduced motion shows the faces at once.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { useT } from '../i18n';
import { useDefs } from './names';
import { charName } from './panels';
import { checkTitle, consequences, Die, reduced } from './rolls';
import type { GameView, LogEntry } from './types';

/** The open checks to show: after `start`, not yet shown, after the latest scene entry, with real faces. */
export function publicChecks(logs: LogEntry[], start: number, shown: Set<number>): LogEntry[] {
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

/** Why the check ended as it did — from the server's own fields. */
export function rollReason(d: { total?: unknown; target?: unknown; success?: unknown; crit?: unknown; fumble?: unknown }): { key: string; params: Record<string, string | number> } {
  const n = (x: unknown) => (typeof x === 'number' ? x : String(x ?? '?'));
  const params = { total: n(d.total), target: n(d.target) };
  if (d.fumble) return { key: 'roll.reason.fumble', params };
  if (d.crit) return { key: 'roll.reason.crit', params };
  return { key: d.success ? 'roll.reason.ok' : 'roll.reason.fail', params };
}

/** How long a settled roll stays: shorter while more wait, never below a readable minimum. */
export function holdMs(waiting: number): number {
  return Math.max(1100, 2400 - waiting * 450);
}

const TUMBLE_MS = 750;
const maxSeq = (logs: LogEntry[]) => logs.reduce((m, e) => Math.max(m, e.seq), 0);

export function PublicRolls({ view, logs, epoch = 0, testId = 'public-roll' }: { view: GameView; logs: LogEntry[]; epoch?: number; testId?: string }) {
  const t = useT();
  const nameOf = useDefs([], view.names);
  // the history a screen has when it opens (or after a resume renumbers the log) is not replayed
  const startRef = useRef<{ epoch: number; start: number } | null>(null);
  if (!startRef.current || startRef.current.epoch !== epoch) startRef.current = { epoch, start: maxSeq(logs) };
  const start = startRef.current.start;
  const [shown, setShown] = useState<Set<number>>(() => new Set());
  useEffect(() => setShown(new Set()), [epoch]);
  const queue = useMemo(() => publicChecks(logs, start, shown), [logs, start, shown]);
  const current = queue[0];
  // the seq whose tumble is over; a physical roll (confirmed faces) and reduced motion never tumble, not even a frame
  const [settledSeq, setSettledSeq] = useState<number | null>(null);
  const physical = current?.data.source === 'physical';
  const still = physical || reduced();
  const phase: 'tumble' | 'settled' = still || settledSeq === current?.seq ? 'settled' : 'tumble';
  const waiting = queue.length - 1;
  useEffect(() => {
    if (!current) return undefined;
    const seq = current.seq;
    const a = still ? undefined : window.setTimeout(() => setSettledSeq(seq), TUMBLE_MS);
    const b = window.setTimeout(() => setShown((s) => new Set(s).add(current.seq)), (still ? 0 : TUMBLE_MS) + holdMs(waiting));
    return () => { if (a) window.clearTimeout(a); window.clearTimeout(b); };
    // the timers belong to this check (a longer queue only shortens the next one)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current?.seq, epoch]);
  if (!current) return null;

  const d = current.data;
  const faces = (d.faces as unknown[]).map(Number);
  const sides = Number(d.sides ?? 6);
  const mod = Number(d.modifier ?? 0);
  const ok = !!d.success;
  const actor = String(d.actor ?? '');
  const enemy = view.enemies.some((c) => c.id === actor);
  const who = (d.who_names as Record<string, string> | undefined)?.[actor] ?? charName(view, actor);
  const settled = phase === 'settled';
  const verdict = ok ? (d.crit ? 'roll.crit' : 'roll.success') : (d.fumble ? 'roll.fumble' : 'roll.fail');
  const reason = rollReason(d);
  const fx = settled ? consequences(view, logs, current, nameOf, t) : [];
  return (
    <div className="pr-layer">
      <div key={current.seq} className={`pr-card ${enemy ? 'is-enemy' : 'is-hero'} ${settled ? (ok ? 'ok' : 'err') : 'pending'}`} role="status"
        data-testid={testId} data-seq={current.seq} data-phase={phase} data-source={physical ? 'physical' : 'digital'} data-queue={queue.length}>
        <div className="pr-head">
          <span className="pr-who" data-testid={`${testId}-who`}>{who}</span>
          <span className="pr-what">{checkTitle(view, d, t, nameOf)}</span>
          <span className="pr-how">{t(physical ? 'roll.physical' : 'roll.virtual')}</span>
        </div>
        <div className="pr-math">
          <span className="pr-dice" data-testid={`${testId}-faces`} data-faces={settled ? faces.join(',') : ''}>
            {faces.map((f, i) => <Die key={i} value={settled ? f : 1 + ((i * 3 + current.seq) % sides)} sides={sides} size={44} tone={settled ? (ok ? 'ok' : 'err') : 'plain'} rolling={!settled} />)}
          </span>
          {mod !== 0 && <span className="pr-mod">{mod > 0 ? '+' : '−'}{Math.abs(mod)}</span>}
          <span className="pr-eq">=</span>
          <b className="pr-total" data-testid={`${testId}-total`}>{settled ? String(d.total ?? '?') : '…'}</b>
          <span className="pr-need">{t('roll.need', { n: String(d.target ?? '?') })}</span>
        </div>
        {settled && (
          <>
            <div className="pr-verdict" data-testid={`${testId}-verdict`} data-success={ok ? '1' : '0'}>
              <strong>{t(verdict)}</strong> <span className="pr-reason">{t(reason.key, reason.params)}</span>
            </div>
            {fx.length > 0 && <ul className="pr-fx">{fx.slice(0, 3).map((l) => <li key={l}>{l}</li>)}</ul>}
          </>
        )}
      </div>
    </div>
  );
}
