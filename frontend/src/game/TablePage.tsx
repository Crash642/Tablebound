/**
 * `/table/<pid>` — the table display / projector (§3.2, §6.2, D2): the PUBLIC view only (WS `as=display`; this
 * page never polls a route that could return more): the whole location with the grid, fog fully hidden, visible
 * tokens and objects — physical heroes are not drawn again; their real start/destination cells and the placement
 * cells are highlighted for the configured time (a display setting, never a turn timer) —, the teller's words as
 * subtitles while the game is paused (by themselves only what is not heard anyway, on a free edge; the session menu of the
 * computer keeps them at one edge or off the table; the voice does not depend on it), and blackout. No panels, no HUD, no private data.
 */
import { useEffect, useState } from 'react';
import { useT } from '../i18n';
import { Board } from './Board';
import { PlaneFx } from './BoardFx';
import { ProjectorTable } from './CalibratedTable';
import { bigEvent, gridHiddenFor, HighlightMarks, isPhysical, useEventEffects, useFigureHighlights, useTableSettings } from './PublicField';
import { useGameSfx } from './sfx';
import { useGame } from './useGame';
import { useNarrationVoice, useSpeechLine } from './useNarrationVoice';
import { useSpoonScore } from './useSpoonScore';
import { useGameSound, voicedIn } from './sound/useGameSound';
import { PublicRolls } from './publicRolls';
import { useScene } from './scene/useScene';
import { useNeeded } from './spoken';
import { FieldEvent, wordsOf } from './Subtitles';
import { useDiceBusy, useShown, useTellMaps } from './rollStage';
import './game.css';

export function TablePage({ pid }: { pid: string }) {
  const t = useT();
  const g = useGame(pid, { as: 'display', noPoll: true });
  const [settings] = useTableSettings(pid);
  const [cal, setCal] = useState<'calibrated' | 'no_profile' | null>(null);
  const view = useShown(g.data?.state ?? null, g.logs);   // U3: health and the fallen follow the dice on this map
  const dice = useDiceBusy(g.logs);
  useTellMaps(g.say, g.logs, g.logCursor.seq);
  const physical = isPhysical(view);   // the lobby's choice from the public view, not this browser's storage
  const figures = useFigureHighlights(view, view?.display?.figure_highlight_s ?? 10);
  const fx = useEventEffects(view);
  const lit = [...figures, ...fx];
  const scene = useScene(view, { audience: 'public', heroes: !physical, hold: dice, epoch: g.logCursor.epoch, where: 'table' });
  // C-FTS-05: with Settings → «Устройство вывода: окно проектора» the game's voice and effects play here, not in the game window
  const line = useSpeechLine(view, g.logs);
  const mode = g.data?.mode || view?.mode;
  const voice = voicedIn(view, mode, pid);
  const set = useGameSound(g, view, 'table', voice);       // B5.4
  useSpoonScore(set ? null : view, 'table');
  useNarrationVoice(line.key, line.audio, voice && !set, 'table', view?.id);
  // B5.2: the words on the table — by themselves only what is not heard anyway, or as the computer has it
  const words = wordsOf(view?.display), needed = useNeeded(view?.id ?? pid, line.key?.startsWith('pause:') ? line.key : null, voice && !!line.audio);
  useGameSfx(g.logs, !set, 'table');

  useEffect(() => {
    document.body.classList.add('display-body');
  }, []);

  const blackout = settings.blackout ?? false;
  // D22: projector correction is the computer's saved setting (Settings → Game), the same for every table window
  const corrected = view?.display?.projector_correction ?? false;
  const board = (onDrawn?: (c: HTMLCanvasElement) => void) => view && (
    <Board view={view} publicMode hideHeroes={physical} highlights={lit} gridHidden={!dice && gridHiddenFor(view)} testId="table-board" onDrawn={onDrawn} scene={scene} logs={g.logs} />
  );
  // all that lies on the map without being painted on it goes with the map: into the plane of a calibrated table, once
  const over = view && (
    <>
      <FieldEvent view={view} testId="table" on={!dice && words.mode !== 'hide' && (words.mode !== 'auto' || needed)} words={words} />
      <PublicRolls view={view} logs={g.logs} epoch={g.logCursor.epoch} testId="table-roll" event={bigEvent(view)} />
    </>
  );
  return (
    <div className="g-table" data-testid="table-display"
      onDoubleClick={() => (document.fullscreenElement ? void document.exitFullscreen() : void document.documentElement.requestFullscreen().catch(() => null))}>
      {!blackout && view && (corrected
        ? <ProjectorTable onState={setCal} flat={board()} renderBoard={board} over={over} marks={<PlaneFx view={view} logs={g.logs} />} />
        : <>{board()}{over}</>)}
      {!blackout && corrected && cal === 'no_profile' && <div className="g-table-calnote" data-testid="table-calibration" data-state={cal}>{t('table.no_profile')}</div>}
      {corrected && cal === 'calibrated' && <div className="g-sr" data-testid="table-calibration" data-state={cal} />}
      {blackout && <div className="g-blackout" data-testid="table-blackout" />}
      {!blackout && <HighlightMarks lit={lit} testId="table" />}
      {!view && <div className="g-table-wait">{g.live === 'offline' ? t('table.offline') : t('table.waiting')}</div>}
      {g.live === 'offline' && view && <div className="g-table-offline" title={t('table.offline')} />}
    </div>
  );
}
