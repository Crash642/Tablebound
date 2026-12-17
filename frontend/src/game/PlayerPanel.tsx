/**
 * D2: ONE personal player interface for the phone (full screen) and the solo PC (the right ~25 %): the same
 * components, the same state (`GameHandle` — one view, one command contract), no iframe, no second game.
 * Layout follows the approved mobile reference (V5): campaign + turn status on top, the hero card with HP and the
 * backpack beside it, states, the scene with the PERSONAL map (legal destinations are shown only here, framed
 * around the hero so every legal target stays reachable; pan/zoom allowed), contextual actions, «Завершить ход»,
 * and the secondary sections (hero sheet, items, quests, journal, team) as their own screens with a way back.
 * Private data comes only from this client's own view; nothing here reaches the shared field.
 */
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { HeroBadge } from '../app/menu/art';
import { useT } from '../i18n';
import { Board } from './Board';
import { useDefs } from './names';
import {
  Abilities, CellActions, ChallengesPanel, charName, DialoguePanel, ErrorLine, HeroSheet, Inventory, LastCheck, LogList, PausePanel, PendingCheck,
  QuestList, Statuses, TeamList, TurnBanner, TurnBar, turnState, CLOSES_PANEL,
} from './panels';
import { defIds, myHeroes } from './heroes';
import type { MeView } from './types';
import type { GameHandle } from './useGame';
import './player.css';

export type PanelTab = 'map' | 'hero' | 'items' | 'quests' | 'journal' | 'team';
type Cell = { x: number; y: number } | null;

function NavIcon({ k }: { k: PanelTab }) {
  const p = { stroke: 'currentColor', strokeWidth: 1.8, fill: 'none', strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const };
  return (
    <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true">
      {k === 'map' && <><path {...p} d="M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2Z" /><path {...p} d="M9 4v14M15 6v14" /></>}
      {k === 'hero' && <><circle {...p} cx="12" cy="8" r="4" /><path {...p} d="M4 21c1-5 4-7 8-7s7 2 8 7" /></>}
      {k === 'items' && <><path {...p} d="M6 9h12l1 11H5Z" /><path {...p} d="M9 9V7a3 3 0 0 1 6 0v2" /><path {...p} d="M9 13h6" /></>}
      {k === 'quests' && <><path {...p} d="M6 3h12v18l-6-4-6 4Z" /></>}
      {k === 'journal' && <><path {...p} d="M4 5c3-1 6-1 8 1v14c-2-2-5-2-8-1Z" /><path {...p} d="M20 5c-3-1-6-1-8 1v14c2-2 5-2 8-1Z" /></>}
      {k === 'team' && <><circle {...p} cx="9" cy="8" r="3.5" /><circle {...p} cx="17" cy="9" r="2.8" /><path {...p} d="M3 20c1-4 3-6 6-6s5 2 6 6M15 15c3 0 5 2 6 5" /></>}
    </svg>
  );
}

