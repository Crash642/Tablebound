/**
 * GM desktop (§6.2, U08): central map, an information panel (heroes/enemies/states, scene, quests,
 * upcoming prepared events) and an actions panel (acknowledgements, request queue, enemy side
 * auto/manual, manual enemy action — the server rolls —, prepared events, projector/blackout).
 * The GM narrates and runs what is prepared; there is no HP/rule/world editing here. When heroes were
 * started on this computer (no phones), the GM enters their actions for the players at the table.
 */
import { useMemo, useState } from 'react';
import { useT } from '../i18n';
import { Board, cellAt } from './Board';
import { useDefs } from './names';
import { LastCheck, PhysicalRoll } from './rolls';
import {
  CellActions, ChallengesPanel, charName, DialoguePanel, ErrorLine, HeroSheet, LogList, OutcomeCard, PausePanel, QuestList, Statuses, Tabs, TurnBar, turnState, TurnBanner,
} from './panels';
import { SessionMenu, useEscapeMenu } from './SessionMenu';
import { loadTableSettings, patchTableSettings } from './settings';
import type { CharView, GameView } from './types';
import type { GameHandle } from './useGame';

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

export function GmScreen({ pid, g }: { pid: string; g: GameHandle }) {
  const t = useT();
  const [menu, setMenu] = useEscapeMenu();
  const [sel, setSel] = useState<{ x: number; y: number } | null>(null);
  const [left, setLeft] = useState<'party' | 'enemies' | 'quests' | 'log'>('party');
  const [blackout, setBlackout] = useState(() => loadTableSettings(pid).blackout ?? false);
  const [attackIdx, setAttackIdx] = useState(0);
  const view = g.data?.state ?? null;
  const events = useMemo(() => (view ? upcomingEvents(view) : []), [view]);
  const ids = useMemo(() => (view ? [...events.map((e) => e.id), ...view.heroes.flatMap((h) => [h.class_id ?? '', ...h.statuses.map((s) => s.effect)])] : []), [view, events]);
  const nameOf = useDefs(ids.filter(Boolean), view?.names);
  if (!view) return <div className="g-loading" aria-busy="true">{t('common.loading')}</div>;
  const cmd = (type: string, payload?: Record<string, unknown>) => g.command(type, payload);

  const active = view.turn.active;
  const activeEnemy = view.turn.side === 'enemies' ? view.enemies.find((e) => e.id === active) ?? null : null;
  const activeHero = view.turn.side === 'heroes' ? view.heroes.find((h) => h.id === active) ?? null : null;
  const localHero = activeHero && heroController(view, activeHero.id) === 'pc' ? activeHero : null;
  const blocked = !!view.pause || !!view.pending || !!view.outcome;
  const manual = view.enemy_control === 'manual';
  const requested = view.enemy_control_requested;
  const selChars = sel ? cellAt(view, sel.x, sel.y).chars : [];
  const selHero = selChars.find((c) => c.side === 'hero' && c.alive);
  const atk = activeEnemy?.attacks?.some((x) => x.index === attackIdx) ? attackIdx : activeEnemy?.attacks?.[0]?.index ?? 0;

  const toggleBlackout = () => {
    const next = !blackout;
    setBlackout(next);
    patchTableSettings(pid, { blackout: next });
  };

  return (
    <div className="g-gm" data-testid="gm-screen">
      <aside className="g-gm-info" aria-label={t('gm.info')}>
        <h3 className="g-scene-name" data-testid="gm-scene">{view.scene?.name ?? '—'}</h3>
        <Tabs label={t('gm.info')} value={left} onChange={setLeft} tabs={[
          { key: 'party', label: t('gm.tab.party') }, { key: 'enemies', label: t('gm.tab.enemies'), badge: view.enemies.filter((e) => e.alive).length },
          { key: 'quests', label: t('play.tab.quests') }, { key: 'log', label: t('play.tab.log') },
        ]} />
        <div className="g-tab-body">
          {left === 'party' && view.heroes.map((h) => <HeroSheet key={h.id} me={h} nameOf={nameOf} compact />)}
          {left === 'enemies' && <EnemyList view={view} nameOf={nameOf} />}
          {left === 'quests' && <QuestList view={view} />}
          {left === 'log' && <LogList view={view} logs={g.logs} nameOf={nameOf} />}
        </div>
        <h4>{t('gm.upcoming')}</h4>
        <ul className="mini-list" data-testid="gm-events">
          {events.length === 0 && <li className="muted">{t('gm.no_events')}</li>}
          {events.map((e) => (
            <li key={`${e.pool}:${e.id}`} className="row">
              <span className="grow">{nameOf(e.id).name} <span className="muted small">{e.pool}</span></span>
              <button disabled={g.busy || !!view.pause} onClick={() => void cmd('gm_trigger_event', { event: e.id })} data-testid={`gm-event-${e.id}`}>{t('gm.run_event')}</button>
            </li>
          ))}
        </ul>
      </aside>
      <main className="g-map-area">
        <TurnBanner view={view} />
        <TurnBar view={view}>
          <span className="grow" />
          <span className={`live live-${g.live}`} data-testid="live-status">{t(`play.live.${g.live}`)}</span>
          <a className="button" href={`/table/${encodeURIComponent(pid)}`} target="tb-table" rel="noopener" data-testid="gm-open-table">{t('gm.open_table')}</a>
          <button className={blackout ? 'danger' : ''} onClick={toggleBlackout} aria-pressed={blackout} data-testid="gm-blackout">{blackout ? t('gm.blackout_on') : t('gm.blackout_off')}</button>
          <button onClick={() => setMenu(true)} data-testid="open-menu">{t('session.menu')}</button>
        </TurnBar>
        <Board view={view} selected={sel} activeId={active} onCell={(x, y) => setSel({ x, y })} />
      </main>
      <aside className="g-gm-actions" aria-label={t('gm.actions')}>
        <ErrorLine err={g.lastError} onClose={g.clearError} />
        <section className="card-section" data-testid="gm-queue">
          <h4>{t('gm.queue')}</h4>
          {!view.pause && !view.pending && <p className="muted">{t('gm.queue_empty')}</p>}
          {view.pause && <PausePanel view={view} heroIds={[]} gm cmd={cmd} logs={g.logs} host />}
          {view.outcome && !view.pause && <OutcomeCard view={view} logs={g.logs} host />}
          {view.pending && <PhysicalRoll view={view} heroIds={localHero ? [localHero.id] : []} cmd={cmd} />}
          <LastCheck view={view} logs={g.logs} nameOf={nameOf} />
        </section>
        <DialoguePanel view={view} cmd={cmd} />
        <ChallengesPanel view={view} heroIds={[]} gm cmd={cmd} />
        <section className="card-section" data-testid="gm-enemy-control">
          <h4>{t('gm.enemy_side')}</h4>
          <div className="row" role="group" aria-label={t('gm.enemy_side')}>
            {(['auto', 'manual'] as const).map((m) => (
              <button key={m} className={view.enemy_control === m ? 'primary' : ''} aria-pressed={view.enemy_control === m} disabled={g.busy}
                onClick={() => void cmd('gm_set_enemy_control', { mode: m })} data-testid={`gm-enemy-${m}`}>{t(`play.enemy.${m}`)}</button>
            ))}
          </div>
          {requested && requested !== view.enemy_control && <p className="muted small" data-testid="gm-enemy-requested">{t('gm.enemy_requested', { mode: t(`play.enemy.${requested}`) })}</p>}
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
            <CellActions view={view} hero={localHero} cell={sel} legal={!!sel && selChars.length === 0} cmd={cmd} canAct={turnState(view, localHero.id, g.busy).canAct} nameOf={nameOf} />
            {(() => { const r = turnState(view, localHero.id).reason; return r && r !== 'over' ? <p className="muted small" data-testid="end-blocked">{t(`play.end_blocked.${r}`)}</p> : null; })()}
            <button className="primary" disabled={!turnState(view, localHero.id, g.busy).canEnd} onClick={() => void cmd('end_turn', { hero: localHero.id })} data-testid="end-turn">{t('play.end_turn')}</button>
          </section>
        )}
        {sel && !localHero && <SelectedInfo view={view} cell={sel} nameOf={nameOf} />}
      </aside>
      {menu && <SessionMenu pid={pid} revision={g.data?.revision ?? 0} correction={g.data?.state?.display?.projector_correction ?? null} onClose={() => setMenu(false)} />}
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

