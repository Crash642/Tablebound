/**
 * 0.3.2 §3, reworked for U3: the one display of the open dice over the PUBLIC map — the solo PC's field, the no-GM
 * host's field and the table / projector window. Every open check the server resolved is shown once, in the server's
 * order (an attack, the enemy's answer, their effects): the round, who rolled and against whom (hero / enemy colours),
 * the real faces of every die, the modifier, the total against the number to reach, the verdict and WHY (the total
 * against the number, or the all-ones / all-max rule), then what it changed.
 *
 * - A big card shows the current roll; a roll that gave way to the next one stays above it as a line, so the whole
 *   exchange reads from top to bottom and nobody has to catch a flash. A new round starts under its own heading. The
 *   tempo and what the rest of the page may already show are rollStage.ts.
 * - The numbers are the server's `check` entries only; the short tumble is decoration over them. A physical roll
 *   shows the faces the player confirmed, without a tumble. A check without faces is not drawn (nothing invented).
 * - Only entries for everyone (`audience` «all»): a private answer, a GM-only roll and the neutral copy of a private
 *   scope never reach the queue or the DOM, so not even the fact of a hidden choice shows.
 * - Each check once: the history a screen receives when it opens is never replayed (the queue starts after it); a
 *   log tail delivered again after a reconnect is recognised by seq; a resume (new seq numbering) restarts the queue.
 *   A scene change drops the rolls of the scene left behind.
 * - It sits over the canvas at the edge that hides neither side of the fight, takes no pointer, never resizes or
 *   redraws the field, and leaves when done: no permanent HUD. Reduced motion shows the faces at once.
 * - B5.1: a pair of d6 is thrown with the real dice of the chosen set (dice/, `view.display.dice_look`) in the same card, by the
 *   same clock. Any other dice, and a set whose pictures are not here when the roll begins, are drawn as before.
 */
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useT } from '../i18n';
import { figuresIn, mapIn } from './boardPlace';
import { isPair, lookOf, type DiceLook } from './dice/cast';
import { RealDice } from './dice/RealDice';
import { isReady, prepare } from './dice/sheets';
import { useDefs } from './names';
import { charName, type NameOf } from './panels';
import { checkTitle, consequences, Die, isContest, reduced } from './rolls';
import { MAX_LINES, placeFor, rollStage, roomFor, stageRolls, useRollStage, type Box, type Place, type Slot } from './rollStage';
import type { CharView, GameView, LogEntry } from './types';
import './publicRolls.css';

export { publicChecks } from './rollStage';

/** Why the check ended as it did — from the server's own fields. */
export function rollReason(d: { total?: unknown; target?: unknown; success?: unknown; crit?: unknown; fumble?: unknown }): { key: string; params: Record<string, string | number> } {
  const n = (x: unknown) => (typeof x === 'number' ? x : String(x ?? '?'));
  const params = { total: n(d.total), target: n(d.target) };
  if (d.fumble) return { key: 'roll.reason.fumble', params };
  if (d.crit) return { key: 'roll.reason.crit', params };
  return { key: d.success ? 'roll.reason.ok' : 'roll.reason.fail', params };
}

/** One word for the outcome; an attack hits or misses. */
export function verdictKey(d: { kind?: unknown; success?: unknown; crit?: unknown; fumble?: unknown }): string {
  if (d.success) return d.crit ? 'roll.crit' : d.kind === 'attack' ? 'roll.hit' : 'roll.success';
  return d.fumble ? 'roll.fumble' : d.kind === 'attack' ? 'roll.miss' : 'roll.fail';
}

/** Two wolves of one pack have one name: the number says which of them it is (in the order every screen lists them). */
export function twinNo(view: GameView, id: string): number | null {
  const all: CharView[] = [...view.heroes, ...view.enemies, ...view.npcs];
  const me = all.find((c) => c.id === id);
  if (!me) return null;
  const twins = all.filter((c) => c.name === me.name);
  return twins.length > 1 ? twins.indexOf(me) + 1 : null;
}

const maxSeq = (logs: LogEntry[]) => logs.reduce((m, e) => Math.max(m, e.seq), 0);

/** The cells of the fighters and of everyone else in the panel's own coordinates, on a calibrated table in its plane. */
function figures(layer: HTMLElement, view: GameView, ids: Set<string>): { fighters: Box[]; others: Box[] } | null {
  const at = mapIn(layer);
  if (!at) return null;
  const all = figuresIn(view, at);
  return { fighters: all.filter((c) => ids.has(c.id)), others: all.filter((c) => !ids.has(c.id) && c.alive) };
}

