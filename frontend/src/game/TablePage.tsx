/**
 * `/table/<pid>` — the table display / projector (§3.2, §6.2): the PUBLIC view only (WS `as=display`; this
 * page never polls a route that could return more), explored cells and fog, visible tokens and objects,
 * the highlight of an accepted destination for the configured duration (display setting, not a turn timer),
 * a narrative overlay while the game is paused, and blackout. No panels, no private data.
 */
import { useEffect, useRef, useState } from 'react';
import { useT } from '../i18n';
import { Board, type Highlight } from './Board';
import { ProjectorTable } from './CalibratedTable';
import { loadTableSettings, type TableSettings } from './settings';
import type { GameView } from './types';
import { useGame } from './useGame';
import './game.css';

export function TablePage({ pid }: { pid: string }) {
  const t = useT();
  const g = useGame(pid, { as: 'display', noPoll: true });
  const [settings, setSettings] = useState<TableSettings>(() => loadTableSettings(pid));
  const [hl, setHl] = useState<Highlight | null>(null);
  const [cal, setCal] = useState<'calibrated' | 'no_profile' | null>(null);
  const prev = useRef<GameView | null>(null);
  const view = g.data?.state ?? null;

  useEffect(() => {
    document.body.classList.add('display-body');
    const onStorage = () => setSettings(loadTableSettings(pid));
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, [pid]);

  // highlight the cell a hero actually ended on after an accepted move
  useEffect(() => {
    const p = prev.current;
    prev.current = view;
    if (!p || !view || p.scene?.id !== view.scene?.id) return;
    for (const h of view.heroes) {
      const o = p.heroes.find((x) => x.id === h.id);
      if (o && h.pos.x != null && h.pos.y != null && (o.pos.x !== h.pos.x || o.pos.y !== h.pos.y)) {
        setHl({ x: h.pos.x, y: h.pos.y, until: Date.now() + settings.highlight_s * 1000 });
      }
    }
  }, [view, settings.highlight_s]);

  useEffect(() => {
    if (!hl) return;
    const id = window.setTimeout(() => setHl(null), Math.max(0, hl.until - Date.now()) + 50);
    return () => window.clearTimeout(id);
  }, [hl]);

  const blackout = settings.blackout ?? false;
  // D22: projector correction is the computer's saved setting (Settings → Game), the same for every table window
  const corrected = view?.display?.projector_correction ?? false;
  const board = (onDrawn?: (c: HTMLCanvasElement) => void) => view && (
    <Board view={view} publicMode highlight={hl} activeId={view.turn.active} testId="table-board" onDrawn={onDrawn} />
  );
  return (
    <div className="g-table" data-testid="table-display"
      onDoubleClick={() => (document.fullscreenElement ? void document.exitFullscreen() : void document.documentElement.requestFullscreen().catch(() => null))}>
      {!blackout && view && (corrected
        ? <ProjectorTable onState={setCal} flat={board()} renderBoard={board} />
        : board())}
      {!blackout && corrected && cal === 'no_profile' && <div className="g-table-calnote" data-testid="table-calibration" data-state={cal}>{t('table.no_profile')}</div>}
      {corrected && cal === 'calibrated' && <div className="g-sr" data-testid="table-calibration" data-state={cal} />}
      {blackout && <div className="g-blackout" data-testid="table-blackout" />}
      {!blackout && hl && <div className="g-sr" data-testid="table-highlight" data-x={hl.x} data-y={hl.y} />}
      {!blackout && view?.pause && (
        <div className="g-table-narrative" data-testid="table-narrative" role="status">
          <p>{view.pause.text || view.world?.narrative?.text || (view.pause.kind === 'transition' && view.pause.to_scene_name ? t('play.pause.to_scene', { name: view.pause.to_scene_name }) : t(`play.pause.${view.pause.kind}`))}</p>
        </div>
      )}
      {!view && <div className="g-table-wait">{g.live === 'offline' ? t('table.offline') : t('table.waiting')}</div>}
      {g.live === 'offline' && view && <div className="g-table-offline" title={t('table.offline')} />}
    </div>
  );
}