function SelectedInfo({ view, cell, nameOf }: { view: GameView; cell: { x: number; y: number }; nameOf: ReturnType<typeof useDefs> }) {
  const t = useT();
  const { chars, objs } = cellAt(view, cell.x, cell.y);
  return (
    <section className="card-section" data-testid="gm-selected">
      <h4>{t('play.cell', { x: cell.x + 1, y: cell.y + 1 })}</h4>
      {chars.map((c) => <div key={c.id}><strong>{c.name}</strong> <span className="muted">{t(`gm.side.${c.side}`)} · {t('play.hp_value', { hp: c.hp, max: c.max_hp })}</span></div>)}
      {objs.map((o) => (
        <div key={o.id}>
          <strong>{o.name}</strong> <span className="muted">{o.subtype ? t(`play.subtype.${o.subtype}`) : t('play.loose_item')} · {t(`play.state.${o.state}`)}{o.hidden ? ` · ${t('gm.hidden')}` : ''}</span>
          {o.contents && o.contents.length > 0 && <div className="muted small">{t('play.contents', { items: o.contents.map((c) => nameOf(c).name).join(', ') })}</div>}
        </div>
      ))}
      {!chars.length && !objs.length && <p className="muted">{t('play.nothing_here')}</p>}
      <p className="muted small">{charName(view, view.turn.active)}</p>
    </section>
  );
}
