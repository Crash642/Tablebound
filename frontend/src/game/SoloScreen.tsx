/**
 * Solo on the PC (D2): ~75 % the shared field (clean: the whole location, grid, fog, figures — no HUD, no reachable
 * cells, no zoom/pan) and ~25 % the SAME player interface as the phone (`PlayerPanel`: one set of components, one
 * state, one command contract). A click on the field selects that cell in the panel (the personal map shows it);
 * the session menu (Escape) and the physical-figure placement live in the panel, never on the field.
 */
import { useEffect, useState } from 'react';
import { useT } from '../i18n';
import { lobby as lobbyApi } from './api';
import { useShown } from './rollStage';
import { PlayerPanel } from './PlayerPanel';
import { PlacementCard, PublicField } from './PublicField';
import { SessionMenu, useEscapeMenu } from './SessionMenu';
import { isLive, type GameHandle } from './useGame';

export { defIds, myHeroes } from './heroes';

/** The campaign's public name for the panel header (from the lobby, which outlives the start). */
export function useCampaignName(pid: string): string | undefined {
  const [name, setName] = useState<string | undefined>();
  useEffect(() => {
    let live = true;
    lobbyApi.get(pid).then((l) => live && setName(l.campaign.name ?? undefined), () => null);
    return () => {
      live = false;
    };
  }, [pid]);
  return name;
}

export function SoloScreen({ pid, g }: { pid: string; g: GameHandle }) {
  const t = useT();
  const [menu, setMenu] = useEscapeMenu(isLive(g));
  const [sel, setSel] = useState<{ x: number; y: number } | null>(null);
  const title = useCampaignName(pid);
  const view = useShown(g.data?.state ?? null, g.logs);   // U3: the health of the field and of the panel follow the dice
  if (!view) {
    return <div className="g-loading" aria-busy="true">{g.error ? String(g.error.message || g.error.code) : t('common.loading')}</div>;
  }
  return (
    <div className="g-solo" data-testid="solo-screen">
      <main className="g-field" aria-label={t('play.field')}>
        <PublicField view={view} pid={pid} testId="field" onCell={(x, y) => setSel({ x, y })} logs={g.logs} logEpoch={g.logCursor.epoch} />
      </main>
      <aside className="g-side-panel" aria-label={t('play.hero_panel')}>
        <PlayerPanel g={{ ...g, data: { ...g.data!, state: view } }} layout="side" sel={sel} setSel={setSel} title={title}
          extra={<PlacementCard view={view} pid={pid} />}
          menu={(
            <button className="pp-menu-btn" onClick={() => setMenu(true)} data-testid="open-menu" aria-keyshortcuts="Escape" aria-label={t('session.menu')} title={t('session.menu')}>
              <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>
            </button>
          )} />
      </aside>
      {menu && <SessionMenu pid={pid} revision={g.data?.revision ?? 0} correction={g.data?.state?.display?.projector_correction ?? null} onClose={() => setMenu(false)} />}
    </div>
  );
}
