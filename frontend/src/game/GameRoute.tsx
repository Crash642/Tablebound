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
import { useRoute } from '../app/router';
import { Shell } from '../app/Shell';
import { describeError } from '../app/ui';
import { useT } from '../i18n';
import { play } from './api';
import { GmScreen } from './GmScreen';
import { HostScreen } from './HostScreen';
import { LobbyPage, LobbyStep1, type LaunchMode } from './Lobby';
import { SoloScreen } from './SoloScreen';
import { useGame } from './useGame';
import './game.css';

const LAUNCH: LaunchMode[] = ['gm', 'no_gm', 'solo', 'free_table'];

export function GameRoute() {
  const t = useT();
  const q = useRoute().query;
  const pid = q.get('playthrough');
  const campaign = q.get('campaign');
  const mode = q.get('mode') as LaunchMode | null;
  if (pid) return <PlaythroughPage pid={pid} step={q.get('step') === '1' ? 1 : 2} err={q.get('err')} />;
  if (campaign && mode && LAUNCH.includes(mode)) {
    return (
      <Shell title={t('lobby.title')} back={`/start?mode=${mode}`}>
        <LobbyStep1 campaign={campaign} version={Number(q.get('version')) || 1} mode={mode} />
      </Shell>
    );
  }
  return (
    <Shell title={t('game.title')} back="/start">
      <p className="page-narrow muted">{t('lobby.no_target')}</p>
    </Shell>
  );
}

function PlaythroughPage({ pid, step, err }: { pid: string; step: 1 | 2; err: string | null }) {
  const t = useT();
  const [ready, setReady] = useState(false);
  const [fail, setFail] = useState<ApiError | null>(null);
  const [resuming, setResuming] = useState(false);

  useEffect(() => {
    let live = true;
    setReady(false);
    play.state(pid).then(async (s) => {
      if (!live) return;
      if (s.status === 'finished' && !s.test) {
        setResuming(true);
        try {
          await play.resume(pid);
        } catch (e) {
          if (live) setFail(e as ApiError);
          return;
        } finally {
          if (live) setResuming(false);
        }
      }
      if (live) setReady(true);
    }, (e) => live && setFail(e as ApiError));
    return () => {
      live = false;
    };
  }, [pid]);

  if (fail) {
    return (
      <Shell title={t('game.title')} back="/">
        <div className="page-narrow notice err" role="alert" data-testid="game-error">{describeError(fail)}</div>
      </Shell>
    );
  }
  if (!ready) return <Shell title={t('game.title')} back="/"><p className="muted" aria-busy="true">{resuming ? t('game.resuming') : t('common.loading')}</p></Shell>;
  return <LivePlaythrough pid={pid} step={step} err={err} />;
}

function LivePlaythrough({ pid, step, err }: { pid: string; step: 1 | 2; err: string | null }) {
  const t = useT();
  const g = useGame(pid);
  const view = g.data?.state;
  useEffect(() => {
    if (view && !view.started) void g.refreshLobby();
    // the lobby arrives by WS too; a fetch covers a slow socket
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view?.started]);
  if (!g.data) {
    return <Shell title={t('game.title')} back="/"><p className="muted" aria-busy="true">{g.error ? describeError(g.error) : t('common.loading')}</p></Shell>;
  }
  if (!view?.started) {
    // a playthrough without a lobby (POST /playthroughs, Workshop test without heroes) cannot be set up here
    let body;
    if (g.lobby) body = <LobbyPage pid={pid} lb={g.lobby} step={step} initialErr={err} refresh={() => void g.refreshLobby()} />;
    else if (g.lobbyState === 'missing') body = <div className="page-narrow notice err" role="alert" data-testid="game-error">{t('game.no_lobby_not_started')}</div>;
    else if (g.lobbyState === 'error' && g.lobbyError) body = <div className="page-narrow notice err" role="alert" data-testid="game-error">{describeError(g.lobbyError)}</div>;
    else body = <p className="muted page-narrow" aria-busy="true">{t('common.loading')}</p>;
    return <Shell title={t('lobby.title')} back="/">{body}</Shell>;
  }
  const mode = g.data.mode || view.mode;
  if (mode === 'solo') return <SoloScreen pid={pid} g={g} />;
  if (mode === 'gm' || mode === 'test') return <GmScreen pid={pid} g={g} />;
  return <HostScreen pid={pid} g={g} />;
}
