/**
 * D3 — the GM workspace (approved reference TABLEBOUND_D3_master_workspace_v1): one composition with a top strip
 * (campaign/scene, the current context, public view, blackout), an information panel on the left (story, party,
 * the selected entity), the map in the middle and the allowed context actions on the right (actions, prepared
 * events, scene) — 25/50/25, each side folds to a rail. The bottom strip always shows the turn order, the pending
 * requests with their count and the GM journal; its tray takes its own row and never covers the map.
 *
 * The context (exploration, dialogue, combat, event) follows the real game state and only changes what the panels
 * show, never the rules: every button sends an ordinary engine command and the server decides. There is no live
 * campaign editing, no HP/roll editing and no extra turn here. When heroes were started on this computer (no
 * phones), the GM enters their actions for the players at the table.
 */
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { useBack } from '../app/router';
import { useT } from '../i18n';
import { Board, cellAt } from './Board';
import { heroUrl } from './heroLook';
import { HeroToken, IconSvg } from './Icon';
import { charGlyph, heroColor, objectIcon, type IconName } from './icons';
import { useDefs } from './names';
import { LostPhones } from './LostPhones';
import { RecapCard, useRecap } from './recap';
import { ResultQueue, useResultQueue } from './results';
import { LastCheck, PhysicalRoll } from './rolls';
import {
  CellActions, ChallengesPanel, charName, DialoguePanel, ErrorLine, HeroSheet, LogList, OutcomeCard, PausePanel, QuestList, Statuses, Tabs, tOr, turnState, TurnBanner,
} from './panels';
import { SessionMenu, useEscapeMenu } from './SessionMenu';
import { useScene } from './scene/useScene';
import { loadTableSettings, patchTableSettings } from './settings';
import { useCampaignName } from './SoloScreen';
import type { CharView, GameView, ObjView } from './types';
import { isLive, type GameHandle } from './useGame';

interface PoolState { order?: string[]; cursor?: number; used?: string[]; exhausted?: boolean }

export function upcomingEvents(view: GameView): { pool: string; id: string }[] {
  const pools: Record<string, PoolState> = view.world?.event_pools
    ?? ((view.state?.events as { pools?: Record<string, PoolState> } | undefined)?.pools) ?? {};
  const out: { pool: string; id: string }[] = [];
  for (const [key, p] of Object.entries(pools)) {
    if (p.exhausted || !p.order) continue;
    const used = new Set(p.used ?? []);
    p.order.slice(p.cursor ?? 0, (p.cursor ?? 0) + 5).forEach((id) => !used.has(id) && out.push({ pool: key, id }));
  }
  return out;
}

function heroController(view: GameView, id: string): string | null {
  const ch = (view.state?.characters as Record<string, { controller?: string | null }> | undefined)?.[id];
  return ch?.controller ?? null;
}

export type GmContext = 'explore' | 'dialogue' | 'combat' | 'event';

/** The D3 context from the real state: a conversation, a story pause/narrative point, a fight, else exploration. */
export function gmContext(view: GameView): GmContext {
  if (view.world?.dialogue) return 'dialogue';
  if ((view.pause && view.pause.kind !== 'transition') || view.world?.narrative) return 'event';
  if (view.combat) return 'combat';
  return 'explore';
}

/** Everything that waits for someone at the table: the GM's answer, a physical roll, a judged challenge, a
 * transition the party has not agreed on yet, a requested switch of the enemy side. It comes from the server state,
 * so it survives any change of context or tab. */
export function gmRequests(view: GameView): { key: string; kind: 'pause' | 'roll' | 'challenge' | 'enemy' }[] {
  const out: { key: string; kind: 'pause' | 'roll' | 'challenge' | 'enemy' }[] = [];
  if (view.pause) out.push({ key: `pause:${view.pause.id}`, kind: 'pause' });
  if (view.pending) out.push({ key: `roll:${view.pending.check}`, kind: 'roll' });
  for (const c of view.world?.challenges ?? []) if (c.status === 'open') out.push({ key: `challenge:${c.id}`, kind: 'challenge' });
  if (view.enemy_control_requested && view.enemy_control_requested !== view.enemy_control) out.push({ key: 'enemy', kind: 'enemy' });
  return out;
}

type LeftTab = 'story' | 'group' | 'entity';
type RightTab = 'action' | 'events' | 'scene';
type Tray = 'requests' | 'log' | null;
const FOLD_KEY = 'tb.gm.fold';

function loadFold(): { left: boolean; right: boolean } {
  try {
    const v = JSON.parse(localStorage.getItem(FOLD_KEY) ?? '{}') as { left?: boolean; right?: boolean };
    return { left: !!v.left, right: !!v.right };
  } catch {
    return { left: false, right: false };
  }
}