export function PublicRolls({ view, logs, epoch = 0, testId = 'public-roll', event = false }: {
  view: GameView; logs: LogEntry[]; epoch?: number; testId?: string;
  /** a story text waits for these dice (it is shown after them, see FieldEvent); so does the end of the game */
  event?: boolean;
}) {
  const t = useT();
  const nameOf = useDefs([], view.names);
  // the history a screen has when it opens (or after a resume renumbers the log) is not replayed
  const startRef = useRef<{ epoch: number; start: number } | null>(null);
  if (!startRef.current || startRef.current.epoch !== epoch) startRef.current = { epoch, start: maxSeq(logs) };
  const start = startRef.current.start;
  const { slots, want } = useRollStage();
  const [room, setRoom] = useState(MAX_LINES);
  const rolls = useMemo(() => stageRolls(logs, start, reduced()), [logs, start]);
  // the pictures of the chosen set are fetched before the first roll; a set that did not come is asked for again with every roll
  const look = lookOf(view.display?.dice_look);
  useEffect(() => { void prepare(look); }, [look, rolls]);
  const waits = useMemo(() => event || logs.some((e) => e.kind === 'outcome' && e.seq > start), [event, logs, start]);
  useLayoutEffect(() => {
    rollStage.open(start);
    return () => rollStage.close();
  }, [epoch, start]);
  useLayoutEffect(() => {
    let id: number | undefined;
    const step = () => {
      const wake = rollStage.run(rolls, performance.now(), waits, room);
      if (wake !== null) id = window.setTimeout(step, Math.max(0, Math.ceil(wake - performance.now())));
    };
    step();
    return () => window.clearTimeout(id);
  }, [rolls, want, waits, epoch, room]);

  // where the panel stands and how many lines it holds: looked at again when a roll or a figure comes or goes, with the real sizes
  const layer = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const [place, setPlace] = useState<Place>('bottom');
  useLayoutEffect(() => {
    const l = layer.current, p = panel.current;
    if (!l || !p) return;
    setRoom(roomFor(l.clientHeight, parseFloat(getComputedStyle(p).fontSize) || 16, p.querySelector('.real-dice') ? 3 : 0));
    p.dataset.full = (p.firstElementChild as HTMLElement).offsetHeight > p.clientHeight + 1 ? '1' : '0';      // only a panel that is too high cuts what stands out of it
    const ids = new Set(rolls.filter((r) => slots.some((x) => x.seq === r.seq) || r.seq > slots[slots.length - 1].seq).flatMap((r) => [r.actor, r.target ?? '']));
    const f = figures(l, view, ids);
    setPlace((now) => (f ? placeFor({ w: l.clientWidth, h: l.clientHeight }, { w: p.offsetWidth, h: p.offsetHeight }, f.fighters, f.others, now) : 'bottom'));
  }, [slots, rolls, view]);

  if (!slots.length) return null;
  const card = slots[slots.length - 1].line ? null : slots[slots.length - 1];
  const rows = slots.map((x, i) => {
    const entry = logs.find((e) => e.seq === x.seq && e.kind === 'check');
    if (!entry) return null;
    // rounds mean something in a fight; a lock picked on a quiet road has none
    const round = x.round !== null && (entry.data.kind === 'attack' || view.combat) && (i === 0 || slots[i - 1].round !== x.round) ? x.round : null;
    return (
      <li key={x.seq} className="pr-item">
        {round !== null && <p className="pr-round" data-testid={`${testId}-round`} data-round={round}>{t('play.round', { n: round })}</p>}
        <RollRow view={view} logs={logs} entry={entry} slot={x} nameOf={nameOf} testId={testId} big={x === card} look={look} />
      </li>
    );
  });
  return (
    <div className="pr-layer" ref={layer}>
      <div className={`pr-panel at-${place}`} ref={panel} data-testid={`${testId}-panel`} data-place={place}><ol>{rows}</ol></div>
    </div>
  );
}

