/**
 * Solo on the PC (§6.2): 75% map, 25% the panel of the own hero(es) — the same engine view and commands
 * as the phone, not a second game. Escape opens the session menu. A projector/phone is optional.
 */
import { useEffect, useMemo, useState } from 'react';
import { useT } from '../i18n';
import { Board } from './Board';
import { useDefs } from './names';
import {
  Abilities, CellActions, ChallengesPanel, DialoguePanel, ErrorLine, HeroSheet, Inventory, LogList, PausePanel, PendingCheck, QuestList, Tabs, TeamList, TurnBar, LastCheck, turnState, TurnHint, TurnBanner,
  CLOSES_PANEL,
} from './panels';
import { SessionMenu, useEscapeMenu } from './SessionMenu';
import type { GameView, MeView } from './types';
import type { GameHandle } from './useGame';

export function myHeroes(view: GameView): MeView[] {
  // several heroes on one device: hero_view of the first one (viewer/me) + `mine` cards for all of them
  if (view.mine && Object.keys(view.mine).length) return view.heroes.filter((h) => view.mine![h.id]).map((h) => ({ ...h, ...view.mine![h.id] }));
  if (view.me) return [view.me];
  return [];
}

export function defIds(view: GameView, mine: MeView[]): string[] {
  const ids: string[] = [];
  for (const m of mine) {
    ids.push(...m.inventory, ...m.abilities, ...Object.values(m.equipped ?? {}).filter(Boolean) as string[], ...m.statuses.map((s) => s.effect));
    if (m.class_id) ids.push(m.class_id);
  }
  for (const h of view.heroes) if (h.class_id) ids.push(h.class_id);
  for (const o of view.objects) ids.push(...(o.contents ?? []));
  return ids;
}