export function GmScreen({ pid, g }: { pid: string; g: GameHandle }) {
  const t = useT();
  const [menu, setMenu] = useEscapeMenu(isLive(g));
  const [sel, setSel] = useState<{ x: number; y: number } | null>(null);
  const [left, setLeft] = useState<LeftTab>('story');
  const [right, setRight] = useState<RightTab>('action');
  const [tray, setTray] = useState<Tray>(null);
  const [fold, setFold] = useState(loadFold);
  const [fog, setFog] = useState<'veil' | 'none'>('veil');
  const [names, setNames] = useState(true);
  const [blackout, setBlackout] = useState(() => loadTableSettings(pid).blackout ?? false);
  const [attackIdx, setAttackIdx] = useState(0);
  const view = g.data?.state ?? null;
  const campaign = useCampaignName(pid);
  const ctx = view ? gmContext(view) : 'explore';
  const events = useMemo(() => (view ? upcomingEvents(view) : []), [view]);
  const ids = useMemo(() => (view ? [...events.map((e) => e.id), ...view.heroes.flatMap((h) => [h.class_id ?? '', ...h.statuses.map((s) => s.effect)])] : []), [view, events]);
  const nameOf = useDefs(ids.filter(Boolean), view?.names);
  // a new context brings its own actions forward (the reference does the same); the GM may switch tabs freely after
  useBack(sel !== null, () => setSel(null));
  useBack(tray !== null, () => setTray(null));
  const [shownCtx, setShownCtx] = useState(ctx);
  if (shownCtx !== ctx) {
    setShownCtx(ctx);
    setRight('action');
  }
  useEffect(() => {
    localStorage.setItem(FOLD_KEY, JSON.stringify(fold));
  }, [fold]);
  // a request that was not there before opens the tray once (the count stays on the bottom strip either way)
  const reqKeys = view ? gmRequests(view).map((r) => r.key).join('|') : '';
  const [seen, setSeen] = useState('');
  if (reqKeys !== seen) {
    if (reqKeys.split('|').some((k) => k && !seen.split('|').includes(k))) setTray('requests');
    setSeen(reqKeys);
  }
  const allHeroIds = useMemo(() => (view?.heroes ?? []).map((h) => h.id), [view?.heroes]);
  // F04: the result queue state stays when the control column is folded or the tab changes (kept per playthrough)
  const scene = useScene(view, { audience: 'gm', epoch: g.logCursor.epoch, where: 'gm' });
  const queue = useResultQueue(pid, 'gm', view, g.logs, allHeroIds, nameOf, g.logCursor);
  const recap = useRecap(view, 'gm');
  if (!view) return <div className="g-loading" aria-busy="true">{t('common.loading')}</div>;
  const cmd = async (type: string, payload?: Record<string, unknown>) => {
    const r = await g.command(type, payload);
    if (r?.status === 'committed') recap.dismiss();
    return r;
  };

  const requests = gmRequests(view);
  const active = view.turn.active;
  const activeEnemy = view.turn.side === 'enemies' ? view.enemies.find((e) => e.id === active) ?? null : null;
  const activeHero = view.turn.side === 'heroes' ? view.heroes.find((h) => h.id === active) ?? null : null;
  const localHero = activeHero && heroController(view, activeHero.id) === 'pc' ? activeHero : null;
  const localIds = view.heroes.filter((h) => heroController(view, h.id) === 'pc').map((h) => h.id);      // … and they agree to a passage and talk here
  const blocked = !!view.pause || !!view.pending || !!view.outcome;
  const manual = view.enemy_control === 'manual';
  const selChars = sel ? cellAt(view, sel.x, sel.y).chars : [];
  const selHero = selChars.find((c) => c.side === 'hero' && c.alive);
  // C-FTS-16: «Идти» only to a cell the server lists as a legal move for the hero entered at this computer
  const legalCells: [number, number][] = localHero ? view.legal_moves_by_hero?.[localHero.id] ?? [] : [];
  const selLegal = !!sel && selChars.length === 0 && legalCells.some(([x, y]) => x === sel.x && y === sel.y);
  const failQuest = (id: string) => void cmd('gm_quest_fail', { quest: id });
  const atk = activeEnemy?.attacks?.some((x) => x.index === attackIdx) ? attackIdx : activeEnemy?.attacks?.[0]?.index ?? 0;

  const toggleBlackout = () => {
    const next = !blackout;
    setBlackout(next);
    patchTableSettings(pid, { blackout: next });
  };
  const pick = (x: number, y: number) => {
    setSel({ x, y });
    const here = cellAt(view, x, y);
    if (here.chars.length || here.objs.length) setLeft('entity');
  };
  const layout = `gm-layout${fold.left ? ' left-fold' : ''}${fold.right ? ' right-fold' : ''}${tray ? ' tray-open' : ''}`;

  return (
    <div className="g-gm d3" data-testid="gm-screen" data-context={ctx}>
      <header className="gm-top">
        <div className="gm-wordmark">TABLE BOUND</div>
        <div className="gm-scene-meta">
          <strong className="g-scene-name" data-testid="gm-scene">{view.scene?.name ?? '—'}</strong>
          <small className="muted">{campaign ? `${campaign} · ` : ''}{t('play.round', { n: view.round })} · {t(`play.dice.${view.dice_mode}`)}</small>
        </div>
        <span className="grow" />
        <span className={`pill gm-mode gm-mode-${ctx}`} data-testid="gm-context">{t(`gm.ctx.${ctx}`)}</span>
        {view.outcome && <strong className={`pill ${view.outcome === 'defeat' ? 'err' : 'ok'}`} data-testid="outcome">{t(`play.outcome.${view.outcome}`)}</strong>}
        <span className={`live live-${g.live}`} data-testid="live-status">{t(`play.live.${g.live}`)}</span>
        <a className="button" href={`/table/${encodeURIComponent(pid)}`} target="tb-table" rel="noopener" title={t('gm.public_hint')} data-testid="gm-open-table">▣ {t('gm.open_table')}</a>
        <button className={blackout ? 'danger' : ''} onClick={toggleBlackout} aria-pressed={blackout} data-testid="gm-blackout">{blackout ? t('gm.blackout_on') : t('gm.blackout_off')}</button>
        <button onClick={() => setMenu(true)} data-testid="open-menu">{t('session.menu')}</button>
      </header>

      <div className={layout}>
        <aside className="gm-side gm-left" aria-label={t('gm.info')} data-testid="gm-left">
          <div className="gm-side-head">
            <span className="title">{t('gm.panel.info')}</span>
            <button className="icon quiet" onClick={() => setFold((f) => ({ ...f, left: !f.left }))} aria-expanded={!fold.left}
              aria-label={fold.left ? t('gm.unfold_info') : t('gm.fold_info')} title={fold.left ? t('gm.unfold_info') : t('gm.fold_info')} data-testid="gm-fold-left">{fold.left ? '›' : '‹'}</button>
          </div>
          {fold.left ? <div className="gm-rail" aria-hidden="true">{t('gm.panel.info')}</div> : <>
            <Tabs label={t('gm.info')} value={left} onChange={setLeft} tabs={[
              { key: 'story', label: t('gm.tab.story') }, { key: 'group', label: t('gm.tab.group'), badge: view.enemies.filter((e) => e.alive && e.engaged).length || undefined },
              { key: 'entity', label: t('gm.tab.entity') },
            ]} />
            <div className="gm-side-body">
              {left === 'story' && <StoryInfo view={view} nameOf={nameOf} onPick={pick} onFail={failQuest} busy={g.busy} />}
              {left === 'group' && <>
                {view.heroes.map((h) => <HeroSheet key={h.id} me={h} nameOf={nameOf} compact />)}
                <h4>{t('gm.tab.enemies')}</h4>
                <EnemyList view={view} nameOf={nameOf} />
              </>}
              {left === 'entity' && (sel ? <SelectedInfo view={view} cell={sel} nameOf={nameOf} onClear={() => setSel(null)} /> : <p className="muted">{t('gm.pick_hint')}</p>)}
            </div>
          </>}
        </aside>

        <main className="g-map-area gm-center">
          <div className="gm-map-toolbar">
            <TurnBanner view={view} />
            <span className="grow" />
            <button aria-pressed={names} onClick={() => setNames((n) => !n)} title={t('gm.names_hint')} data-testid="gm-names">{t('gm.names')}</button>
            <div className="row" role="group" aria-label={t('gm.fog')}>
              <button aria-pressed={fog === 'veil'} onClick={() => setFog((f) => (f === 'veil' ? 'none' : 'veil'))} title={t('gm.fog_hint')} data-testid="gm-fog">
                {fog === 'veil' ? t('gm.fog_on') : t('gm.fog_off')}
              </button>
            </div>
          </div>
          <Board view={view} selected={sel} activeId={active} onCell={pick} gmFog={fog} names={names} legal={localHero ? legalCells : undefined} scene={scene} logs={g.logs} />
          <div className="gm-map-caption muted small">
            <span><i className="gm-dot" />{t('gm.legend.heroes')}</span>
            <span><i className="gm-dot is-npc" />{t('gm.legend.npcs')}</span>
            <span><i className="gm-dot is-enemy" />{t('gm.legend.enemies')}</span>
            <span><i className="gm-dot is-secret" />{t('gm.legend.hidden')}</span>
          </div>
        </main>

        <aside className="gm-side gm-right" aria-label={t('gm.actions')} data-testid="gm-right">
          <div className="gm-side-head">
            <span className="title">{t('gm.panel.control')}</span>
            <button className="icon quiet" onClick={() => setFold((f) => ({ ...f, right: !f.right }))} aria-expanded={!fold.right}
              aria-label={fold.right ? t('gm.unfold_actions') : t('gm.fold_actions')} title={fold.right ? t('gm.unfold_actions') : t('gm.fold_actions')} data-testid="gm-fold-right">{fold.right ? '‹' : '›'}</button>
          </div>
          {fold.right ? <div className="gm-rail" aria-hidden="true">{t('gm.panel.control')}</div> : <>
            <Tabs label={t('gm.actions')} value={right} onChange={setRight} tabs={[
              { key: 'action', label: t('gm.tab.action') }, { key: 'events', label: t('gm.tab.events'), badge: events.length || undefined },
              { key: 'scene', label: t('gm.tab.scene') },
            ]} />
            <div className="gm-side-body">
              <ErrorLine err={g.lastError} onClose={g.clearError} />
              <LostPhones pid={pid} g={g} view={view} />
              {recap.show && <RecapCard view={view} nameOf={nameOf} onClose={recap.dismiss} />}
              {/* §2, U2: the same card as the players see — what every hero and enemy did last */}
              <ResultQueue view={view} logs={g.logs} heroIds={allHeroIds} nameOf={nameOf} waiting={false} queue={queue} />
              {right === 'action' && <>
                <header className="gm-section-head">
                  <span className={`pill gm-mode gm-mode-${ctx}`}>{t(`gm.ctx.${ctx}`)}</span>
                  <h2 className="gm-h2">{ctx === 'explore' ? t('gm.lead_scene') : t(`gm.ctx.${ctx}`)}</h2>
                </header>
                {ctx === 'event' && view.pause && <PausePanel view={view} heroIds={localIds} gm cmd={cmd} logs={g.logs} host busy={g.busy} />}
                {ctx === 'event' && !view.pause && view.world?.narrative && <p className="narrative" data-testid="gm-narrative">{view.world.narrative.text}</p>}
                {ctx === 'dialogue' && <>
                  <p className="muted small" data-testid="gm-dialogue-hint">{t(view.world?.dialogue?.own ? 'gm.dialogue_own' : 'gm.dialogue_hint')}</p>
                  <DialoguePanel view={view} logs={g.logs} heroIds={localIds} gm cmd={cmd} busy={g.busy} />
                </>}
                {view.outcome && !view.pause && <OutcomeCard view={view} logs={g.logs} host saved={!isLive(g) && !g.data?.test} />}
                <section className="card-section" data-testid="gm-enemy-control">
                  <h4>{t('gm.enemy_side')}</h4>
                  <div className="row" role="group" aria-label={t('gm.enemy_side')}>
                    {(['auto', 'manual'] as const).map((m) => (
                      <button key={m} className={view.enemy_control === m ? 'primary' : ''} aria-pressed={view.enemy_control === m} disabled={g.busy}
                        onClick={() => void cmd('gm_set_enemy_control', { mode: m })} data-testid={`gm-enemy-${m}`}>{t(`play.enemy.${m}`)}</button>
                    ))}
                  </div>
                  {view.enemy_control_requested && view.enemy_control_requested !== view.enemy_control && (
                    <p className="muted small" data-testid="gm-enemy-requested">{t('gm.enemy_requested', { mode: t(`play.enemy.${view.enemy_control_requested}`) })}</p>
                  )}
                  {activeEnemy && manual && !blocked && (
                    <div className="enemy-turn" data-testid="gm-enemy-turn">
                      <strong>{t('gm.enemy_turn', { name: activeEnemy.name })}</strong>
                      <div className="act-buttons">
                        <button disabled={!sel || g.busy} onClick={() => sel && void cmd('enemy_act', { enemy: activeEnemy.id, action: 'move', x: sel.x, y: sel.y })} data-testid="gm-enemy-move">{t('gm.enemy_move')}</button>
                        {(activeEnemy.attacks?.length ?? 0) > 0 ? (
                          <label>{t('gm.attack_pick')} <select value={atk} onChange={(e) => setAttackIdx(Number(e.target.value))} data-testid="gm-enemy-attack-select">
                            {activeEnemy.attacks!.map((a) => <option key={a.index} value={a.index}>{t('gm.attack_option', { name: a.name, stat: t(`stat.${a.stat}`), range: a.range })}</option>)}
                          </select></label>
                        ) : <span className="muted small">{t('gm.no_attacks')}</span>}
                        <button disabled={!selHero || g.busy || !(activeEnemy.attacks?.length ?? 0)} onClick={() => selHero && void cmd('enemy_act', { enemy: activeEnemy.id, action: 'attack', target: selHero.id, attack: atk })} data-testid="gm-enemy-attack">
                          {selHero ? t('gm.enemy_attack', { name: selHero.name }) : t('gm.enemy_attack_pick')}
                        </button>
                        <button disabled={g.busy} onClick={() => void cmd('enemy_act', { enemy: activeEnemy.id, action: 'end' })} data-testid="gm-enemy-end">{t('play.end_turn')}</button>
                      </div>
                      <p className="muted small">{t('gm.server_rolls')}</p>
                    </div>
                  )}
                </section>
                {localHero && (
                  <section className="card-section" data-testid="gm-hero-turn">
                    <h4>{t('gm.hero_turn', { name: localHero.name })}</h4>
                    <p className="muted small">{t('gm.hero_turn_hint')}</p>
                    <CellActions view={view} hero={localHero} cell={sel} legal={selLegal} cmd={cmd} canAct={turnState(view, localHero.id, g.busy).canAct} nameOf={nameOf} />
                    {(() => { const r = turnState(view, localHero.id).reason; return r && r !== 'over' ? <p className="muted small" data-testid="end-blocked">{t(`play.end_blocked.${r}`)}</p> : null; })()}
                    <button className="primary" disabled={!turnState(view, localHero.id, g.busy).canEnd} onClick={() => void cmd('end_turn', { hero: localHero.id })} data-testid="end-turn">{t('play.end_turn')}</button>
                  </section>
                )}
                {ctx === 'explore' && !localHero && <p className="muted small">{t('gm.explore_hint')}</p>}
                {/* D3 «Ведение сцены»: the scene's prepared triggers right with the actions while exploring */}
                {ctx === 'explore' && !localHero && <div className="gm-kit gm-kit-inline"><TriggerList view={view} g={g} /></div>}
              </>}
              {right === 'events' && (
                <section className="card-section">
                  <h4>{t('gm.upcoming')}</h4>
                  <ul className="mini-list" data-testid="gm-events">
                    {events.length === 0 && <li className="muted">{t('gm.no_events')}</li>}
                    {events.map((e) => (
                      <li key={`${e.pool}:${e.id}`} className="row">
                        <span className="grow">{nameOf(e.id).name}</span>
                        <button disabled={g.busy || !!view.pause} onClick={() => void cmd('gm_trigger_event', { event: e.id })} data-testid={`gm-event-${e.id}`}>{t('gm.run_event')}</button>
                      </li>
                    ))}
                  </ul>
                  <p className="muted small">{t('gm.events_hint')}</p>
                </section>
              )}
              {right === 'scene' && (
                <section className="card-section" data-testid="gm-scene-panel">
                  <h4>{view.scene?.name ?? '—'}</h4>
                  <SceneKit view={view} g={g} nameOf={nameOf} onPick={pick} />
                  {view.scene?.atmosphere && <p className="muted">{t('gm.atmosphere')}</p>}
                  <p className="muted small">{t('gm.explored', { n: view.scene?.explored.length ?? 0 })}</p>
                  <p className="muted small">{t('gm.fog_hint')}</p>
                  <p className="muted small">{t('gm.public_hint')}</p>
                </section>
              )}
            </div>
          </>}
        </aside>
      </div>

      {tray && (
        <section className="gm-tray" aria-label={tray === 'requests' ? t('gm.requests') : t('gm.journal')} data-testid={`gm-tray-${tray}`}>
          <div className="row">
            <h4 className="grow">{tray === 'requests' ? t('gm.requests') : t('gm.journal')}</h4>
            <button className="icon quiet" onClick={() => setTray(null)} aria-label={t('common.close')} data-testid="gm-tray-close">×</button>
          </div>
          {tray === 'requests' && <RequestTray view={view} g={g} localHeroId={localHero?.id ?? null} localIds={localIds} nameOf={nameOf}
            showPause={!(view.pause && ctx === 'event' && right === 'action' && !fold.right)} />}
          {tray === 'log' && <LogList view={view} logs={g.logs} nameOf={nameOf} />}
        </section>
      )}
      <footer className="gm-bottom" data-testid="gm-bottom">
        <span className="turn-label">{t('gm.turn_order')}</span>
        <TurnOrder view={view} nameOf={nameOf} />
        <button className={`gm-requests${requests.length ? ' has' : ''}`} aria-pressed={tray === 'requests'} onClick={() => setTray((x) => (x === 'requests' ? null : 'requests'))} data-testid="gm-requests">
          {t('gm.requests')} <span className="count" data-testid="gm-request-count">{requests.length}</span>
        </button>
        <button aria-pressed={tray === 'log'} onClick={() => setTray((x) => (x === 'log' ? null : 'log'))} data-testid="gm-log">{t('gm.journal')}</button>
      </footer>
      {menu && <SessionMenu pid={pid} revision={g.data?.revision ?? 0} display={g.data?.state?.display} onClose={() => setMenu(false)} />}
    </div>
  );
}