/** One roll: the big card while it is current, a line afterwards (or at once when the game had already gone on). */
function RollRow({ view, logs, entry, slot, nameOf, testId, big, look }: { view: GameView; logs: LogEntry[]; entry: LogEntry; slot: Slot; nameOf: NameOf; testId: string; big: boolean; look: DiceLook }) {
  const t = useT();
  // the set of this roll is settled when it begins: it neither changes in the air nor turns up when the roll is over
  const [real, setReal] = useState<DiceLook | null>(() => (isReady(look) ? look : null));
  const d = entry.data;
  const ok = !!d.success, contest = isContest(d);
  const names = (d.who_names as Record<string, string> | undefined) ?? {};
  const label = (id: string) => {
    const name = names[id] ?? charName(view, id), n = twinNo(view, id);
    return n === null ? name : t('roll.twin', { name, n });
  };
  const enemy = view.enemies.some((c) => c.id === slot.actor);
  const foe = slot.target ? view.enemies.some((c) => c.id === slot.target) : false;
  // «who → whom», or «who» and what the check was about when nobody stands against it
  const people = (
    <span className="pr-people">
      <span className="pr-who" data-testid={big ? `${testId}-who` : undefined}>{label(slot.actor)}</span>
      {slot.target
        ? <><span className="pr-arrow" aria-hidden="true">→</span><span className={`pr-whom ${foe ? 'is-foe' : 'is-friend'}`} data-testid={big ? `${testId}-target` : undefined}>{label(slot.target)}</span></>
        : <span className="pr-what">{checkTitle(view, d, t, nameOf)}</span>}
    </span>
  );
  const side = enemy ? 'is-enemy' : 'is-hero';
  if (!big) {
    const fx = consequences(view, logs, entry, nameOf, t, { short: true, label });
    return (
      <div className={`pr-line ${side} ${ok ? 'ok' : 'err'}`} data-testid={`${testId}-past`} data-seq={slot.seq} data-round={slot.round ?? ''} data-success={ok ? '1' : '0'}>
        {people}
        <span className="pr-line-sum"><b>{String(d.total ?? '?')}</b>{!contest && <> <span className="pr-need">{t('roll.need', { n: String(d.target ?? '?') })}</span></>}</span>
        {!contest && <strong className="pr-line-verdict">{t(verdictKey(d))}</strong>}
        {fx.length > 0 && <span className="pr-line-fx">{fx.join(' · ')}</span>}
      </div>
    );
  }
  const faces = (d.faces as unknown[]).map(Number);
  const sides = Number(d.sides ?? 6);
  const mod = Number(d.modifier ?? 0);
  const physical = d.source === 'physical';
  const landed = slot.landed;
  const reason = rollReason(d);
  const fx = landed ? consequences(view, logs, entry, nameOf, t, { label }) : [];
  const kind = `roll.kind.${String(d.kind ?? '')}`;
  return (
    <div className={`pr-card ${side} ${landed ? (ok ? 'ok' : 'err') : 'pending'}`} role="status"
      data-testid={testId} data-seq={slot.seq} data-round={slot.round ?? ''} data-phase={landed ? 'settled' : 'tumble'} data-source={physical ? 'physical' : 'digital'}>
      <div className="pr-head">
        {people}
        <span className="pr-how">{slot.target && t(kind) !== kind ? `${t(kind)} · ` : ''}{t(physical ? 'roll.physical' : 'roll.virtual')}</span>
      </div>
      <div className="pr-math">
        <span className={`pr-dice${isPair(faces, sides) ? ' for-pair' : ''}`} data-testid={`${testId}-faces`} data-faces={landed ? faces.join(',') : ''}>
          {real && isPair(faces, sides)
            ? <RealDice look={real} faces={faces} from={slot.from} landed={landed} onFail={() => setReal(null)} />
            : faces.map((f, i) => <Die key={i} value={landed ? f : 1 + ((i * 3 + slot.seq) % sides)} sides={sides} size={44} tone={landed ? (ok ? 'ok' : 'err') : 'plain'} rolling={!landed} />)}
        </span>
        {mod !== 0 && <span className="pr-mod">{mod > 0 ? '+' : '−'}{Math.abs(mod)}</span>}
        <span className="pr-eq">=</span>
        <b className="pr-total" data-testid={`${testId}-total`}>{landed ? String(d.total ?? '?') : '…'}</b>
        {!contest && <span className="pr-need">{t('roll.need', { n: String(d.target ?? '?') })}</span>}
      </div>
      {/* the outcome has its place from the start: the card does not grow when the dice land */}
      <div className="pr-verdict" data-testid={landed ? `${testId}-verdict` : undefined} data-success={ok && landed ? '1' : landed ? '0' : undefined}>
        {landed && contest && <span className="pr-reason">{t('roll.contest')}</span>}
        {landed && !contest && <><strong>{t(verdictKey(d))}</strong> <span className="pr-reason">{t(reason.key, reason.params)}</span></>}
      </div>
      {fx.length > 0 && <ul className="pr-fx">{fx.slice(0, 3).map((l) => <li key={l}>{l}</li>)}</ul>}
    </div>
  );
}
