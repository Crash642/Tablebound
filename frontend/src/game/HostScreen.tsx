/**
 * No-GM group host on the PC (§6.2, D2): the computer shows the same clean public field as the projector (the server
 * gives the host the public view — never a hero's private data, never GM powers); phones play the heroes. The host
 * column (turn, team, quests, journal, placing physical figures) is this computer's own and never projected.
 * Escape: session menu with pairing (reconnect a phone), save and finish / exit, the table window.
 * D2-09: when this screen is the ONLY shared display, «field only» gives the public field the whole area; the host
 * tools stay one click (or Escape) away behind a quiet corner button, which also signals when the game waits for
 * the host (a pause, figures to place). Remembered per playthrough in this browser.
 */
import { useState } from 'react';
import { useBack } from '../app/router';
import { describeError } from '../app/ui';
import { useT } from '../i18n';
import { lobby as lobbyApi, type Invite } from './api';
import { InviteCard } from './Lobby';
import { PlacementCard, PublicField, useTableSettings } from './PublicField';
import { useDefs } from './names';
import { useShown, useTellMaps } from './rollStage';
import { DialoguePanel, ErrorLine, LogList, OutcomeCard, PausePanel, QuestList, TeamList, TurnBar } from './panels';
import { RecapCard, useRecap } from './recap';
import { LastCheck, PhysicalRoll } from './rolls';
import { SessionMenu, useEscapeMenu } from './SessionMenu';
import { useCampaignName } from './SoloScreen';
import { isLive, type GameHandle } from './useGame';

export function HostScreen({ pid, g }: { pid: string; g: GameHandle }) {
  const t = useT();
  const [menu, setMenu] = useEscapeMenu(isLive(g));
  const [invite, setInvite] = useState<Invite | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const view = useShown(g.data?.state ?? null, g.logs);   // U3: the party's health follows the dice on the field
  useTellMaps(g.say, g.logs, g.logCursor.seq);            // the phones tell an enemy's answer after this field
  const title = useCampaignName(pid);
  const nameOf = useDefs(view ? view.heroes.map((h) => h.class_id ?? '').filter(Boolean) : [], view?.names);
  const [local, patchLocal] = useTableSettings(pid);
  const clean = !!local.host_clean;
  useBack(!!invite, () => setInvite(null));
  const recap = useRecap(view, 'host');
  if (!view) return <div className="g-loading" aria-busy="true">{t('common.loading')}</div>;
  const cmd = (type: string, payload?: Record<string, unknown>) => g.command(type, payload);
  // something only the host column can answer: a pause, a pending check, the finished game, figures still to be placed
  const byPc = view.heroes.filter((h) => h.by_pc).map((h) => h.id);
  const talk = view.world?.dialogue;
  // everybody is asked, or a hero whose phone was given up speaks: the computer keeps the talk going
  const asked = !!talk && (!!talk.party || byPc.includes(talk.hero));
  const waiting = asked || !!view.pause || !!view.pending || !!view.outcome || (view.table?.figures === 'physical' && !view.table?.ready);
  return (
    <div className={`g-host${clean ? ' clean' : ''}`} data-testid="host-screen" data-clean={clean ? '1' : '0'}>
      <main className="g-field" aria-label={t('play.field')}>
        <h1 className="g-sr">{title ?? view.scene?.name ?? t('host.panel')}</h1>
        <PublicField view={view} pid={pid} testId="field" logs={g.logs} logEpoch={g.logCursor.epoch} />
        {clean && (
          <button className={`host-tools${waiting ? ' waiting' : ''}`} onClick={() => patchLocal({ host_clean: false })} data-testid="host-tools"
            title={t('host.tools')} aria-label={waiting ? t('host.tools_waiting') : t('host.tools')}>
            <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" /></svg>
          </button>
        )}
      </main>
      {!clean && <aside className="g-side host-side" aria-label={t('host.panel')}>
        <TurnBar view={view}>
          <span className="grow" />
          <span className={`live live-${g.live}`} data-testid="live-status">{t(`play.live.${g.live}`)}</span>
          <button onClick={() => patchLocal({ host_clean: true })} data-testid="host-clean" title={t('host.clean_hint')}>{t('host.clean')}</button>
          <button onClick={() => setMenu(true)} data-testid="open-menu">{t('session.menu')}</button>
        </TurnBar>
        <PlacementCard view={view} pid={pid} />
        {recap.show && <RecapCard view={view} nameOf={nameOf} onClose={recap.dismiss} />}
        {view.pause && <PausePanel view={view} heroIds={[]} cmd={cmd} logs={g.logs} host busy={g.busy} />}
        {asked && <DialoguePanel view={view} logs={g.logs} heroIds={byPc} host shared cmd={cmd} busy={g.busy} />}
        {view.outcome && !view.pause && <OutcomeCard view={view} logs={g.logs} host saved={!isLive(g)} />}
        <ErrorLine err={g.lastError} onClose={g.clearError} />
        {/* the computer enters the dice of a hero whose phone was revoked (audit C-SRV-01) */}
        <PhysicalRoll view={view} heroIds={byPc} cmd={cmd} />
        <LastCheck view={view} logs={g.logs} nameOf={nameOf} />
        <h4>{t('play.team')}</h4>
        <TeamList view={view} nameOf={nameOf} />
        <h4>{t('play.tab.quests')}</h4>
        <QuestList view={view} />
        <h4>{t('play.tab.log')}</h4>
        <LogList view={view} logs={g.logs} nameOf={nameOf} />
      </aside>}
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
