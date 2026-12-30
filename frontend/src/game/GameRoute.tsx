/**
 * `/game` — the desktop play path after the catalog:
 *   ?campaign=&version=&mode=  → lobby step 1 (creates the lobby/playthrough on «Далее»)
 *   ?playthrough=<id>[&step=1] → lobby while not started, then the screen of the mode:
 *                                solo PC, GM desktop, or the no-GM host (public table + session menu).
 * A closed playthrough (`finished` by «save and finish», `exited` without saving or by a restart) opened from the main
 * menu («Продолжить») is resumed from its single save (same heroes, same pinned version; a game with phones first asks
 * whether the heroes stay with their phones); an active one is simply
 * re-joined (live session, not a save). S1: the play screen with its controls is shown only for a game the server
 * runs; an ending is looked at as it is.
 */
import { useEffect, useRef, useState } from 'react';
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
import { SoloScreen } from './SoloScreen';
import { useGame } from './useGame';
import { isLeaving } from './leave';
import { useTextHere } from './spoken';
import { useNarrationVoice, useSpeechLine } from './useNarrationVoice';
import { useSpoonScore } from './useSpoonScore';
import { useGameSound, voicedIn } from './sound/useGameSound';
import { useGameSfx } from './sfx';
import { useShown } from './rollStage';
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
  const [phase, setPhase] = useState<'loading' | 'choose' | 'handover' | 'no_save' | 'ready'>('loading');
  const [current, setCurrent] = useState<'solo' | 'no_gm' | 'gm'>('solo');
  const [pcToo, setPcToo] = useState(true);      // the campaign lets this computer play the heroes without a GM
  // back from the hand-over to the choice: «phones» returns to the waiting hand-over, «this computer» takes the heroes back
  const [handing, setHanding] = useState(false);
  const [handLb, setHandLb] = useState<Lobby | null>(null);
  const [fail, setFail] = useState<ApiError | null>(null);
  const [resuming, setResuming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const opening = useRef(0);      // answers of an earlier opening (another game, «try again») are dropped
  const reopen = () => setAttempt((n) => n + 1);

  const resume = async () => {
    const mine = opening.current;
    setResuming(true);
    try {
      await play.resume(pid).catch((e: ApiError) => {
        // it already runs and has gone on (another window of this computer): join it, nothing is rolled back
        if (e.code !== 'unsaved_progress') throw e;
      });
      if (opening.current === mine) setPhase('ready');
    } finally {
      if (opening.current === mine) setResuming(false);
    }
  };

  useEffect(() => {
    let live = true;
    opening.current += 1;
    setFail(null);
    setResuming(false);
    setPhase('loading');
    play.state(pid).then(async (s) => {
      if (!live) return;
      // an ending already told to its last word is only looked at: nothing runs, nobody is asked who controls the heroes
      const ended = !!s.state?.outcome;
      if (!s.test && s.status !== 'active' && !(ended && !s.state?.pause)) {
        if (s.has_save === false) {
          setPhase('no_save');
          return;
        }
        if (!ended && (s.mode === 'solo' || s.mode === 'no_gm' || s.mode === 'gm')) {
          const lb = await lobbyApi.get(pid).catch(() => null);
          if (!live) return;
          const modes = lb?.party.modes ?? [];
          setCurrent(s.mode);
          setPcToo(s.mode !== 'gm' && modes.includes('solo'));
          if (lb?.status === 'handover') {
            setHanding(true);
            setHandLb(lb);
            setPhase('handover');
            return;
          }
          // S2: a phone may be lost between two evenings, so every game with phones asks — with a GM and in a story
          // that is played only from phones too
          if (lb && (s.mode !== 'solo' || modes.includes('no_gm'))) {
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
  }, [pid, attempt]);

  // the hand-over lobby follows the phones taking their heroes
  useEffect(() => {
    if (phase !== 'handover') return;
    const id = window.setInterval(() => void lobbyApi.get(pid).then(setHandLb, () => undefined), 1500);
    return () => window.clearInterval(id);
  }, [phase, pid]);

  const goOn = async () => {
    setBusy(true);
    try {
      await resume();
    } catch (e) {
      setFail(e as ApiError);
    } finally {
      setBusy(false);
    }
  };

  const choose = async (control: 'pc' | 'phones', again = false) => {
    setBusy(true);
    try {
      if (control === 'phones' && handing) {
        setHandLb(await lobbyApi.get(pid));
        setPhase('handover');
        return;
      }
      const same = (control === 'pc') === (current === 'solo');
      if (same && !again) {
        await resume();
        return;
      }
      await play.control(pid, control, again);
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

  if (fail) return <ResumeFailed error={fail} onRetry={reopen} />;
  if (phase === 'no_save') return <MenuNotice title={t('game.closed.title')} text={t('game.closed.no_save')} />;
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
          <div className="tb-choices">
            {current === 'gm' && (
              <button className="tb-choice current" disabled={busy || resuming} onClick={() => void goOn()} data-testid="continue-gm" aria-describedby="continue-gm-hint">
                {/* left half way, the hand-over has already cut the old phones off: there are no «same phones» to promise */}
                <strong>{t(handing ? 'lobby.handover.continue' : 'game.control.gm')}</strong>
                <span className="tb-hint" id="continue-gm-hint">{t(handing ? 'lobby.handover.gm_rest' : 'game.control.gm_hint')}</span>
              </button>
            )}
            {pcToo && opt('pc')}
            {(current !== 'gm' || handing) && opt('phones')}
            {/* a lost or replaced phone: the only way for a new one to take an existing hero */}
            {current !== 'solo' && !handing && (
              <button className="tb-choice" disabled={busy || resuming} onClick={() => void choose('phones', true)} data-testid="continue-phones-again" aria-describedby="continue-phones-again-hint">
                <strong>{t('game.control.phones_again')}</strong>
                <span className="tb-hint" id="continue-phones-again-hint">{t('game.control.phones_again_hint')}</span>
              </button>
            )}
          </div>
          <p className="tb-hint">{t('game.control.keeps')}</p>
          {resuming && <p className="tb-hint" aria-busy="true">{t('game.resuming')}</p>}
        </Modal>
      } />
    );
  }
  if (phase === 'handover' && handLb) {
    return <HandoverLobby pid={pid} lb={handLb} refresh={() => void lobbyApi.get(pid).then(setHandLb, () => undefined)} onContinue={resume}
      onBack={() => { setCurrent((c) => (c === 'gm' ? c : 'no_gm')); setPhase('choose'); }} />;
  }
  if (phase !== 'ready') return <MenuWait text={resuming ? t('game.resuming') : t('common.loading')} />;
  return <LivePlaythrough pid={pid} step={step} err={err} onReopen={reopen} />;
}

function LivePlaythrough({ pid, step, err, onReopen }: { pid: string; step: 1 | 2; err: string | null; onReopen: () => void }) {
  const t = useT();
  const g = useGame(pid);
  const view = g.data?.state, shown = useShown(view ?? null, g.logs);
  // §12: the voice-over plays on the computer of a game without a GM, when the lobby chose «озвучка»
  // U10: the narration, the NPC's line of a dialogue and a trigger's narration share the one speech channel
  const line = useSpeechLine(view, g.logs);
  const liveMode = g.data?.mode || view?.mode;
  const voiced = voicedIn(view, liveMode, pid);   // C-FTS-07: the game's choice
  const set = useGameSound(g, shown, 'game', voiced);     // B5.4: a game with a set of sounds has one director for all of it
  useSpoonScore(set ? null : view, 'game');
  useNarrationVoice(line.key, line.audio, voiced && !set, 'game', view?.id);
  useTextHere(view?.id ?? pid);     // B5.2: the table may leave to this screen what is heard anyway
  useGameSfx(g.logs, !set);     // §8: short synthesised effects of confirmed results, at master × «Эффекты»
  useEffect(() => {
    if (view && !view.started) void g.refreshLobby();
    // the lobby arrives by WS too; a fetch covers a slow socket
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view?.started]);
  // S1: closed behind this screen's back (another window, a restarted app): say so instead of controls the server
  // refuses. A moment's delay: the window that saves or leaves goes to the menu by itself.
  const closed = !!view?.started && !view.outcome && !g.data?.test && !!g.data?.status && g.data.status !== 'active';
  const [shut, setShut] = useState(false);
  useEffect(() => {
    if (!closed) {
      setShut(false);
      return;
    }
    const id = window.setTimeout(() => setShut(!isLeaving()), 700);
    return () => window.clearTimeout(id);
  }, [closed]);
  if (closed && shut) return <ClosedGame status={g.data!.status} saved={g.data!.has_save !== false} onContinue={onReopen} />;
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

/** S1: the server does not run this game any more. */
function ClosedGame({ status, saved, onContinue }: { status: string; saved: boolean; onContinue: () => void }) {
  const t = useT();
  if (!saved) return <MenuNotice title={t('game.closed.title')} text={t('game.closed.no_save')} />;
  return (
    <MainMenu modal={
      <Modal title={t('game.closed.title')} onClose={() => navigate('/')} size="medium" testId="game-closed"
        footer={<>
          <button type="button" className="tb-btn" onClick={() => navigate('/')} data-testid="game-closed-menu">{t('play.end.to_menu')}</button>
          <button type="button" className="tb-btn primary" data-autofocus onClick={onContinue} data-testid="game-closed-continue">{t('game.closed.continue')}</button>
        </>}>
        <p role="status">{t(status === 'finished' ? 'game.closed.finished' : 'game.closed.exited')}</p>
      </Modal>
    } />
  );
}

/** S1: the save is still there — the answer did not come or the server refused; the player may simply try again. */
function ResumeFailed({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  const t = useT();
  if (error.status === 404) return <MenuNotice text={describeError(error)} error />;
  return (
    <MainMenu modal={
      <Modal title={t('game.resume_failed.title')} onClose={() => navigate('/')} size="medium" testId="resume-failed"
        footer={<>
          <button type="button" className="tb-btn" onClick={() => navigate('/')} data-testid="resume-menu">{t('play.end.to_menu')}</button>
          <button type="button" className="tb-btn primary" data-autofocus onClick={onRetry} data-testid="resume-retry">{t('game.resume_failed.retry')}</button>
        </>}>
        <div className="notice err" role="alert" data-testid="game-error">{describeError(error)}</div>
        <p className="tb-hint">{t('game.resume_failed.keeps')}</p>
      </Modal>
    } />
  );
}

/** An honest message (error or nothing to show) as a modal over the main menu. */
function MenuNotice({ title, text, error }: { title?: string; text: string; error?: boolean }) {
  const t = useT();
  return (
    <MainMenu modal={
      <Modal title={title ?? t('game.title')} onClose={() => navigate('/')} size="medium" testId="game-notice">
        <div className={`notice${error ? ' err' : ''}`} role={error ? 'alert' : 'status'} data-testid={error ? 'game-error' : 'game-info'}>{text}</div>
      </Modal>
    } />
  );
}