/** The requests tray: the same server state the actions panel acts on, listed in one place — answering here and
 * there is one command, the server accepts it once. */
function RequestTray({ view, g, localHeroId, localIds, nameOf, showPause }: { view: GameView; g: GameHandle; localHeroId: string | null; localIds: string[]; nameOf: ReturnType<typeof useDefs>; showPause: boolean }) {
  const t = useT();
  const cmd = (type: string, payload?: Record<string, unknown>) => g.command(type, payload);
  const none = !view.pause && !view.pending && !(view.world?.challenges ?? []).some((c) => c.status === 'open')
    && !(view.enemy_control_requested && view.enemy_control_requested !== view.enemy_control);
  return (
    <div className="gm-tray-body" data-testid="gm-queue">
      {none && <p className="muted">{t('gm.queue_empty')}</p>}
      {view.pause && (showPause ? <PausePanel view={view} heroIds={localIds} gm cmd={cmd} logs={g.logs} host busy={g.busy} /> : <p className="muted">{t('gm.pause_in_actions')}</p>)}
      {view.pending && <PhysicalRoll view={view} heroIds={localHeroId ? [localHeroId] : []} cmd={cmd} />}
      <ChallengesPanel view={view} heroIds={[]} gm cmd={cmd} busy={g.busy} />
      {view.enemy_control_requested && view.enemy_control_requested !== view.enemy_control && (
        <p className="muted">{t('gm.enemy_requested', { mode: t(`play.enemy.${view.enemy_control_requested}`) })}</p>
      )}
      <LastCheck view={view} logs={g.logs} nameOf={nameOf} />
    </div>
  );
}

