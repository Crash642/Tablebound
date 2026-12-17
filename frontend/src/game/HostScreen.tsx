/**
 * No-GM group host on the PC (§6.2, D2): the computer shows the same clean public field as the projector (the server
 * gives the host the public view — never a hero's private data, never GM powers); phones play the heroes. The host
 * column (turn, team, quests, journal, placing physical figures) is this computer's own and never projected.
 * Escape: session menu with pairing (reconnect a phone), save and finish / exit, the table window.
 */
import { useState } from 'react';
import { describeError } from '../app/ui';
import { useT } from '../i18n';
import { lobby as lobbyApi, type Invite } from './api';
import { InviteCard } from './Lobby';
import { PlacementCard, PublicField } from './PublicField';
import { useDefs } from './names';
import { ErrorLine, LogList, PausePanel, PendingCheck, QuestList, TeamList, TurnBar, LastCheck } from './panels';
import { SessionMenu, useEscapeMenu } from './SessionMenu';
import { useCampaignName } from './SoloScreen';
import type { GameHandle } from './useGame';

export function HostScreen({ pid, g }: { pid: string; g: GameHandle }) {
  const t = useT();
  const [menu, setMenu] = useEscapeMenu();
  const [invite, setInvite] = useState<Invite | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const view = g.data?.state ?? null;
  const title = useCampaignName(pid);
  const nameOf = useDefs(view ? view.heroes.map((h) => h.class_id ?? '').filter(Boolean) : [], view?.names);
  if (!view) return <div className="g-loading" aria-busy="true">{t('common.loading')}</div>;
  const cmd = (type: string, payload?: Record<string, unknown>) => g.command(type, payload);
  return (
    <div className="g-host" data-testid="host-screen">
      <main className="g-field" aria-label={t('play.field')}>
        <h1 className="g-sr">{title ?? view.scene?.name ?? t('host.panel')}</h1>
        <PublicField view={view} pid={pid} testId="field" />
      </main>
      <aside className="g-side host-side" aria-label={t('host.panel')}>
        <TurnBar view={view}>
          <span className="grow" />
          <span className={`live live-${g.live}`} data-testid="live-status">{t(`play.live.${g.live}`)}</span>
          <button onClick={() => setMenu(true)} data-testid="open-menu">{t('session.menu')}</button>
        </TurnBar>
        <PlacementCard view={view} pid={pid} />
        {view.pause && <PausePanel view={view} heroIds={[]} cmd={cmd} logs={g.logs} host />}
        <ErrorLine err={g.lastError} onClose={g.clearError} />
        <PendingCheck view={view} heroIds={[]} cmd={cmd} nameOf={nameOf} />
        <LastCheck view={view} logs={g.logs} />
        <h4>{t('play.team')}</h4>
        <TeamList view={view} nameOf={nameOf} />
        <h4>{t('play.tab.quests')}</h4>
        <QuestList view={view} />
        <h4>{t('play.tab.log')}</h4>
        <LogList view={view} logs={g.logs} nameOf={nameOf} />
      </aside>
      {menu && (
        <SessionMenu pid={pid} revision={g.data?.revision ?? 0} correction={g.data?.state?.display?.projector_correction ?? null} onClose={() => setMenu(false)}>
          <button onClick={() => lobbyApi.invite(pid, 'hero').then(setInvite, (e) => setErr(describeError(e)))} data-testid="host-invite">{t('lobby.invite_hero')}</button>
          {invite && <InviteCard invite={invite} />}
          {err && <div className="notice err">{err}</div>}
        </SessionMenu>
      )}
    </div>
  );
}
