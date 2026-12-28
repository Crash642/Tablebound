/**
 * D2: the shared field — the solo PC's left ~75 %, the no-GM host and the table/projector window. Strictly the
 * public view: the whole location top-down with its proportions, the grid always on, fog fully hidden, no HUD
 * (no location name, turn queue, active-hero mark, camera controls, action list, minimap), no reachable cells.
 *
 * Physical figures (lobby setting, carried by every view as `view.table`): the field does not draw the heroes again; after an ACCEPTED move it highlights
 * only the real start and destination cells for the configured time (Settings → Game; a display time, never a
 * turn timer); when a map opens (start, continue, transition) it highlights where every hero stands so the figures
 * can be placed — repeatable from the computer (`view.table.place_seq`). A big event (narrative pause, outcome)
 * covers the centre for its duration; the grid underneath is untouched and comes back as it was.
 */
import { useEffect, useRef, useState } from 'react';
import { describeError } from '../app/ui';
import { useT } from '../i18n';
import { play } from './api';
import { Board, type Highlight } from './Board';
import { loadTableSettings, patchTableSettings, type TableSettings } from './settings';
import { PublicRolls } from './publicRolls';
import { useDiceBusy } from './rollStage';
import { useScene } from './scene/useScene';
import type { GameView, LogEntry } from './types';

const LOCAL_EVENT = 'tb-table-settings';

/** Local display settings of a playthrough, live across windows of this browser (the table window listens too). */
export function useTableSettings(pid: string): [TableSettings, (p: Partial<TableSettings>) => void] {
  const [s, setS] = useState<TableSettings>(() => loadTableSettings(pid));
  useEffect(() => {
    setS(loadTableSettings(pid));
    const on = (e: StorageEvent) => {
      if (!e.key || e.key === `tb.v2.table.${pid}`) setS(loadTableSettings(pid));
    };
    // `storage` fires only in the OTHER windows; components of this window (the solo placement card and the field
    // next to it) hear each other through a local event
    const local = (e: Event) => { if ((e as CustomEvent<string>).detail === pid) setS(loadTableSettings(pid)); };
    window.addEventListener('storage', on);
    window.addEventListener(LOCAL_EVENT, local);
    return () => { window.removeEventListener('storage', on); window.removeEventListener(LOCAL_EVENT, local); };
  }, [pid]);
  const patch = (p: Partial<TableSettings>) => {
    setS(patchTableSettings(pid, p));
    window.dispatchEvent(new CustomEvent(LOCAL_EVENT, { detail: pid }));
  };
  return [s, patch];
}

function heroCells(view: GameView): Highlight[] {
  return view.heroes.filter((h) => h.alive !== false && h.pos.scene === view.scene?.id && h.pos.x != null && h.pos.y != null)
    .map((h) => ({ x: h.pos.x as number, y: h.pos.y as number, until: 0, kind: 'place' as const, hero: h.id }));
}

/** D2: physical or drawn figures — the lobby's choice, carried by every view (same on every screen and browser). */
export function isPhysical(view: GameView | null | undefined): boolean {
  return view?.table?.figures === 'physical';
}

/**
 * Highlights driven by real, server-confirmed view changes only (never by a click or an intention). Returns the
 * active list; each entry disappears after `seconds` by itself — nothing in the game waits for it. Drawn (virtual)
 * figures get NO marks at all (the token itself moves — 0.3.0 rework U12); physical ones get the start, the
 * destination and the placement cells, and a new move of a hero replaces every older mark of that hero (fast moves
 * never leave a trail of stale marks).
 * A new entry onto a map (another scene, A→B→A, a resume, an app restart: `view.table.entry`) drops EVERY old
 * mark at once, so a figure is never placed on a cell of the previous map; «repeat placement» (`place_seq`) works
 * before and after the timer and changes nothing in the game.
 */