function TurnOrder({ view, nameOf }: { view: GameView; nameOf: ReturnType<typeof useDefs> }) {
  const t = useT();
  const fighters: CharView[] = [...view.heroes.filter((h) => h.alive), ...(view.combat ? view.enemies.filter((e) => e.alive && e.engaged) : [])];
  return (
    <ol className="gm-turns" data-testid="gm-turns">
      {fighters.map((c) => (
        <li key={c.id} className={`turn-chip turn-card ${c.side}${view.turn.active === c.id ? ' active' : ''}`} aria-current={view.turn.active === c.id ? 'true' : undefined}>
          <CharAvatar view={view} c={c} />
          <span className="turn-card-text">
            <strong>{c.name}</strong>
            <small>{view.turn.active === c.id ? t('gm.turn_now') : c.side === 'hero' && c.class_id ? nameOf(c.class_id).name : t(`gm.side.${c.side}`)}</small>
          </span>
        </li>
      ))}
      {view.turn.active === 'hidden' && <li className="turn-chip active">{t('play.turn.hidden')}</li>}
    </ol>
  );
}

function StoryInfo({ view, nameOf, onPick, onFail, busy }: { view: GameView; nameOf: ReturnType<typeof useDefs>; onPick: (x: number, y: number) => void; onFail: (id: string) => void; busy: boolean }) {
  const t = useT();
  const narrative = view.world?.narrative?.text ?? (view.pause?.text || null);
  // «Только мастер»: what stands on this scene hidden from the players (names only — the GM view already has them)
  const onScene = (c: CharView) => c.pos.scene === view.scene?.id && c.pos.x != null;
  const hidden = [...view.npcs.filter((c) => onScene(c) && c.hidden), ...view.enemies.filter((c) => onScene(c) && c.alive && c.hidden),
    ...view.objects.filter((o) => o.x != null && !o.removed && o.hidden)].map((x) => x.name);
  return (
    <>
      <header className="gm-story-head">
        <span className="gm-subtle">{t('gm.scene_current')}</span>
        <h2 className="gm-h2">{view.scene?.name ?? '—'}</h2>
      </header>
      {narrative && <blockquote className="gm-quote narrative" data-testid="gm-story-text">{narrative}</blockquote>}
      {hidden.length > 0 && (
        <div className="gm-private" data-testid="gm-private-note"><b>◈ {t('gm.gm_only')}</b>{t('gm.gm_only_hidden', { list: hidden.join(', ') })}</div>
      )}
      <section className="gm-block">
        <h4 className="gm-label">{t('play.tab.quests')}</h4>
        <QuestList view={view} onFail={onFail} busy={busy} />
      </section>
      <InScene view={view} onPick={onPick} />
      <section className="gm-block" data-testid="gm-party-summary">
        <h4 className="gm-label">{t('gm.tab.group')}</h4>
        <ul className="mini-list">
          {view.heroes.map((h) => (
            <li key={h.id} className="row">
              <span className="grow">{h.name}{h.class_id ? <span className="muted small"> · {nameOf(h.class_id).name}</span> : null}</span>
              <span className={h.alive ? '' : 'err'}>{h.alive ? t('play.hp_value', { hp: h.hp, max: h.max_hp }) : t('play.dead')}</span>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

/** «В этой сцене»: who and what stands on this scene — a click shows it on the map and opens its card. */
function InScene({ view, onPick }: { view: GameView; onPick: (x: number, y: number) => void }) {
  const t = useT();
  const here = (c: CharView) => c.pos.scene === view.scene?.id && c.pos.x != null && c.pos.y != null;
  const objLine = (o: ObjView) => [o.subtype ? tOr(t, `play.subtype.${o.subtype}`, t('gm.object')) : t('gm.object'), o.state !== 'default' ? tOr(t, `play.state.${o.state}`, o.state) : ''].filter(Boolean).join(' · ');
  const rows: { id: string; name: string; kind: 'npc' | 'enemy' | 'object'; x: number; y: number; hidden?: boolean; sub: string; avatar: ReactNode }[] = [
    ...view.npcs.filter(here).map((c) => ({ id: c.id, name: c.name, kind: 'npc' as const, x: c.pos.x!, y: c.pos.y!, hidden: c.hidden, sub: t('gm.side.npc'), avatar: <CharAvatar view={view} c={c} /> })),
    ...view.enemies.filter((c) => here(c) && c.alive).map((c) => ({ id: c.id, name: c.name, kind: 'enemy' as const, x: c.pos.x!, y: c.pos.y!, hidden: c.hidden,
      sub: `${t('gm.side.enemy')} · ${t('play.hp_value', { hp: c.hp, max: c.max_hp })}`, avatar: <CharAvatar view={view} c={c} /> })),
    ...view.objects.filter((o: ObjView) => o.x != null && o.y != null && !o.removed && o.kind === 'world_object')
      .map((o) => ({ id: o.id, name: o.name, kind: 'object' as const, x: o.x!, y: o.y!, hidden: o.hidden, sub: objLine(o), avatar: <ObjAvatar o={o} /> })),
  ];
  if (!rows.length) return null;
  return (
    <section className="gm-block" data-testid="gm-scene-list">
      <h4 className="gm-label">{t('gm.in_scene')}</h4>
      <ul className="mini-list gm-in-scene">
        {rows.map((r) => (
          <li key={r.id}>
            <button className={`gm-item gm-in-scene-row${r.hidden ? ' is-secret' : ''}`} onClick={() => onPick(r.x, r.y)} data-testid={`gm-in-scene-${r.id}`}>
              {r.avatar}
              <span className="grow gm-item-text">
                <strong>{r.name}</strong>
                <small>{r.sub}{r.hidden ? ` · ${t('gm.hidden')}` : ''}</small>
              </span>
              <span className="gm-arrow" aria-hidden="true">›</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

const AVATAR_BG: Record<string, string> = { hero: '#34596b', enemy: '#684447', npc: '#515e45', obj: '#514938' };

/** The D3 avatar square: the game's own pictogram of the character (the same glyph as its token on the map). */
function CharAvatar({ view, c }: { view: GameView; c: CharView }) {
  const kind = c.side === 'hero' ? 'hero' : c.side;
  const icon: IconName | null = charGlyph(c);
  const idx = view.heroes.findIndex((h) => h.id === c.id);
  if (kind === 'hero' && idx >= 0 && heroUrl(c.look, true)) return <span className="gm-avatar hero" aria-hidden="true"><HeroToken index={idx} classId={c.class_id} look={c.look} size={36} /></span>;
  const bg = kind === 'hero' && idx >= 0 ? heroColor(idx) : AVATAR_BG[kind];
  return (
    <span className={`gm-avatar ${kind}`} style={kind === 'hero' ? { background: bg } : undefined} aria-hidden="true">
      {icon ? <IconSvg name={icon} size={22} cc="#f3efe2" bg={bg} /> : (c.name[0] ?? '?').toUpperCase()}
    </span>
  );
}

function ObjAvatar({ o }: { o: ObjView }) {
  const { icon, tint } = objectIcon(o);
  return <span className="gm-avatar obj" aria-hidden="true"><IconSvg name={icon} size={24} cc="#f3efe2" bg={AVATAR_BG.obj} tint={tint} /></span>;
}

/** «Ведение сцены» (D3, C-FTS-03/04): the scene's prepared triggers in words — what each does, whether it already
 * fired — with the engine's own gm_fire_trigger; the NPCs to find on the map. Nothing here edits the campaign. */
/** C-FTS-03/04: the scene's prepared triggers in words — what each does, whether it already fired — with the
 * engine's own gm_fire_trigger; shared by the desktop workspace and the GM remote phone (`prefix` keeps test ids). */
export function TriggerList({ view, g, prefix = 'gm' }: { view: GameView; g: GameHandle; prefix?: string }) {
  const t = useT();
  const triggers = view.remote?.triggers ?? [];
  const opLine = (o: { op: string; name?: string | null; text?: string | null }) => {
    const label = o.name ?? (o.text ? `«${o.text.length > 90 ? `${o.text.slice(0, 89)}…` : o.text}»` : null);
    return label ? tOr(t, `gm.op.${o.op}`, t('gm.op.other')).replace('{name}', label) : tOr(t, `gm.op_bare.${o.op}`, t('gm.op_bare.other'));
  };
  return (
    <>
      {triggers.length === 0 && <p className="muted small">{t('gm.kit.no_triggers')}</p>}
      {triggers.map((tr) => {
        const spent = !!tr.used && tr.once !== false;
        return (
          <article key={tr.id} className={`gm-kit-card${spent ? ' spent' : ''}`} data-testid={`${prefix}-trigger-card-${tr.id}`}>
            <header className="row">
              <strong className="grow">{tr.object ? t('gm.kit.on_object', { name: tr.object }) : t(`gm.kit.source.${tr.source ?? 'other'}`)}</strong>
              {spent && <span className="pill">{t('gm.kit.used')}</span>}
            </header>
            <ul className="muted small">{(tr.ops ?? []).map((o, i) => <li key={i}>{opLine(o)}</li>)}</ul>
            <button disabled={g.busy || spent || !!view.pause || !!view.outcome} onClick={() => void g.command('gm_fire_trigger', { trigger: tr.id })}
              data-testid={`${prefix}-trigger-${tr.id}`}>{t('gm.kit.fire')}</button>
          </article>
        );
      })}
    </>
  );
}

/** «Ведение сцены» (D3): the prepared triggers and the NPCs to find on the map. Nothing here edits the campaign. */
function SceneKit({ view, g, nameOf, onPick }: { view: GameView; g: GameHandle; nameOf: ReturnType<typeof useDefs>; onPick: (x: number, y: number) => void }) {
  const t = useT();
  const npcs = view.npcs.filter((c) => c.pos.scene === view.scene?.id && c.pos.x != null && c.pos.y != null);
  return (
    <div className="gm-kit" data-testid="gm-scene-kit">
      <h5>{t('gm.kit.triggers')}</h5>
      <TriggerList view={view} g={g} />
      {npcs.length > 0 && <>
        <h5>{t('gm.kit.npcs')}</h5>
        {npcs.map((c) => (
          <article key={c.id} className="gm-kit-card" data-testid={`gm-npc-card-${c.id}`}>
            <header className="row"><strong className="grow">{c.name}</strong>{c.class_id ? <span className="muted small">{nameOf(c.class_id).name}</span> : null}</header>
            <button className="quiet" onClick={() => onPick(c.pos.x!, c.pos.y!)} data-testid={`gm-npc-show-${c.id}`}>{t('gm.kit.show')}</button>
          </article>
        ))}
      </>}
    </div>
  );
}

function EnemyList({ view, nameOf }: { view: GameView; nameOf: ReturnType<typeof useDefs> }) {
  const t = useT();
  if (!view.enemies.length) return <p className="muted">{t('gm.no_enemies')}</p>;
  return (
    <ul className="mini-list" data-testid="gm-enemies">
      {view.enemies.map((e: CharView) => (
        <li key={e.id} className={`enemy ${e.alive ? '' : 'dead'}`}>
          <div className="row">
            <strong className="grow">{e.name}</strong>
            {e.hidden && <span className="pill">{t('gm.hidden')}</span>}
            {e.engaged && <span className="pill err">{t('gm.engaged')}</span>}
            <span>{e.alive ? t('play.hp_value', { hp: e.hp, max: e.max_hp }) : t('play.dead')}</span>
          </div>
          {e.defense !== undefined && <div className="muted small">{t('play.defense', { n: e.defense })}</div>}
          <Statuses list={e.statuses} nameOf={nameOf} />
        </li>
      ))}
    </ul>
  );
}

function SelectedInfo({ view, cell, nameOf, onClear }: { view: GameView; cell: { x: number; y: number }; nameOf: ReturnType<typeof useDefs>; onClear: () => void }) {
  const t = useT();
  const { chars, objs } = cellAt(view, cell.x, cell.y);
  return (
    <section className="card-section" data-testid="gm-selected">
      <div className="row">
        <h4 className="grow">{t('play.cell', { x: cell.x + 1, y: cell.y + 1 })}</h4>
        <button className="quiet" onClick={onClear} data-testid="gm-clear-selection">{t('gm.clear_selection')}</button>
      </div>
      {chars.map((c) => (
        <div key={c.id} className="gm-selected-entry">
          <div className="gm-selected-head"><CharAvatar view={view} c={c} /><span className="grow"><strong className="gm-selected-name">{c.name}</strong>
            <span className="muted small">{t(`gm.side.${c.side}`)} · {t('play.hp_value', { hp: c.hp, max: c.max_hp })}{c.hidden ? ` · ${t('gm.hidden')}` : ''}</span></span></div>
          <Statuses list={c.statuses} nameOf={nameOf} />
        </div>
      ))}
      {objs.map((o) => (
        <div key={o.id} className="gm-selected-entry">
          <div className="gm-selected-head">{o.kind === 'world_object' && <ObjAvatar o={o} />}<span className="grow"><strong className="gm-selected-name">{o.name}</strong>
            <span className="muted small">{o.subtype ? t(`play.subtype.${o.subtype}`) : t('play.loose_item')} · {t(`play.state.${o.state}`)}{o.hidden ? ` · ${t('gm.hidden')}` : ''}</span></span></div>
          {o.contents && o.contents.length > 0 && <div className="muted small">{t('play.contents', { items: o.contents.map((c) => nameOf(c).name).join(', ') })}</div>}
        </div>
      ))}
      {!chars.length && !objs.length && <p className="muted">{t('play.nothing_here')}</p>}
      {view.turn.active && <p className="muted small">{t('play.turn.of', { name: charName(view, view.turn.active) })}</p>}
    </section>
  );
}
