/**
 * `/game` — the desktop play path after the catalog:
 *   ?campaign=&version=&mode=  → lobby step 1 (creates the lobby/playthrough on «Далее»)
 *   ?playthrough=<id>[&step=1] → lobby while not started, then the screen of the mode:
 *                                solo PC, GM desktop, or the no-GM host (public table + session menu).
 * A finished playthrough opened from the main menu («Продолжить») is resumed from its single save
 * (same heroes, same pinned version); an active one is simply re-joined (live session, not a save).
 */
import { useEffect, useState } from 'react';
import type { ApiError } from '../api/http';
import { MainMenu } from '../app/MainMenu';
import { menuShown } from '../app/menu/menuData';
import { Modal } from '../app/menu/Modal';
import { navigate, useRoute } from '../app/router';
import { describeError } from '../app/ui';
import { useT } from '../i18n';
import { lobby as lobbyApi, play, type Lobby } from './api';
import { GmScreen } from './GmScreen';
import { HostScreen } from './HostScreen';
import { HandoverLobby, LobbyPage, LobbyStep1, type LaunchMode } from './Lobby';
import { loadTableSettings } from './settings';
import { SoloScreen } from './SoloScreen';
import { useGame } from './useGame';
import { useNarrationVoice, useSpeechLine } from './useNarrationVoice';
import { useSpoonScore } from './useSpoonScore';
import { useGameSfx } from './sfx';
import './game.css';

const LAUNCH: LaunchMode[] = ['gm', 'no_gm', 'free_table'];   // «on this computer» is chosen in the party options

export function GameRoute() {
  const t = useT();
  const q = useRoute().query;
  const pid = q.get('playthrough');
  const campaign = q.get('campaign');
  const mode = q.get('mode') as LaunchMode | null;
  if (pid) return <PlaythroughPage pid={pid} step={q.get('step') === '1' ? 1 : 2} err={q.get('err')} />;
  if (campaign && mode && LAUNCH.includes(mode)) return <LobbyStep1 campaign={campaign} version={Number(q.get('version')) || 1} mode={mode} />;
  return <MenuNotice text={t('lobby.no_target')} />;
}

function PlaythroughPage({ pid, step, err }: { pid: string; step: 1 | 2; err: string | null }) {
  const t = useT();
  // D1-06: a saved solo / no-GM game first asks who controls the heroes (when the campaign allows both)
  const [phase, setPhase] = useState<'loading' | 'choose' | 'handover' | 'ready'>('loading');
  const [current, setCurrent] = useState<'solo' | 'no_gm'>('solo');
  // back from the hand-over to the choice: «phones» returns to the waiting hand-over, «this computer» takes the heroes back
  const [handing, setHanding] = useState(false);
  const [handLb, setHandLb] = useState<Lobby | null>(null);
  const [fail, setFail] = useState<ApiError | null>(null);
  const [resuming, setResuming] = useState(false);
  const [busy, setBusy] = useState(false);

  const resume = async () => {
    setResuming(true);
    try {
      await play.resume(pid);
      setPhase('ready');
    } finally {
      setResuming(false);
    }
  };

  useEffect(() => {
    let live = true;
    setPhase('loading');
    play.state(pid).then(async (s) => {
      if (!live) return;
      if (s.status === 'finished' && !s.test) {
        if (s.mode === 'solo' || s.mode === 'no_gm') {
          const lb = await lobbyApi.get(pid).catch(() => null);
          if (!live) return;
          if (lb?.status === 'handover') {
            setHanding(true);
            setHandLb(lb);
            setPhase('handover');
            return;
          }
          const modes = lb?.party.modes ?? [];
          if (modes.includes('solo') && modes.includes('no_gm')) {
            setCurrent(s.mode);
            setPhase('choose');
            return;
          }
        }
        try {
          await resume();
        } catch (e) {
          if (live) setFail(e as ApiError);
        }
        return;
      }
      if (live) setPhase('ready');
    }, (e) => live && setFail(e as ApiError));
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pid]);

  // the hand-over lobby follows the phones taking their heroes
  useEffect(() => {
    if (phase !== 'handover') return;
    const id = window.setInterval(() => void lobbyApi.get(pid).then(setHandLb, () => undefined), 1500);
    return () => window.clearInterval(id);
  }, [phase, pid]);

  const choose = async (control: 'pc' | 'phones') => {
    setBusy(true);
    try {
      if (control === 'phones' && handing) {
        setHandLb(await lobbyApi.get(pid));
        setPhase('handover');
        return;
      }
      const same = (control === 'pc') === (current === 'solo');
      if (same) {
        await resume();
        return;
      }
      await play.control(pid, control);
      if (control === 'pc') {
        setHanding(false);
        await resume();
      } else {
        setHanding(true);
        setHandLb(await lobbyApi.get(pid));
        setPhase('handover');
      }
    } catch (e) {
      setFail(e as ApiError);
    } finally {
      setBusy(false);
    }
  };

  if (fail) return <MenuNotice text={describeError(fail)} error />;
  if (phase === 'choose') {
    const opt = (c: 'pc' | 'phones') => {
      const now = (c === 'pc') === (current === 'solo');
      return (
        <button className={`tb-choice${now ? ' current' : ''}`} disabled={busy || resuming} onClick={() => void choose(c)} data-testid={`continue-${c}`} aria-describedby={`continue-${c}-hint`}>
          <strong>{t(`game.control.${c}`)}{now && <span className="tb-hint"> · {t('game.control.current')}</span>}</strong>
          <span className="tb-hint" id={`continue-${c}-hint`}>{t(`game.control.${c}_hint`)}</span>
        </button>
      );
    };
    return (
      <MainMenu modal={
        <Modal title={t('game.control.title')} onClose={() => navigate('/')} size="medium" testId="continue-control">
          <p>{t('game.control.question')}</p>
          <div className="tb-choices">{opt('pc')}{opt('phones')}</div>
          <p className="tb-hint">{t('game.control.keeps')}</p>
          {resuming && <p className="tb-hint" aria-busy="true">{t('game.resuming')}</p>}
        </Modal>
      } />
    );
  }
  if (phase === 'handover' && handLb) {
    return <HandoverLobby pid={pid} lb={handLb} refresh={() => void lobbyApi.get(pid).then(setHandLb, () => undefined)} onContinue={resume}
      onBack={() => { setCurrent('no_gm'); setPhase('choose'); }} />;
  }
  if (phase !== 'ready') return <MenuWait text={resuming ? t('game.resuming') : t('common.loading')} />;
  return <LivePlaythrough pid={pid} step={step} err={err} />;
}

