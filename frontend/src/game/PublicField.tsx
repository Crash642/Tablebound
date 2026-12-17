/**
 * D2: the shared field — the solo PC's left ~75 %, the no-GM host and the table/projector window. Strictly the
 * public view: the whole location top-down with its proportions, the grid always on, fog fully hidden, no HUD
 * (no location name, turn queue, active-hero mark, camera controls, action list, minimap), no reachable cells.
 *
 * Physical figures (lobby setting): the field does not draw the heroes again; after an ACCEPTED move it highlights
 * only the real start and destination cells for the configured time (Settings → Game; a display time, never a
 * turn timer); when a map opens (start, continue, transition) it highlights where every hero stands so the figures
 * can be placed — repeatable from the controlling screen (`place_nonce`). A big event (narrative pause, outcome)
 * covers the centre for its duration; the grid underneath is untouched and comes back as it was.
 */
import { useEffect, useRef, useState } from 'react';
import { useT } from '../i18n';
import { Board, type Highlight } from './Board';
import { loadTableSettings, patchTableSettings, type TableSettings } from './settings';
import type { GameView } from './types';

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
    .map((h) => ({ x: h.pos.x as number, y: h.pos.y as number, until: 0, kind: 'place' as const }));
}

/**
 * Highlights driven by real, server-confirmed view changes only (never by a click or an intention). Returns the
 * active list; each entry disappears after `seconds` by itself — nothing in the game waits for it. Drawn (virtual)
 * figures get only the destination of an accepted move (as before D2); physical ones also the start and placement.
 */
export function useFigureHighlights(view: GameView | null, physical: boolean, seconds: number, placeNonce: number | undefined): Highlight[] {
  const [list, setList] = useState<Highlight[]>([]);
  const prev = useRef<GameView | null>(null);
  const nonce = useRef(placeNonce);
  const add = (items: Highlight[]) => {
    if (!items.length) return;
    const until = Date.now() + seconds * 1000;
    setList((cur) => [...cur.filter((h) => h.until > Date.now() && !items.some((i) => i.x === h.x && i.y === h.y)), ...items.map((i) => ({ ...i, until }))]);
  };

  useEffect(() => {
    const p = prev.current;
    prev.current = view;
    if (!view?.scene) return;
    if (!p || p.scene?.id !== view.scene.id) {
      // a map has opened (start / continue / transition): show where every physical figure must stand now
      if (physical) add(heroCells(view));
      return;
    }
    const moved: Highlight[] = [];
    for (const h of view.heroes) {
      const o = p.heroes.find((x) => x.id === h.id);
      if (o && h.pos.x != null && h.pos.y != null && h.pos.scene === view.scene.id && (o.pos.x !== h.pos.x || o.pos.y !== h.pos.y)) {
        // the start cell matters only for a figure a person has to lift; a drawn token shows it moving itself
        if (physical && o.pos.x != null && o.pos.y != null && o.pos.scene === view.scene.id) moved.push({ x: o.pos.x, y: o.pos.y, until: 0, kind: 'from' });
        moved.push({ x: h.pos.x, y: h.pos.y, until: 0, kind: 'to' });
      }
    }
    add(moved);
    // only real view changes drive this; `add` is stable in effect
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, physical]);

  useEffect(() => {
    if (nonce.current === placeNonce) return;
    nonce.current = placeNonce;
    if (physical && view) add(heroCells(view));
    // a new placement request from the controlling screen
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [placeNonce]);

  useEffect(() => {
    if (!list.length) return;
    const next = Math.min(...list.map((h) => h.until));
    const id = window.setTimeout(() => setList((cur) => cur.filter((h) => h.until > Date.now())), Math.max(0, next - Date.now()) + 30);
    return () => window.clearTimeout(id);
  }, [list]);

  return list;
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

export function PublicField({ view, pid, testId = 'field', onCell, onDrawn, boardTestId }: {
  view: GameView; pid: string; testId?: string; boardTestId?: string;
  onCell?: (x: number, y: number) => void; onDrawn?: (c: HTMLCanvasElement) => void;
}) {
  const [settings] = useTableSettings(pid);
  const physical = settings.figures === 'physical';
  const seconds = view.display?.figure_highlight_s ?? 10;
  const lit = useFigureHighlights(view, physical, seconds, settings.place_nonce);
  return (
    <div className="pf" data-testid={testId} data-figures={settings.figures}>
      <Board view={view} publicMode hideHeroes={physical} highlights={lit} onCell={onCell} testId={boardTestId ?? `${testId}-board`} onDrawn={onDrawn} />
      <FieldEvent view={view} testId={testId} />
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
          data-testid={h.kind === 'to' ? `${testId}-highlight` : h.kind === 'from' ? `${testId}-highlight-from` : `${testId}-place`} data-x={h.x} data-y={h.y} />
      ))}
    </>
  );
}

/** Human cell name for a figure placement hint: column letter + row number (A1 top-left). */
export function cellName(x: number, y: number): string {
  return x < 26 ? `${String.fromCharCode(65 + x)}${y + 1}` : `${x + 1}:${y + 1}`;
}

/**
 * Physical figures (D1): placed only after the real map has opened — the field highlights every hero's cell for the
 * configured time, the controlling screen can repeat it and confirm the table is ready. Per opened scene; it
 * changes no game state and blocks nothing.
 */
export function PlacementCard({ view, pid }: { view: GameView; pid: string }) {
  const t = useT();
  const [s, patch] = useTableSettings(pid);
  if (s.figures !== 'physical' || !view.scene || s.placed_scene === view.scene.id) return null;
  const heroes = view.heroes.filter((h) => h.alive !== false && h.pos.scene === view.scene?.id && h.pos.x != null && h.pos.y != null);
  return (
    <section className="placement" data-testid="placement" aria-label={t('place.title')}>
      <h3>{t('place.title')}</h3>
      <p>{t('place.text', { s: view.display?.figure_highlight_s ?? 10 })}</p>
      <ul>
        {heroes.map((h) => <li key={h.id}><strong>{h.name}</strong> — {t('place.cell', { cell: cellName(h.pos.x as number, h.pos.y as number) })}</li>)}
      </ul>
      <div className="row">
        <button onClick={() => patch({ place_nonce: (s.place_nonce ?? 0) + 1 })} data-testid="place-again">{t('place.again')}</button>
        <button className="primary" onClick={() => patch({ placed_scene: view.scene!.id })} data-testid="place-ready">{t('place.ready')}</button>
      </div>
    </section>
  );
}