export function useFigureHighlights(view: GameView | null, seconds: number): Highlight[] {
  const [list, setList] = useState<Highlight[]>([]);
  const prev = useRef<GameView | null>(null);
  const physical = isPhysical(view);
  const stamp = (items: Highlight[]) => items.map((i) => ({ ...i, until: Date.now() + seconds * 1000 }));

  useEffect(() => {
    const p = prev.current;
    prev.current = view;
    if (!view?.scene) {
      setList([]);
      return;
    }
    if (!p || p.scene?.id !== view.scene.id || p.table?.entry !== view.table?.entry || isPhysical(p) !== physical) {
      // a new entry onto a map (or the figures mode changed): nothing of the previous one stays; physical figures are
      // placed again
      setList(physical ? stamp(heroCells(view)) : []);
      return;
    }
    if (!physical) return;                 // U12: drawn tokens move themselves — no placement marks
    const fresh: Highlight[] = [];
    if (physical && (p.table?.place_seq ?? 0) !== (view.table?.place_seq ?? 0)) fresh.push(...heroCells(view));
    for (const h of view.heroes) {
      const o = p.heroes.find((x) => x.id === h.id);
      if (o && h.pos.x != null && h.pos.y != null && h.pos.scene === view.scene.id && (o.pos.x !== h.pos.x || o.pos.y !== h.pos.y)) {
        // the start cell matters only for a figure a person has to lift; a drawn token shows it moving itself
        if (o.pos.x != null && o.pos.y != null && o.pos.scene === view.scene.id) fresh.push({ x: o.pos.x, y: o.pos.y, until: 0, kind: 'from', hero: h.id });
        fresh.push({ x: h.pos.x, y: h.pos.y, until: 0, kind: 'to', hero: h.id });
      }
    }
    if (!fresh.length) return;
    const add = stamp(fresh);
    const movedNow = new Set(add.map((i) => i.hero).filter(Boolean));
    setList((cur) => [...cur.filter((h) => h.until > Date.now() && !(h.hero && movedNow.has(h.hero)) && !add.some((i) => i.x === h.x && i.y === h.y)), ...add]);
    // only real view changes drive this
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view]);

  useEffect(() => {
    if (!list.length) return;
    const next = Math.min(...list.map((h) => h.until));
    const id = window.setTimeout(() => setList((cur) => cur.filter((h) => h.until > Date.now())), Math.max(0, next - Date.now()) + 30);
    return () => window.clearTimeout(id);
  }, [list]);

  return list;
}

/** D2-08: how long a confirmed event marks its cell (a display time, nothing waits for it). */
export const EFFECT_MS = 2600;

/**
 * D2-08: cell effects of REAL, server-confirmed events, read from consecutive public views: a hero or a visible
 * enemy lost hit points (damage), gained them (heal) or got a new status (magic). Never from a click or an
 * intention, never on a new entry onto a map (a resume or a transition is not an event on a cell), and only what
 * the public view itself carries — no private data.
 */
/** The cells where a confirmed event happened between two consecutive views of the same map entry (pure). */
export function effectsBetween(p: GameView | null, view: GameView | null, until: number): Highlight[] {
  if (!view?.scene || !p || p.scene?.id !== view.scene.id || p.table?.entry !== view.table?.entry) return [];
  const before = new Map([...p.heroes, ...p.enemies].map((c) => [c.id, c]));
  const out: Highlight[] = [];
  for (const c of [...view.heroes, ...view.enemies]) {
    const o = before.get(c.id);
    if (!o || c.pos.scene !== view.scene.id || c.pos.x == null || c.pos.y == null) continue;
    const at = { x: c.pos.x, y: c.pos.y, until };
    if (typeof c.hp === 'number' && typeof o.hp === 'number' && c.hp < o.hp) out.push({ ...at, kind: 'damage' });
    else if (typeof c.hp === 'number' && typeof o.hp === 'number' && c.hp > o.hp) out.push({ ...at, kind: 'heal' });
    else if ((c.statuses ?? []).some((s) => !(o.statuses ?? []).some((q) => q.effect === s.effect && q.canonical === s.canonical))) out.push({ ...at, kind: 'magic' });
  }
  return out;
}

export function useEventEffects(view: GameView | null): Highlight[] {
  const [list, setList] = useState<Highlight[]>([]);
  const prev = useRef<GameView | null>(null);
  useEffect(() => {
    const p = prev.current;
    prev.current = view;
    if (!view?.scene || (p && (p.scene?.id !== view.scene.id || p.table?.entry !== view.table?.entry))) {
      setList([]);          // another map or a new entry: nothing of the old one stays
      return;
    }
    const fresh = effectsBetween(p, view, Date.now() + EFFECT_MS);
    if (fresh.length) setList((cur) => [...cur.filter((h) => h.until > Date.now() && !fresh.some((f) => f.x === h.x && f.y === h.y)), ...fresh]);
  }, [view]);
  useEffect(() => {
    if (!list.length) return;
    const next = Math.min(...list.map((h) => h.until));
    const id = window.setTimeout(() => setList((cur) => cur.filter((h) => h.until > Date.now())), Math.max(0, next - Date.now()) + 30);
    return () => window.clearTimeout(id);
  }, [list]);
  return list;
}

/** D2-08: a big event covers the table — narrative, a transition, the end of the adventure (not a dialogue). */
export function bigEvent(view: GameView | null | undefined): boolean {
  return !!view && (view.pause?.kind === 'narrative' || view.pause?.kind === 'transition' || !!view.outcome);
}

/** The grid steps aside only during a big event and only when the owner chose so (Settings → Game). */
export function gridHiddenFor(view: GameView | null | undefined): boolean {
  return !!view?.display?.event_hide_grid && bigEvent(view);
}