function LivePlaythrough({ pid, step, err }: { pid: string; step: 1 | 2; err: string | null }) {
  const t = useT();
  const g = useGame(pid);
  const view = g.data?.state;
  // §12: the voice-over plays on the computer of a game without a GM, when the lobby chose «озвучка»
  // U10: the narration, the NPC's line of a dialogue and a trigger's narration share the one speech channel
  const line = useSpeechLine(view, g.logs);
  useSpoonScore(view, 'game');
  const liveMode = g.data?.mode || view?.mode;
  useNarrationVoice(line.key, line.audio,
    (liveMode === 'solo' || liveMode === 'no_gm') && (view?.table?.voice ?? loadTableSettings(pid).voice) === 'voice', 'game', view?.id);   // C-FTS-07: the game's choice
  useGameSfx(g.logs, true);     // §8: short synthesised effects of confirmed results, at master × «Эффекты»
  useEffect(() => {
    if (view && !view.started) void g.refreshLobby();
    // the lobby arrives by WS too; a fetch covers a slow socket
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view?.started]);
  if (!g.data) {
    return g.error ? <div className="g-loading" role="alert">{describeError(g.error)}</div> : <MenuWait text={t('common.loading')} />;
  }
  if (!view?.started) {
    // a playthrough without a lobby (POST /playthroughs, Workshop test without heroes) cannot be set up here
    if (g.lobby) return <LobbyPage pid={pid} lb={g.lobby} step={step} initialErr={err} refresh={() => void g.refreshLobby()} />;
    if (g.lobbyState === 'missing') return <MenuNotice text={t('game.no_lobby_not_started')} error />;
    if (g.lobbyState === 'error' && g.lobbyError) return <MenuNotice text={describeError(g.lobbyError)} error />;
    return <MainMenu modal={<Modal title={t('lobby.title')} onClose={() => navigate('/')}><p className="tb-hint" aria-busy="true">{t('common.loading')}</p></Modal>} />;
  }
  const mode = g.data.mode || view.mode;
  if (mode === 'solo') return <SoloScreen pid={pid} g={g} />;
  if (mode === 'gm' || mode === 'test') return <GmScreen pid={pid} g={g} />;
  return <HostScreen pid={pid} g={g} />;
}

/**
 * 0.3.2 (owner's remark 2): while a game opened FROM the menu loads, the book stays where it was — inert under a clear
 * veil that takes no click and announces the wait — instead of a bare «Загрузка…» page between two screens. Opened
 * directly (no book on screen: a reload, the Workshop's test run) the plain loader as before.
 */
function MenuWait({ text }: { text: string }) {
  const [fromMenu] = useState(menuShown);
  if (!fromMenu) return <div className="g-loading" aria-busy="true">{text}</div>;
  return <MainMenu modal={<div className="tb-menu-wait" role="status" aria-busy="true" data-testid="menu-wait"><span className="tb-sr">{text}</span></div>} />;
}

/** An honest message (error or nothing to show) as a modal over the main menu. */
function MenuNotice({ text, error }: { text: string; error?: boolean }) {
  const t = useT();
  return (
    <MainMenu modal={
      <Modal title={t('game.title')} onClose={() => navigate('/')} size="medium" testId="game-notice">
        <div className={`notice${error ? ' err' : ''}`} role={error ? 'alert' : 'status'} data-testid={error ? 'game-error' : 'game-info'}>{text}</div>
      </Modal>
    } />
  );
}