export function SoloScreen({ pid, g }: { pid: string; g: GameHandle }) {
  const t = useT();
  const [menu, setMenu] = useEscapeMenu();
  const [sel, setSel] = useState<{ x: number; y: number } | null>(null);
  const [tab, setTab] = useState<'hero' | 'inv' | 'log' | 'quests'>('hero');
  const view = g.data?.state ?? null;
  const mine = useMemo(() => (view ? myHeroes(view) : []), [view]);
  const nameOf = useDefs(view ? defIds(view, mine) : [], view?.names);
  const activeMine = mine.find((m) => m.id === view?.turn.active) ?? null;
  const [focusId, setFocusId] = useState<string | null>(null);
  const hero = activeMine ?? mine.find((m) => m.id === focusId) ?? mine[0] ?? null;
  const ts = view ? turnState(view, activeMine?.id, g.busy) : null;
  const myTurn = !!ts?.myTurn;
  const canAct = !!ts?.canAct;
  // per controlled hero when the view carries it (legal_moves_by_hero), else the single viewer's list
  const reachable = useMemo(() => {
    if (!myTurn || !hero || !view) return [];
    if (view.legal_moves_by_hero?.[hero.id]) return view.legal_moves_by_hero[hero.id];
    return view.legal_moves && view.viewer === hero.id ? view.legal_moves : [];
  }, [myTurn, hero, view]);
  // D19: the shared setting hides only the highlight; a click on a reachable cell still offers "move"
  const legal = view?.display?.show_moves === false ? [] : reachable;
  const isLegal = canAct && !!sel && reachable.some(([x, y]) => x === sel.x && y === sel.y);
  const target = useMemo(() => {
    if (!sel || !view) return null;
    return view.enemies.find((e) => e.pos.x === sel.x && e.pos.y === sel.y && e.alive)?.id ?? null;
  }, [sel, view]);

  useEffect(() => {
    if (activeMine) setFocusId(activeMine.id);
  }, [activeMine]);

  if (!view) {
    return <div className="g-loading" aria-busy="true">{g.error ? String(g.error.message || g.error.code) : t('common.loading')}</div>;
  }
  // P6: a committed map action closes the cell panel it came from (no stale buttons of a used object / taken item)
  const cmd = async (type: string, payload?: Record<string, unknown>) => {
    const from = sel;   // the panel this command came from
    const r = await g.command(type, payload);
    // close only THAT panel: when the answer is late the player may already have picked another cell (the
    // intermittent e2e failure: a late move answer wiped the next cell's panel)
    if (r?.status === 'committed' && CLOSES_PANEL.has(type)) setSel((cur) => (cur === from ? null : cur));
    return r;
  };

  return (
    <div className="g-solo" data-testid="solo-screen">
      <main className="g-map-area">
        <TurnBar view={view}>
          <span className="grow" />
          <span className={`live live-${g.live}`} title={t(`play.live.${g.live}`)} data-testid="live-status">{t(`play.live.${g.live}`)}</span>
          <button onClick={() => setMenu(true)} data-testid="open-menu" aria-keyshortcuts="Escape">{t('session.menu')}</button>
        </TurnBar>
        <TurnBanner view={view} />
        <Board view={view} legal={legal} selected={sel} activeId={view.turn.active} meId={hero?.id} onCell={(x, y) => setSel({ x, y })} />
        {view.pause && <div className="g-overlay"><PausePanel view={view} heroIds={mine.map((m) => m.id)} cmd={cmd} logs={g.logs} host /></div>}
      </main>
      <aside className="g-side" aria-label={t('play.hero_panel')}>
        {mine.length > 1 && (
          <div className="row hero-switch" role="group" aria-label={t('play.my_heroes')}>
            {mine.map((m) => (
              <button key={m.id} className={m.id === hero?.id ? 'active' : ''} onClick={() => setFocusId(m.id)}>{m.name}{m.id === view.turn.active ? ' ●' : ''}</button>
            ))}
          </div>
        )}
        <ErrorLine err={g.lastError} onClose={g.clearError} />
        <PendingCheck view={view} heroIds={mine.map((m) => m.id)} cmd={cmd} nameOf={nameOf} />
        <LastCheck view={view} logs={g.logs} />
        <DialoguePanel view={view} cmd={cmd} />
        <ChallengesPanel view={view} heroIds={mine.map((m) => m.id)} cmd={cmd} />
        {hero && (
          <div className="row">
            <TurnHint view={view} heroId={activeMine?.id} />
            <button className="primary" disabled={!ts?.canEnd} onClick={() => void cmd('end_turn', { hero: hero.id })} data-testid="end-turn">{t('play.end_turn')}</button>
          </div>
        )}
        <CellActions view={view} hero={activeMine} cell={sel} legal={isLegal} cmd={cmd} canAct={canAct} nameOf={nameOf} />
        <Tabs label={t('play.hero_panel')} value={tab} onChange={setTab} tabs={[
          { key: 'hero', label: t('play.tab.hero') }, { key: 'inv', label: t('play.tab.inventory') },
          { key: 'quests', label: t('play.tab.quests') }, { key: 'log', label: t('play.tab.log') },
        ]} />
        <div className="g-tab-body">
          {tab === 'hero' && hero && (
            <>
              <HeroSheet me={hero} nameOf={nameOf} />
              <Abilities me={hero} nameOf={nameOf} cmd={cmd} canAct={canAct && hero.id === activeMine?.id} target={target} />
              <h4>{t('play.team')}</h4>
              <TeamList view={view} nameOf={nameOf} />
            </>
          )}
          {tab === 'inv' && hero && <Inventory me={hero} nameOf={nameOf} cmd={cmd} canAct={canAct && hero.id === activeMine?.id} target={target} />}
          {tab === 'quests' && <QuestList view={view} me={hero?.id} />}
          {tab === 'log' && <LogList view={view} logs={g.logs} nameOf={nameOf} />}
        </div>
      </aside>
      {menu && <SessionMenu pid={pid} revision={g.data?.revision ?? 0} correction={g.data?.state?.display?.projector_correction ?? null} onClose={() => setMenu(false)} />}
    </div>
  );
}