/** The public event card over the centre of the field (narrative pause / transition / outcome) — text only, no controls. */
export function FieldEvent({ view, testId }: { view: GameView; testId: string }) {
  const t = useT();
  const p = view.pause;
  let text: string | null = null;
  if (p) text = p.text || view.world?.narrative?.text || (p.kind === 'transition' && p.to_scene_name ? t('play.pause.to_scene', { name: p.to_scene_name }) : t(`play.pause.${p.kind}`));
  else if (view.outcome) text = t(`play.outcome.${view.outcome}`);
  if (!text) return null;
  return (
    <div className="pf-event" data-testid={`${testId}-event`} role="status">
      <p>{text}</p>
    </div>
  );
}

const NO_LOGS: LogEntry[] = [];

export function PublicField({ view, pid, testId = 'field', onCell, onDrawn, boardTestId, logs, logEpoch }: {
  view: GameView; pid: string; testId?: string; boardTestId?: string;
  /** the log entries this screen received: the public roll animation shows the open checks among them */
  logs?: LogEntry[]; logEpoch?: number;
  onCell?: (x: number, y: number) => void; onDrawn?: (c: HTMLCanvasElement) => void;
}) {
  const physical = isPhysical(view);
  const figures = useFigureHighlights(view, view.display?.figure_highlight_s ?? 10);
  const fx = useEventEffects(view);
  const lit = [...figures, ...fx];
  const dice = useDiceBusy(logs ?? NO_LOGS);     // U3: first the dice that led to it, then the story text or the ending
  const scene = useScene(view, { audience: 'public', heroes: !physical, hold: dice, epoch: logEpoch, where: 'field' });
  return (
    <div className="pf" data-testid={testId} data-figures={physical ? 'physical' : 'virtual'} data-pid={pid}>
      <Board view={view} publicMode hideHeroes={physical} highlights={lit} gridHidden={!dice && gridHiddenFor(view)} onCell={onCell} testId={boardTestId ?? `${testId}-board`} onDrawn={onDrawn} scene={scene} />
      {!dice && <FieldEvent view={view} testId={testId} />}
      {logs && <PublicRolls view={view} logs={logs} epoch={logEpoch} testId={`${testId}-roll`} event={bigEvent(view)} />}
      <HighlightMarks lit={lit} testId={testId} />
    </div>
  );
}

/** Invisible markers of the active highlights (e2e and assistive checks; not drawn, not announced). */
export function HighlightMarks({ lit, testId }: { lit: Highlight[]; testId: string }) {
  return (
    <>
      {lit.map((h) => (
        <div key={`${h.kind}-${h.x}-${h.y}`} className="g-sr" aria-hidden="true"
          data-testid={h.kind === 'to' ? `${testId}-highlight` : h.kind === 'from' ? `${testId}-highlight-from` : h.kind === 'place' ? `${testId}-place` : `${testId}-fx`}
          data-kind={h.kind} data-x={h.x} data-y={h.y} />
      ))}
    </>
  );
}

/** Human cell name for a figure placement hint: column letter + row number (A1 top-left). */
export function cellName(x: number, y: number): string {
  return x < 26 ? `${String.fromCharCode(65 + x)}${y + 1}` : `${x + 1}:${y + 1}`;
}

/**
 * Physical figures (D1): placed only after the real map has opened — every screen highlights the heroes' cells
 * for the configured time; the computer can repeat it and confirm «table ready» for THIS entry (server state,
 * so the table window and the host see the same). It changes no game state and blocks nothing.
 */
export function PlacementCard({ view, pid }: { view: GameView; pid: string }) {
  const t = useT();
  const [err, setErr] = useState<string | null>(null);
  if (!isPhysical(view) || !view.scene || view.table?.ready) return null;
  const heroes = view.heroes.filter((h) => h.alive !== false && h.pos.scene === view.scene?.id && h.pos.x != null && h.pos.y != null);
  const act = (action: 'place_again' | 'place_ready') => {
    setErr(null);
    play.table(pid, action).catch((e) => setErr(describeError(e)));
  };
  return (
    <section className="placement" data-testid="placement" data-entry={view.table?.entry} aria-label={t('place.title')}>
      <h3>{t('place.title')}</h3>
      <p>{t('place.text', { s: view.display?.figure_highlight_s ?? 10 })}</p>
      <ul>
        {heroes.map((h) => <li key={h.id}><strong>{h.name}</strong> — {t('place.cell', { cell: cellName(h.pos.x as number, h.pos.y as number) })}</li>)}
      </ul>
      <div className="row">
        <button onClick={() => act('place_again')} data-testid="place-again">{t('place.again')}</button>
        <button className="primary" onClick={() => act('place_ready')} data-testid="place-ready">{t('place.ready')}</button>
      </div>
      {err && <div className="notice err small" role="alert">{err}</div>}
    </section>
  );
}