export function PlayerPanel({ g, layout, sel, setSel, menu, extra, title }: {
  g: GameHandle;
  layout: 'phone' | 'side';
  /** the selected cell is shared with the solo PC's field (a click there selects here) */
  sel: Cell;
  setSel: (c: Cell | ((cur: Cell) => Cell)) => void;
  /** session menu / extra controls of the host device (solo PC) — never on the shared field */
  menu?: ReactNode;
  /** host-device cards above the hero (solo PC: placing physical figures) */
  extra?: ReactNode;
  title?: string;
}) {
  const t = useT();
  const view = g.data!.state!;
  const mine = useMemo(() => myHeroes(view), [view]);
  const [tab, setTab] = useState<PanelTab>('map');
  const [focusId, setFocusId] = useState<string | null>(null);
  // UX audit: on a phone the actions of a tapped cell sit below the map — bring them into sight (the map stays)
  const actionsRef = useRef<HTMLDivElement | null>(null);
  const selKey = sel ? `${sel.x},${sel.y}` : '';
  useEffect(() => {
    if (layout !== 'phone' || !selKey || !actionsRef.current) return;
    const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    actionsRef.current.scrollIntoView({ block: 'nearest', behavior: still ? 'auto' : 'smooth' });
  }, [selKey, layout]);
  // UX-02: a check / pause / dialogue that appears under the map is brought into sight without moving the map
  const interactRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    const el = interactRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    let h = el.offsetHeight;
    const ro = new ResizeObserver(() => {
      const nh = el.offsetHeight;
      if (nh > h + 4) {
        const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
        el.scrollIntoView({ block: 'nearest', behavior: still ? 'auto' : 'smooth' });
      }
      h = nh;
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [tab]);
  const activeMine = mine.find((m) => m.id === view.turn.active && m.alive) ?? null;
  const hero: MeView | null = activeMine ?? mine.find((m) => m.id === focusId) ?? mine[0] ?? null;
  const nameOf = useDefs(defIds(view, mine), view.names);
  const ts = turnState(view, activeMine?.id ?? (layout === 'phone' && hero?.alive ? hero.id : null), g.busy);
  const myTurn = !!ts.myTurn;
  const canAct = !!ts.canAct;
  // per controlled hero when the view carries it (legal_moves_by_hero), else the single viewer's list
  const reachable = useMemo<[number, number][]>(() => {
    if (!myTurn || !hero) return [];
    if (view.legal_moves_by_hero?.[hero.id]) return view.legal_moves_by_hero[hero.id];
    return view.legal_moves && (view.viewer === hero.id || layout === 'phone') ? view.legal_moves : [];
  }, [myTurn, hero, view, layout]);
  // D19: the setting hides only the highlight; a tap on a reachable cell still offers "move"
  const legal = view.display?.show_moves === false ? [] : reachable;
  const isLegal = canAct && !!sel && reachable.some(([x, y]) => x === sel.x && y === sel.y);
  const target = sel ? view.enemies.find((e) => e.pos.x === sel.x && e.pos.y === sel.y && e.alive)?.id ?? null : null;
  const focus = useMemo<[number, number][]>(() => {
    const cells: [number, number][] = [...reachable];
    if (hero && hero.pos.x != null && hero.pos.y != null && hero.pos.scene === view.scene?.id) cells.push([hero.pos.x, hero.pos.y]);
    if (sel) cells.push([sel.x, sel.y]);
    return cells;
    // sel is not part of the frame key on purpose when it is inside it already
  }, [reachable, hero, view.scene?.id, sel]);

  useEffect(() => {
    if (activeMine) setFocusId(activeMine.id);
  }, [activeMine]);
  useEffect(() => {
    if (layout === 'phone' && myTurn && 'vibrate' in navigator) navigator.vibrate?.(80);
  }, [myTurn, layout]);

  // P6: a committed map action closes the cell panel it came from — only THAT panel (a late answer must not wipe
  // the next cell the player picked meanwhile)
  const cmd = async (type: string, payload?: Record<string, unknown>) => {
    const from = sel;
    const r = await g.command(type, payload);
    if (r?.status === 'committed' && CLOSES_PANEL.has(type)) setSel((cur) => (cur === from ? null : cur));
    return r;
  };
  const heroIds = mine.map((m) => m.id);
  const cls = hero?.class_id ? nameOf(hero.class_id).name : null;
  const pct = hero && hero.max_hp > 0 ? Math.max(0, Math.min(100, (100 * hero.hp) / hero.max_hp)) : 0;
  const status = view.outcome ? t(`play.outcome.${view.outcome}`) : myTurn ? t('play.your_turn')
    : view.turn.active ? t('play.turn.of', { name: view.turn.active === 'hidden' ? t('play.turn.hidden') : charName(view, view.turn.active) }) : t('play.turn.none');
  const sceneText = view.world?.narrative?.text ?? null;
  // UX-01: the hero card opens the hero sheet and the bag next to it the inventory (V5) — the bottom bar no longer
  // repeats them; it holds only the sections without another entry
  const tabs: PanelTab[] = ['map', 'quests', 'journal', 'team'];
  // UX-02: checks, pauses, dialogues and challenges live UNDER the personal map (never pushing it down)
  const interactions = (
    <div className="pp-interact" data-testid="pp-interact" ref={interactRef}>
      <ErrorLine err={g.lastError} onClose={g.clearError} />
      <PendingCheck view={view} heroIds={heroIds} cmd={cmd} nameOf={nameOf} />
      <LastCheck view={view} logs={g.logs} />
      {view.pause && <PausePanel view={view} heroIds={heroIds} cmd={cmd} logs={g.logs} host={layout === 'side'} />}
      <DialoguePanel view={view} cmd={cmd} />
      <ChallengesPanel view={view} heroIds={heroIds} cmd={cmd} />
    </div>
  );

  return (
    <div className={`pp pp-${layout}`} data-testid={layout === 'phone' ? 'phone-hero' : 'player-panel'} data-hero={hero?.id}>
      <header className="pp-top">
        <div className="pp-top-text">
          <h1 className="pp-campaign">{title ?? view.scene?.name ?? ''}</h1>
          <span className={`pp-turn${myTurn ? ' mine' : ''}`} data-testid="phone-turn" role="status" aria-live="polite">
            {myTurn && <span className="pp-dot" aria-hidden="true" />}{status}
            {myTurn && view.turn.movement_left != null && <span className="pp-sub"> · {t('play.movement_left', { n: view.turn.movement_left })}</span>}
          </span>
        </div>
        <span className={`live live-${g.live}`} title={t(`play.live.${g.live}`)} data-testid="live-status">{t(`play.live.${g.live}`)}</span>
        {menu}
      </header>
      <TurnBanner view={view} />
      {g.live === 'offline' && <div className="notice err small" data-testid="phone-offline">{t('phone.offline')}</div>}

      <div className="pp-scroll">
        {extra}
        {mine.length > 1 && (
          <div className="pp-switch hero-switch" role="group" aria-label={t('play.my_heroes')}>
            <span className="pp-switch-label muted small">{t('play.my_heroes')}:</span>
            {mine.map((m) => (
              <button key={m.id} className={m.id === hero?.id ? 'active' : ''} aria-pressed={m.id === hero?.id} onClick={() => setFocusId(m.id)}>
                {m.name}{m.id === view.turn.active ? ' ●' : ''}
              </button>
            ))}
          </div>
        )}
        {hero && (
          <div className="pp-herorow">
            <button className="pp-hero" onClick={() => setTab('hero')} data-testid="pp-hero-card" aria-label={t('play.tab.hero')}>
              <HeroBadge seed={`${hero.name}${hero.class_id ?? ''}`} />
              <span className="pp-hero-text">
                <strong data-testid="phone-hero-name">{hero.name}</strong>
                {cls && <span className="pp-hero-class">{cls}</span>}
                <span className="pp-hp"><span className="pp-hp-bar"><span style={{ width: `${pct}%` }} /></span><span data-testid="hero-hp">{t('play.hp_value', { hp: hero.hp, max: hero.max_hp })}</span></span>
              </span>
            </button>
            <button className="pp-bag" onClick={() => setTab('items')} data-testid="pp-bag" aria-label={t('play.tab.inventory')}>
              <NavIcon k="items" /><span>{t('play.tab.inventory')}</span>
            </button>
          </div>
        )}
        {hero && hero.statuses.length > 0 && <div className="pp-states"><Statuses list={hero.statuses} nameOf={nameOf} /></div>}
        {hero && !hero.alive && <div className="notice err" data-testid="phone-dead">{view.death_mode === 'lenient' && (hero.revive_left ?? 0) > 0 ? t('phone.dead_revivable', { n: hero.revive_left ?? 0 }) : t('phone.dead')}</div>}
        {!hero && <div className="notice">{t('phone.no_hero')}</div>}

        <TurnBar view={view} />

        {tab === 'map' && (
          <section className="pp-scene" aria-label={t('phone.tab.map')}>
            <h2 className="pp-scene-title">{view.scene?.name}</h2>
            <Board view={view} legal={legal} selected={sel} activeId={view.turn.active} meId={hero?.id} focus={focus}
              onCell={(x, y) => setSel({ x, y })} className="pp-map" />
            <div className="pp-map-note muted">{t('play.personal_map')}</div>
            {interactions}
            {sceneText && <p className="pp-narr">{sceneText}</p>}
            <div ref={actionsRef} className="pp-cell-actions">
              <CellActions view={view} hero={activeMine} cell={sel} legal={isLegal} cmd={cmd} canAct={canAct} nameOf={nameOf} />
            </div>
            {hero && <Abilities me={hero} nameOf={nameOf} cmd={cmd} canAct={canAct && hero.id === activeMine?.id} target={target} />}
          </section>
        )}
        {tab !== 'map' && (
          <section className="pp-sub-screen" data-testid={`pp-screen-${tab}`}>
            <h2>{t(`pp.tab.${tab}`)}</h2>
            {interactions}
            {tab === 'hero' && hero && <HeroSheet me={hero} nameOf={nameOf} />}
            {tab === 'items' && hero && <Inventory me={hero} nameOf={nameOf} cmd={cmd} canAct={canAct && hero.id === activeMine?.id} big={layout === 'phone'} target={target} />}
            {tab === 'quests' && <QuestList view={view} me={hero?.id} />}
            {tab === 'journal' && <LogList view={view} logs={g.logs} nameOf={nameOf} />}
            {tab === 'team' && <TeamList view={view} nameOf={nameOf} />}
            <button className="pp-back" onClick={() => setTab('map')} data-testid="pp-back">{t('pp.back')}</button>
          </section>
        )}
      </div>

      <div className="pp-end">
        {ts.reason && ts.reason !== 'over' && <div className="muted small" data-testid="end-blocked">{t(`play.end_blocked.${ts.reason}`)}</div>}
        {hero && (
          <button className="pp-end-btn primary big" disabled={!ts.canEnd} onClick={() => void cmd('end_turn', { hero: (activeMine ?? hero).id })} data-testid="end-turn">
            {t('play.end_turn')}
            <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M5 12h13M13 6l6 6-6 6" stroke="currentColor" strokeWidth="2.2" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
          </button>
        )}
      </div>
      <nav className="pp-nav" role="tablist" aria-label={t('phone.sections')}>
        {tabs.map((k) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'active' : ''} onClick={() => setTab(k)} data-testid={`ptab-${k}`}>
            <NavIcon k={k} /><span>{t(`pp.tab.${k}`)}</span>
          </button>
        ))}
      </nav>
    </div>
  );
}
