/**
 * Building blocks shared by the play screens (solo PC, GM desktop, phone). Each one renders a part of
 * a role view and offers only commands the engine has; the server decides legality and the answer
 * (accepted / refused with a reason) is shown as is. Nothing here computes game outcomes.
 */
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { errorText, useT } from '../i18n';
import { cellAt } from './Board';
import { DefIcon } from './Icon';
import type { DefInfo } from './names';
import type { CharView, ExitView, GameView, LogEntry, MeView, ObjView } from './types';
import { STAT_KEYS } from './types';

export type Cmd = (type: string, payload?: Record<string, unknown>) => Promise<unknown>;
export type NameOf = (id: string) => DefInfo;

export function charName(view: GameView, id: string | null | undefined): string {
  if (!id) return '';
  const c = [...view.heroes, ...view.enemies, ...view.npcs].find((x) => x.id === id);
  return c?.name ?? id;
}

// ------------------------------------------------------------------ turn bar

export function TurnBar({ view, children }: { view: GameView; children?: ReactNode }) {
  const t = useT();
  const active = view.turn.active;
  const who = active === 'hidden' ? t('play.turn.hidden') : charName(view, active);
  return (
    <div className="turn-bar" data-testid="turn-bar" role="status" aria-live="polite">
      <span className="pill">{t('play.round', { n: view.round })}</span>
      {view.combat && <span className="pill err">{t('play.combat')}</span>}
      <span data-testid="turn-active">{active ? t('play.turn.of', { name: who }) : t('play.turn.none')}</span>
      {view.turn.movement_left != null && active && active !== 'hidden' && view.turn.side === 'heroes' && (
        <span className="muted" data-testid="movement-left">{t('play.movement_left', { n: view.turn.movement_left })}</span>
      )}
      <span className="pill">{t(`play.dice.${view.dice_mode}`)}</span>
      {view.outcome && <strong className={`pill ${view.outcome === 'defeat' ? 'err' : 'ok'}`} data-testid="outcome">{t(`play.outcome.${view.outcome}`)}</strong>}
      {children}
    </div>
  );
}

// ------------------------------------------------------------------ hero sheet

export function HeroSheet({ me, nameOf, compact }: { me: MeView | CharView; nameOf: NameOf; compact?: boolean }) {
  const t = useT();
  const full = 'effective_stats' in me && me.effective_stats ? (me as MeView) : null;
  const pct = me.max_hp > 0 ? Math.max(0, Math.min(100, (100 * me.hp) / me.max_hp)) : 0;
  return (
    <section className={`hero-sheet ${me.alive ? '' : 'dead'}`} data-testid={`hero-sheet-${me.id}`} aria-label={me.name}>
      <header className="row">
        <strong className="grow">{me.name}</strong>
        {me.class_id && <span className="pill">{nameOf(me.class_id).name}</span>}
        {!me.alive && <span className="pill err" data-testid="hero-dead">{t('play.dead')}</span>}
      </header>
      <div className="g-hp" title={t('play.hp')}>
        <div className="hp-bar"><div style={{ width: `${pct}%` }} /></div>
        <span data-testid="hero-hp">{t('play.hp_value', { hp: me.hp, max: me.max_hp })}</span>
      </div>
      {full && !compact && (
        <>
          <dl className="g-stats" data-testid="hero-stats">
            {STAT_KEYS.map((k) => {
              // D18: the current value first; the difference from the base as a signed modifier, explained on hover
              const cur = full.effective_stats[k] ?? full.base_stats[k];
              const base = full.base_stats[k];
              const diff = cur != null && base != null ? cur - base : 0;
              return (
                <div key={k} className="g-stat" title={base != null ? t('play.stat_breakdown', { base, cur: cur ?? base }) : undefined} data-testid={`stat-${k}`}>
                  <dt>{t(`stat.${k}`)}</dt>
                  <dd><span className="stat-value">{cur ?? '—'}</span>{diff !== 0 && <span className={`stat-mod ${diff > 0 ? 'up' : 'down'}`}>{diff > 0 ? `+${diff}` : `−${-diff}`}</span>}</dd>
                </div>
              );
            })}
          </dl>
          <div className="muted g-derived">
            <span>{t('play.defense', { n: full.defense })}</span>
            <span>{t('play.movement_cells', { count: full.movement })}</span>
          </div>
        </>
      )}
      <Statuses list={me.statuses} nameOf={nameOf} />
      {me.revive_left !== undefined && me.revive_left > 0 && <div className="muted">{t('play.revive_left', { n: me.revive_left })}</div>}
    </section>
  );
}

export function Statuses({ list, nameOf }: { list: CharView['statuses']; nameOf: NameOf }) {
  const t = useT();
  if (!list?.length) return null;
  return (
    <ul className="statuses" data-testid="statuses">
      {list.map((s) => (
        <li key={s.canonical} className={`pill ${s.polarity === 'buff' ? 'ok' : s.polarity === 'debuff' ? 'err' : ''}`}>
          {nameOf(s.effect).name}{s.remaining > 0 && ` · ${t('play.turns_left', { n: s.remaining })}`}{s.control !== 'none' && ` · ${t(`play.control.${s.control}`)}`}
        </li>
      ))}
    </ul>
  );
}

// ------------------------------------------------------------------ inventory

/** Translation with a readable fallback for codes the catalog does not know (engine-supplied action names). */
function tOr(t: (k: string, p?: Record<string, string | number>) => string, key: string, fallback: string): string {
  const v = t(key);
  return v === key ? fallback.replace(/[_-]+/g, ' ') : v;
}

const SLOTS = ['weapon', 'armor', 'shield', 'accessory'] as const;

/** "Защита +1 · Урон −2": the concrete changes the server computed for equipping/removing (D27). */
function changesText(t: ReturnType<typeof useT>, ch: Record<string, number> | undefined): string {
  const parts = Object.entries(ch ?? {}).map(([k, v]) => `${tOr(t, `stat.${k}`, tOr(t, `play.change.${k}`, k))} ${v > 0 ? '+' : '−'}${Math.abs(v)}`);
  return parts.length ? parts.join(' · ') : t('play.change.none');
}

export function Inventory({ me, nameOf, cmd, canAct, big, target }: { me: MeView; nameOf: NameOf; cmd: Cmd; canAct: boolean; big?: boolean; target?: string | null }) {
  const t = useT();
  const opts = me.item_options;
  const counts = useMemo(() => {
    const m = new Map<string, number>();
    me.inventory.forEach((i) => m.set(i, (m.get(i) ?? 0) + 1));
    return [...m.entries()];
  }, [me.inventory]);
  const why = (a: { available: boolean; reason: string | null }) => (a.available ? undefined : errorText({ code: `play.${a.reason}`, message: a.reason ?? '' }));
  return (
    <section className={`inventory ${big ? 'big' : ''}`} data-testid="inventory" aria-label={t('play.inventory')}>
      <h4>{t('play.equipped')}</h4>
      <ul className="equip-list">
        {SLOTS.map((s) => {
          const it = me.equipped?.[s];
          const eo = opts?.equipped.find((e) => e.slot === s);
          return (
            <li key={s} className="row">
              <span className="muted slot">{t(`play.slot.${s}`)}</span>
              <span className="grow">{it ? nameOf(it).name : '—'}</span>
              {it && <button disabled={!canAct || (eo ? !eo.available : false)} title={eo ? (why(eo) ?? t('play.unequip_changes', { changes: changesText(t, eo.changes) })) : undefined}
                onClick={() => void cmd('unequip', { hero: me.id, slot: s })} data-testid={`unequip-${s}`}>{t('play.unequip')}</button>}
            </li>
          );
        })}
      </ul>
      <h4>{t('play.inventory')}</h4>
      {counts.length === 0 && <p className="muted">{t('play.inventory_empty')}</p>}
      <ul className="g-items">
        {counts.map(([id, n]) => {
          const d = nameOf(id);
          // UX audit: equipping a spare copy over the very same item changes nothing — say «the same is worn» instead
          const acts = (opts?.carried.find((c) => c.item === id)?.actions ?? []).filter((a) => !(a.type === 'equip' && a.replaces === id));
          const sameWorn = (opts?.carried.find((c) => c.item === id)?.actions ?? []).some((a) => a.type === 'equip' && a.replaces === id);
          return (
            <li key={id} className="g-item" data-testid={`item-${id}`}>
              <DefIcon name={d.name} icon={d.icon} />
              <div className="grow">
                <strong>{d.name}</strong>{n > 1 && <span className="muted"> ×{n}</span>}
                {d.flavor && <div className="muted small clamp g-flavor" data-testid="item-flavor">{d.flavor}</div>}
                {sameWorn && <div className="muted small" data-testid="item-same-worn">{t('play.same_worn')}</div>}
                {acts.some((a) => a.type === 'use' && a.heals) && me.hp >= me.max_hp && <div className="warn small" data-testid="item-hp-full">{t('play.hint.hp_full_use')}</div>}
                {acts.filter((a) => a.type === 'equip').map((a) => (
                  <div key="eq" className="muted small" data-testid="item-equip-info">
                    {t(`play.slot.${a.slot}`)}{a.replaces ? ` · ${t('play.replaces', { item: nameOf(a.replaces).name })}` : ''} · {changesText(t, a.changes)}
                  </div>
                ))}
                {!acts.length && (d.kind === 'tool' || d.kind === 'item') && <div className="muted small">{t(d.kind === 'tool' ? 'play.item_tool_hint' : 'play.item_plain_hint')}</div>}
              </div>
              {acts.map((a) => a.type === 'use'
                ? <button key="use" disabled={!canAct || !a.available || (a.target === 'enemy' && !target)} title={why(a) ?? (a.target === 'enemy' && !target ? t('play.ability_pick_target') : undefined)}
                    onClick={() => void cmd('use_item', { hero: me.id, item: id, ...(a.target !== 'self' && target ? { target } : a.target === 'ally' ? { target: me.id } : {}) })} data-testid="item-use">{t('play.use')}</button>
                : <button key="equip" disabled={!canAct || !a.available} title={why(a)} onClick={() => void cmd('equip', { hero: me.id, item: id })} data-testid="item-equip">{t('play.equip')}</button>)}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// ------------------------------------------------------------------ abilities

export function Abilities({ me, nameOf, cmd, canAct, target }: { me: MeView; nameOf: NameOf; cmd: Cmd; canAct: boolean; target?: string | null }) {
  const t = useT();
  if (!me.abilities.length) return null;
  // D15: the server says each ability's context and whether it can be used now; an ability of the other context
  // (combat buff while exploring, exploration skill in a fight) is not offered, passives have no use button
  const opts = me.ability_options ?? me.abilities.map((id) => ({ id, context: 'any' as const, target: 'self', range: 0,
    cooldown: me.cooldowns[id] ?? 0, cooldown_turns: 0, usable: (me.cooldowns[id] ?? 0) === 0, reason: null }));
  const active = opts.filter((o) => o.context !== 'passive' && o.reason !== 'wrong_context');
  const passive = opts.filter((o) => o.context === 'passive');
  const hidden = opts.length - active.length - passive.length;
  return (
    <section className="abilities" data-testid="abilities">
      <h4>{t('play.abilities')}</h4>
      <ul>
        {active.map((o) => {
          const a = o.id;
          const needsTarget = o.target === 'enemy' || o.target === 'ally';
          return (
            <li key={a} className="row" data-context={o.context}>
              <span className="grow">{nameOf(a).name}</span>
              {o.cooldown > 0 && <span className="pill">{t('play.cooldown', { n: o.cooldown })}</span>}
              {!o.usable && o.reason && o.reason !== 'cooldown' && <span className="muted small">{t(`play.ability_reason.${o.reason}`)}</span>}
              {o.usable && o.target === 'enemy' && !target && <span className="muted small" data-testid={`ability-reason-${a}`}>{t('play.ability_pick_target')}</span>}
              <button disabled={!canAct || !o.usable || (o.target === 'enemy' && !target)}
                title={o.target === 'enemy' && !target ? t('play.ability_pick_target') : undefined}
                onClick={() => void cmd('use_ability', { hero: me.id, ability: a, ...(needsTarget && target ? { target } : {}) })}
                data-testid={`ability-${a}`}>{needsTarget && target ? t('play.use_on_target') : t('play.use')}</button>
            </li>
          );
        })}
      </ul>
      {passive.length > 0 && (
        <ul className="passives" data-testid="abilities-passive">
          {passive.map((o) => <li key={o.id} className="row muted"><span className="grow">{nameOf(o.id).name}</span><span className="pill">{t('play.ability_passive')}</span></li>)}
        </ul>
      )}
      {hidden > 0 && <div className="muted small" data-testid="abilities-other-context">{t(me.ability_options?.some((o) => o.context === 'exploration' && o.reason === 'wrong_context') ? 'play.ability_hidden_exploration' : 'play.ability_hidden_combat', { n: hidden })}</div>}
    </section>
  );
}

// ------------------------------------------------------------------ actions for the selected cell

/**
 * What the acting hero can try on the selected cell: move (when the cell is a legal destination), and exactly the
 * actions the server lists for that hero (D17: view.actions_by_hero — interactions, one take per concrete item,
 * attack/unarmed, talk, revive), each with the reason when it is closed. Nothing is guessed from an object's kind.
 */
export function CellActions({ view, hero, cell, legal, cmd, canAct, nameOf }: {
  view: GameView; hero: MeView | CharView | null; cell: { x: number; y: number } | null; legal: boolean; cmd: Cmd; canAct: boolean; nameOf: NameOf;
}) {
  const t = useT();
  if (!cell || !hero) return <p className="muted" data-testid="cell-actions-empty">{t('play.select_cell')}</p>;
  const { chars, objs } = cellAt(view, cell.x, cell.y);
  const H = hero.id;
  const btn = (key: string, label: string, type: string, payload: Record<string, unknown>, primary = false) => (
    <button key={key} className={primary ? 'primary' : ''} disabled={!canAct} onClick={() => void cmd(type, payload)} data-testid={`act-${key}`}>{label}</button>
  );
  const items: ReactNode[] = [];
  if (legal) items.push(btn('move', t('play.act.move'), 'move', { hero: H, x: cell.x, y: cell.y }, true));
  const acts = view.actions_by_hero?.[H];
  const why = (a: { available: boolean; reason: string | null }) => (a.available ? '' : errorText({ code: `play.${a.reason}`, message: a.reason ?? '' }));
  // P8: a disabled button says why, visibly (a tooltip never shows on a phone); turn-wide reasons are shown once
  const TURN_WIDE = new Set(['busy', 'not_your_turn', 'dialogue_active', 'turn_ending', 'dead']);
  const sbtn = (key: string, label: ReactNode, a: { available: boolean; reason: string | null }, type: string, payload: Record<string, unknown>, primary = false) => (
    <span key={key} className="act-with-reason">
      <button className={primary ? 'primary' : ''} disabled={!canAct || !a.available} title={why(a) || undefined}
        onClick={() => void cmd(type, payload)} data-testid={`act-${key}`} data-reason={a.reason ?? ''}>{label}</button>
      {!a.available && a.reason && !TURN_WIDE.has(a.reason) && <span className="muted small act-reason" data-testid={`act-reason-${key}`}>{why(a)}</span>}
    </span>
  );
  const actButtons = (o: ObjView) => (acts?.objects[o.id]?.interactions ?? []).filter((a) => a.reason !== 'not_available').map((a) => {
    // the server's own list: actions that do not exist in this state are hidden, the rest show why they are closed
    // D24: what the action really does, from the server's op hints (nothing invented, nothing hidden revealed)
    const fx = (a.effects ?? []).map((h) => h.kind === 'heal' ? t(h.target === 'party' ? 'play.hint.heal_party' : 'play.hint.heal', { n: h.amount ?? 0 })
      : h.kind === 'effect' ? nameOf(String(h.effect)).name : t('play.hint.mechanism'));
    // the acting hero (or the whole party for a party heal) is already at full health: say so before it is spent
    const healFx = (a.effects ?? []).filter((h) => h.kind === 'heal');
    const party = view.heroes ?? [];
    const fullNow = healFx.length > 0 && !a.spent && healFx.every((h) => (h.target === 'party' ? party : [hero])
      .every((c) => c && c.hp >= c.max_hp));
    const hint = [a.kind === 'check' && a.stat ? `${t(`stat.${a.stat}`)}${a.difficulty != null ? `, ${tOr(t, `enum.difficulty.${a.difficulty}`, String(a.difficulty))}` : ''}` : '',
      a.needs_key ? t('play.act_needs_key') : '', ...(a.spent ? [t('play.hint.spent')] : fx),
      fullNow ? t('play.hint.hp_full') : '',
      // UX audit: a meaningful check ends the turn whatever the result — say so before the click
      a.kind === 'check' ? t('play.hint.ends_turn') : ''].filter(Boolean).join(' · ');
    const rest = a.action === 'use' && (a.effects ?? []).some((h) => h.kind === 'heal');
    return sbtn(`${a.action}-${o.id}`, <>{rest ? t('play.act.rest') : tOr(t, `play.act.${a.action}`, a.action)}{hint && <span className="muted small"> ({hint})</span>}</>, a,
      'interact', { hero: H, object: o.id, action: a.action });
  });
  // D16: one take per concrete item of this object, labelled with the item (and the object when several are here)
  const takeButtons = (o: ObjView) => (acts?.objects[o.id]?.take ?? []).map((x) =>
    sbtn(`take-${o.id}-${x.item}`, <>{t('play.act.take')} {nameOf(x.item).name}{x.count > 1 ? ` ×${x.count}` : ''}{objs.length > 1 ? <span className="muted small"> ({o.name})</span> : null}</>,
      x, 'take_item', { hero: H, object: o.id, item: x.item }));
  const exits = (view.exits ?? []).filter((e) => e.x === cell.x && e.y === cell.y);
  const exitAvail = (e: ExitView) => {
    const reason = !e.condition_met ? 'condition_unmet'
      : e.party_near && !e.party_near.includes(H) ? 'too_far'
        : (e.party_far ?? []).length > 0 ? 'party_not_gathered' : null;
    return { available: reason === null, reason };
  };
  for (const e of exits) {
    items.push(
      <div key={`exit-${e.transition}`} className="act-group" data-testid={`exit-${e.transition}`}>
        <div><strong>{t('play.exit')}</strong> <span className="muted">{e.to_scene_name ?? t('play.exit_unknown')}{e.condition_met ? '' : ` · ${t('play.exit_closed')}`}</span></div>
        {(e.party_near || e.party_far) && (
          // D37: everyone must gather here and agree — show who is here and who is still away
          <div className="muted small" data-testid={`exit-party-${e.transition}`}>
            {t('play.exit_near', { who: (e.party_near ?? []).map((h) => charName(view, h)).join(', ') || '—' })}
            {(e.party_far ?? []).length > 0 && <> · <span className="warn">{t('play.exit_far', { who: (e.party_far ?? []).map((h) => charName(view, h)).join(', ') })}</span></>}
          </div>
        )}
        <div className="act-buttons">{sbtn(`travel-${e.transition}`, t('play.act.travel'), exitAvail(e), 'travel', { hero: H, transition: e.transition }, true)}</div>
      </div>,
    );
  }
  for (const o of objs) {
    const buttons = [...actButtons(o), ...takeButtons(o)];
    items.push(
      <div key={o.id} className="act-group" data-testid={`obj-${o.id}`}>
        <div><strong>{o.name}</strong> <span className="muted">{o.subtype ? t(`play.subtype.${o.subtype}`) : t('play.loose_item')}{o.state !== 'default' ? ` · ${t(`play.state.${o.state}`)}` : ''}</span></div>
        {nameOf(o.ref).flavor && <div className="muted small g-flavor" data-testid={`obj-flavor-${o.id}`}>{nameOf(o.ref).flavor}</div>}
        {o.contents && o.contents.length > 0 && <div className="muted small">{t('play.contents', { items: o.contents.map((c) => nameOf(c).name).join(', ') })}</div>}
        {buttons.length > 0 && <div className="act-buttons">{buttons}</div>}
      </div>,
    );
  }
  const LABEL: Record<string, string> = { attack: 'play.act.attack', unarmed: 'play.act.unarmed', talk: 'play.act.talk', revive: 'play.act.revive' };
  for (const c of chars) {
    if (c.id === H) continue;
    const list = acts?.characters[c.id] ?? [];
    const buttons = list.map((a) => {
      const payload: Record<string, unknown> = a.type === 'talk' ? { hero: H, npc: c.id } : a.type === 'unarmed' ? { hero: H, target: c.id, unarmed: true } : { hero: H, target: c.id };
      const type = a.type === 'talk' ? 'dialogue_start' : a.type === 'revive' ? 'revive' : 'attack';
      const ends = a.type === 'attack' || a.type === 'unarmed';
      return sbtn(`${a.type}-${c.id}`, <>{t(LABEL[a.type])}{ends && <span className="muted small"> ({t('play.hint.ends_turn')})</span>}</>, a, type, payload, a.type === 'attack' || a.type === 'talk');
    });
    items.push(
      <div key={c.id} className="act-group" data-testid={`${c.side === 'enemy' ? 'enemy' : c.side === 'npc' ? 'npc' : 'char'}-${c.id}`}>
        <div><strong>{c.name}</strong>{c.side !== 'npc' && <span className="muted"> {t('play.hp_value', { hp: c.hp, max: c.max_hp })}</span>}</div>
        {buttons.length > 0 && <div className="act-buttons">{buttons}</div>}
      </div>,
    );
  }
  if (acts?.blocked && items.length) items.unshift(<div key="blocked" className="muted small" data-testid="cell-actions-blocked">{errorText({ code: `play.${acts.blocked}`, message: acts.blocked })}</div>);
  return (
    <section className="cell-actions" data-testid="cell-actions">
      <h4>{t('play.cell', { x: cell.x + 1, y: cell.y + 1 })}</h4>
      {items.length ? items : <p className="muted">{t('play.nothing_here')}</p>}
    </section>
  );
}

// ------------------------------------------------------------------ last check (D33)

/**
 * D33: the result of the latest resolved check stays readable after the turn moves on — who rolled, for what,
 * the real faces, modifier, total against the target and success/failure (the server's own numbers, no animation
 * standing in for them). Dismissing hides it on this screen only; the journal keeps the line.
 */
/** P5/P6: one place deciding what the controls of `heroId` may do now, from the server's turn state. */
// P6: actions that move the hero, start a fight/conversation or change scene close the cell panel; interact and
// take keep it open: it re-renders from the new view (an opened chest shows its contents to take, a used object says
// 'already done', a taken item is gone, everything is disabled with the reason once the turn is spent)
export const CLOSES_PANEL = new Set(['move', 'attack', 'dialogue_start', 'travel', 'revive']);

export function turnState(view: GameView, heroId: string | null | undefined, busy = false) {
  const myTurn = !!heroId && view.turn.side === 'heroes' && view.turn.active === heroId;
  const dialogue = !!(view.world as { dialogue?: unknown } | null | undefined)?.dialogue;
  const blocked = !!view.pause || !!view.pending || !!view.outcome;
  // after a meaningful check the turn is ending: no further game action (the engine refuses them: turn_over)
  const canAct = myTurn && !blocked && !busy && !view.turn.acted && !dialogue;
  const reason = myTurn ? (view.turn.end_blocked ?? null) : null;
  const canEnd = myTurn && !busy && (view.turn.end_blocked === undefined ? !blocked && !dialogue : reason === null);
  return { myTurn, canAct, canEnd, reason };
}

/** The line next to "end turn": your turn / why it cannot be ended now / waiting. */
export function TurnHint({ view, heroId }: { view: GameView; heroId: string | null | undefined }) {
  const t = useT();
  const { myTurn, reason } = turnState(view, heroId);
  return (
    <span className="grow" data-testid="turn-hint">
      <strong>{myTurn ? t('play.your_turn') : t('play.wait_turn')}</strong>
      {reason && reason !== 'over' && <span className="muted small block" data-testid="end-blocked">{t(`play.end_blocked.${reason}`)}</span>}
    </span>
  );
}

/** P5: a turn change is announced (in a solo game the same hero acts again in the next round — visibly). */
export function TurnBanner({ view }: { view: GameView }) {
  const t = useT();
  const key = `${view.round}|${view.turn.active ?? ''}|${view.turn.side}`;
  const first = useRef(true);
  const [shown, setShown] = useState<string | null>(null);
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    if (!view.turn.active || view.outcome) return;
    setShown(key);
    const id = window.setTimeout(() => setShown((k) => (k === key ? null : k)), 3500);
    return () => window.clearTimeout(id);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  if (shown !== key) return null;
  return (
    <div className="g-turn-banner" role="status" data-testid="turn-banner">
      {t('play.turn_banner', { n: view.round, who: charName(view, view.turn.active) })}
    </div>
  );
}

export function LastCheck({ view, logs }: { view: GameView; logs: LogEntry[] }) {
  const t = useT();
  const [hidden, setHidden] = useState<number | null>(null);
  const last = [...logs].reverse().find((e) => e.kind === 'check');
  // P6: readable for a while, then out of the way (the journal keeps it)
  useEffect(() => {
    if (!last) return;
    const seq = last.seq;
    const id = window.setTimeout(() => setHidden(seq), 10000);
    return () => window.clearTimeout(id);
  }, [last?.seq]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!last || last.seq === hidden) return null;
  const d = last.data;
  const faces = (d.faces as number[] | undefined) ?? [];
  const mod = Number(d.modifier ?? 0);
  return (
    <div className={`last-check ${d.success ? 'ok' : 'err'}`} role="status" data-testid="last-check" data-seq={last.seq}>
      <strong>{charName(view, String(d.actor ?? ''))}</strong>{' '}
      <span className="muted">{tOr(t, `play.check_kind.${String(d.kind)}`, String(d.kind))}{d.stat ? ` · ${t(`stat.${String(d.stat)}`)}` : ''}</span>
      <div className="mono" data-testid="last-check-math">
        {faces.length > 0 ? faces.join(' + ') : '—'}{mod ? ` ${mod > 0 ? '+' : '−'} ${Math.abs(mod)}` : ''} = {String(d.total ?? '?')} {t('play.check_vs')} {String(d.target ?? '?')}
      </div>
      <strong data-testid="last-check-result">{t(d.success ? 'log.success' : 'log.fail')}</strong>
      <button className="ghost small" onClick={() => setHidden(last.seq)} aria-label={t('play.dismiss')} data-testid="last-check-close">×</button>
    </div>
  );
}

// ------------------------------------------------------------------ pending check (physical dice)

export function PendingCheck({ view, heroIds, cmd }: { view: GameView; heroIds: string[]; cmd: Cmd; nameOf?: NameOf }) {
  const t = useT();
  const p = view.pending;
  const mine = p && heroIds.includes(p.hero);
  const [count, sides] = (p?.dice ?? '1d20').split('d').map(Number);
  const mp = view.my_pending;
  const n = mp?.dice_count ?? count ?? 1, s = mp?.dice_sides ?? sides ?? 20;
  const [faces, setFaces] = useState<string[]>([]);
  useEffect(() => setFaces(Array.from({ length: n }, () => '')), [p?.check, n]);
  if (!p) return null;
  const valid = faces.length === n && faces.every((f) => /^\d+$/.test(f) && Number(f) >= 1 && Number(f) <= s);
  return (
    <section className="pending-check" data-testid="pending-check" role="alert">
      <strong>{t('play.check_pending', { name: charName(view, p.hero) })}</strong>
      <div className="muted">{t(`play.check_kind.${p.kind}`)} · {t(`stat.${p.stat}`)} · {t('play.check_need', { target: p.target, mod: p.modifier, dice: p.dice })}</div>
      {mine ? (
        <form className="row" onSubmit={(e) => {
          e.preventDefault();
          if (valid) void cmd('roll', { hero: p.hero, check_id: p.check, faces: faces.map(Number) });
        }}>
          {faces.map((f, i) => (
            <input key={i} className="num face" inputMode="numeric" type="number" min={1} max={s} value={f} aria-label={t('play.face_n', { n: i + 1, sides: s })}
              onChange={(e) => setFaces((old) => old.map((x, j) => (j === i ? e.target.value : x)))} data-testid={`face-${i}`} autoFocus={i === 0} />
          ))}
          <button className="primary" type="submit" disabled={!valid} data-testid="roll-submit">{t('play.roll_submit')}</button>
          {!valid && faces.some((f) => f !== '') && <span className="field-error">{t('play.face_range', { sides: s })}</span>}
        </form>
      ) : (
        <p className="muted">{t('play.check_wait')}</p>
      )}
    </section>
  );
}

// ------------------------------------------------------------------ pause (narrative / transition)

/** Audit-2 P2: an answer names the pause it was given to and, for a transition, the exact proposal (tr-N), so a
 * late or retried answer can never be applied to a newer proposal (the server refuses it). */
export function ackBinding(p: { id: string; kind: string; proposal?: string | null; data?: Record<string, unknown> }): Record<string, unknown> {
  const proposal = p.proposal ?? (p.data?.proposal as string | undefined) ?? null;
  return { pause: p.id, ...(p.kind === 'transition' && proposal ? { proposal } : {}) };
}

export function PausePanel({ view, heroIds, gm, cmd, logs, host }: { view: GameView; heroIds: string[]; gm?: boolean; cmd: Cmd; logs: LogEntry[]; host?: boolean }) {
  const t = useT();
  const p = view.pause;
  if (!p) return null;
  const text = p.text || view.world?.narrative?.text || (p.data?.text as string | undefined) || lastNarration(logs);
  const mine = gm ? p.awaiting.includes('gm') : heroIds.filter((h) => p.awaiting.includes(h));
  const canAck = gm ? p.awaiting.includes('gm') : (mine as string[]).length > 0;
  const ack = (accept: boolean) => {
    const bind = ackBinding(p);
    if (gm) void cmd('ack', { accept, ...bind });
    else for (const h of mine as string[]) void cmd('ack', { hero: h, accept, ...bind });
  };
  return (
    <section className={`pause-panel pause-${p.kind}`} data-testid="pause-panel" role="dialog" aria-label={t(`play.pause.${p.kind}`)}>
      <h3>{t(`play.pause.${p.kind}`)}</h3>
      {p.kind === 'transition' && p.to_scene_name && <p data-testid="pause-to-scene">{t('play.pause.to_scene', { name: p.to_scene_name })}</p>}
      {text ? <p className="narrative" data-testid="narrative-text">{text}</p> : p.kind !== 'transition' && <p className="muted">{t('play.pause.no_text')}</p>}
      <div className="muted">{t('play.pause.awaiting', { who: p.awaiting.map((a) => (a === 'gm' ? t('play.gm') : charName(view, a))).join(', ') || '—' })}</div>
      <div className="row">
        {canAck && <button className="primary" onClick={() => ack(true)} data-testid="pause-ack" autoFocus>{p.kind === 'transition' ? t('play.pause.accept') : t('play.pause.continue')}</button>}
        {canAck && p.kind === 'transition' && <button onClick={() => ack(false)} data-testid="pause-decline">{t('play.pause.decline')}</button>}
        {host && p.kind === 'narrative' && p.awaiting.length > 0 && <button onClick={() => void cmd('narrative_skip_wait', {})} data-testid="pause-skip">{t('play.pause.skip_wait')}</button>}
      </div>
    </section>
  );
}

function lastNarration(logs: LogEntry[]): string | null {
  for (let i = logs.length - 1; i >= 0; i--) {
    const d = logs[i].data;
    if ((logs[i].kind === 'narrate' || logs[i].kind === 'narrative') && typeof d.text === 'string') return d.text;
  }
  return null;
}

// ------------------------------------------------------------------ dialogue

export function DialoguePanel({ view, cmd }: { view: GameView; cmd: Cmd }) {
  const t = useT();
  const d = view.world?.dialogue;
  if (!d) return null;
  const step = Number(d.step);
  return (
    <section className="dialogue" data-testid="dialogue">
      <div className="muted small">{t('play.dialogue.with', { npc: charName(view, d.npc), hero: charName(view, d.hero) })}{d.private ? ` · ${t('play.dialogue.private')}` : ''}</div>
      {d.speaker && <strong>{d.speaker}</strong>}
      {d.text && <p className="narrative" data-testid="dialogue-text">{d.text}</p>}
      {d.awaiting_check && <p className="muted">{t('play.dialogue.awaiting_check')}</p>}
      <ol className="dialogue-options">
        {d.options.map((o) => (
          <li key={o.id}>
            <button disabled={o.available === false || d.awaiting_check} onClick={() => void cmd('dialogue_choose', { session: d.session, step, option: o.id })} data-testid={`dlg-${o.id}`}>
              {o.text}{o.risky && <span className="pill">{t('play.dialogue.risky')}</span>}{o.secret && <span className="pill">{t('play.dialogue.secret')}</span>}
            </button>
          </li>
        ))}
      </ol>
      <button disabled={d.awaiting_check} onClick={() => void cmd('dialogue_leave', { session: d.session })} data-testid="dlg-leave">{t('play.dialogue.leave')}</button>
    </section>
  );
}

// ------------------------------------------------------------------ physical challenges (world.challenges)

/** Hero devices: vote as a judge (or self-confirm), or decline as the performer. GM: vote/close. */
export function ChallengesPanel({ view, heroIds, gm, cmd }: { view: GameView; heroIds: string[]; gm?: boolean; cmd: Cmd }) {
  const t = useT();
  const list = (view.world?.challenges ?? []).filter((c) => c.status === 'open');
  if (!list.length) return null;
  return (
    <section className="challenges" data-testid="challenges">
      <h4>{t('play.challenge.title')}</h4>
      {list.map((c) => {
        const judges = heroIds.filter((h) => c.can_vote && (c.judges ? c.judges.includes(h) || (c.self_confirm && c.performer === h) : true));
        const voter = judges[0] ?? (c.can_vote ? heroIds[0] : undefined);
        const gmJudge = gm && (c.judges ?? []).includes('gm') && !(c.votes && 'gm' in c.votes);
        return (
          <div key={c.id} className="act-group" data-testid={`challenge-${c.id}`}>
            <p>{c.instruction}</p>
            <div className="muted small">{t('play.challenge.performer', { name: charName(view, c.performer) })}</div>
            <div className="act-buttons">
              {(voter || gmJudge) && <>
                <button className="primary" onClick={() => void cmd('challenge_vote', { challenge: c.id, verdict: true, ...(gmJudge ? {} : { judge: voter }) })} data-testid={`challenge-yes-${c.id}`}>{t('play.challenge.yes')}</button>
                <button onClick={() => void cmd('challenge_vote', { challenge: c.id, verdict: false, ...(gmJudge ? {} : { judge: voter }) })} data-testid={`challenge-no-${c.id}`}>{t('play.challenge.no')}</button>
              </>}
              {!gm && heroIds.includes(c.performer) && <button onClick={() => void cmd('challenge_refuse', { challenge: c.id })} data-testid={`challenge-refuse-${c.id}`}>{t('play.challenge.refuse')}</button>}
              {gm && <button onClick={() => void cmd('challenge_close', { challenge: c.id })} data-testid={`challenge-close-${c.id}`}>{t('play.challenge.close')}</button>}
            </div>
          </div>
        );
      })}
    </section>
  );
}

// ------------------------------------------------------------------ quests / team / log

export function QuestList({ view, me }: { view: GameView; me?: string | null }) {
  const t = useT();
  if (!view.quests.length) return <p className="muted" data-testid="quests-empty">{t('play.quests_empty')}</p>;
  return (
    <ul className="quests" data-testid="quests">
      {view.quests.map((q) => (
        <li key={q.id} className={q.secret ? 'secret' : ''} data-testid={`quest-${q.id}`}>
          <strong>{q.name ?? q.title ?? t('play.quest.unnamed')}</strong>
          {q.secret && <span className="pill">{me ? t('play.quest.my_motive') : t('play.quest.secret')}</span>}
          {q.status && <span className={`pill ${q.status === 'done' ? 'ok' : q.status === 'failed' ? 'err' : ''}`}>{t(`play.quest.${q.status}`)}</span>}
          {q.goal ? (
            <div className="muted small" data-testid={`quest-goal-${q.id}`}>
              {q.goal.instruction ?? tOr(t, `play.goal.${q.goal.type}`, '', ).replace('{target}', q.goal.target ?? '').replace(q.goal.count === 1 ? ' ×{count}' : '{count}', q.goal.count === 1 ? '' : String(q.goal.count))}
              {q.goal.done != null && q.goal.count > 1 && <span> · {q.goal.done}/{q.goal.count}</span>}
            </div>
          ) : typeof q.count === 'number' && Array.isArray(q.progress) && <span className="muted"> {q.progress.length}/{q.count}</span>}
          {q.description && <p className="muted small">{q.description}</p>}
        </li>
      ))}
    </ul>
  );
}

export function TeamList({ view, nameOf }: { view: GameView; nameOf: NameOf }) {
  const t = useT();
  return (
    <ul className="team" data-testid="team">
      {view.heroes.map((h) => (
        <li key={h.id} className={`row ${h.id === view.turn.active ? 'active' : ''}`}>
          <span className="grow"><strong>{h.name}</strong> {h.class_id && <span className="muted">{nameOf(h.class_id).name}</span>}</span>
          <span className={h.alive ? '' : 'err'}>{h.alive ? t('play.hp_value', { hp: h.hp, max: h.max_hp }) : t('play.dead')}</span>
        </li>
      ))}
    </ul>
  );
}

export function logLine(view: GameView, e: LogEntry, nameOf: NameOf, t: (k: string, p?: Record<string, string | number>) => string): string {
  const d = e.data;
  const who = (d.who_names as Record<string, string> | undefined) ?? {};
  const n = (id: unknown) => { const s = String(id ?? ''); const c = [...view.heroes, ...view.enemies, ...view.npcs].find((x) => x.id === s); return c?.name ?? who[s] ?? (s ? t('log.someone') : ''); };
  // P8: the name recorded when the entry happened (a taken key or an earlier scene's object is no longer in the view);
  // never a raw technical id — an unknown object is just "something"
  const obj = (id: unknown, named?: unknown) => (typeof named === 'string' && named) || view.objects.find((o) => o.id === id)?.name || t('log.something');
  const item = (id: unknown, named?: unknown) => (typeof named === 'string' && named) || nameOf(String(id ?? '')).name;
  const checkKind = (k: unknown) => { const key = `play.check_kind.${String(k)}`; const s = t(key); return s === key ? t('log.check_kind.other') : s; };
  const quest = (id: unknown) => { const q = view.quests.find((x) => x.id === id); return String(q?.title ?? q?.name ?? id ?? ''); };
  switch (e.kind) {
    case 'moved': return t('log.moved', { hero: n(d.hero) });
    case 'check': {
      // UX audit: the same breakdown as the roll card — dice, then the hero's modifier — so the sum adds up
      const mod = Number(d.modifier ?? 0);
      const faces = (d.faces as number[] ?? []).join('+') + (mod > 0 ? ` + ${mod}` : mod < 0 ? ` − ${-mod}` : '');
      return t('log.check', { actor: n(d.actor), kind: checkKind(d.kind), total: Number(d.total), target: Number(d.target), faces, result: t(d.success ? 'log.success' : 'log.fail') });
    }
    case 'check_pending': return t('log.check_pending', { hero: n(d.hero), dice: String(d.dice) });
    case 'attack': return t('log.attack', { a: n(d.attacker), b: n(d.target) });
    case 'damage': return t('log.damage', { who: n(d.target ?? d.character), n: Number(d.amount ?? d.damage ?? 0) });
    case 'heal': return t('log.heal', { who: n(d.target ?? d.character), n: Number(d.amount ?? 0) });
    case 'death': return t('log.death', { who: n(d.character ?? d.target) });
    case 'item_taken': {
      // UX audit: what was taken (older entries without the list still name the container)
      const its = (d.items as string[] | undefined) ?? [];
      const names = (d.item_names as Record<string, string> | undefined) ?? {};
      if (its.length) return t('log.item_taken_items', { hero: n(d.hero), items: its.map((i) => item(i, names[i])).join(', '), obj: obj(d.object, d.object_name) });
      return t('log.item_taken', { hero: n(d.hero), obj: obj(d.object, d.object_name) });
    }
    case 'item_used': return t('log.item_used', { hero: n(d.hero), item: item(d.item, d.item_name) });
    case 'equipped': return t('log.equipped', { hero: n(d.hero), item: item(d.item, d.item_name) });
    case 'unequipped': return t('log.unequipped', { hero: n(d.hero), item: item(d.item, d.item_name) });
    case 'interacted': return t('log.interacted', { hero: n(d.hero), obj: obj(d.object, d.object_name), action: t(`play.act.${d.action}`) });
    case 'interaction_result': {
      // D30: what visibly happened (effects such as healing have their own lines)
      const changed = (d.changed as string[] | undefined) ?? [];
      const names = (d.changed_names as Record<string, string> | undefined) ?? {};
      if (changed.length) return t('log.result_changed', { objs: changed.map((c) => obj(c, names[c])).join(', ') });
      const full = (d.hp_full as string[] | undefined) ?? [];
      if (full.length) return t('log.result_hp_full', { who: full.map((h) => n(h)).join(', ') });
      return d.nothing_visible ? t('log.result_nothing') : '';
    }
    case 'interact_failed': return t('log.interact_failed', { hero: n(d.hero), obj: obj(d.object, d.object_name), action: t(`play.act.${d.action}`) });
    case 'turn_started': return t('log.turn_started', { who: n(d.character) });
    case 'end_turn': return t('log.end_turn', { who: n(d.hero ?? d.enemy) });
    case 'round_started': return t('log.round_started', { n: Number(d.round) });
    case 'scene_entered': return t('log.scene_entered', { name: String(d.name ?? d.scene) });
    case 'enemy_spotted': return t('log.enemy_spotted', { name: String(d.name ?? n(d.enemy)) });
    case 'enemy_control': return t('log.enemy_control', { mode: t(`play.enemy.${d.mode}`) });
    case 'outcome': return t(`play.outcome.${d.outcome}`);
    case 'quest_started': return t('log.quest_started', { name: String(d.name ?? d.quest) });
    case 'quest_done': return t('log.quest_done', { name: quest(d.quest) });
    case 'trap_triggered': return t('log.trap_triggered', { hero: n(d.hero) });
    case 'transition_proposed': return t('log.transition_proposed', { hero: n(d.by) });
    case 'started': return t('log.started');
    case 'combat_started': return t('log.combat_started');
    case 'trap_found': return t('log.trap_found', { hero: n(d.hero) });
    case 'revived': return t('log.revived', { who: n(d.target) });
    case 'revive_failed': return t('log.revive_failed', { who: n(d.target) });
    case 'item_delivered': return t('log.item_delivered', { hero: n(d.hero), item: item(d.item, d.item_name) });
    case 'quest_progress': return t('log.quest_progress', { name: quest(d.quest), n: Number(d.progress ?? 0), of: Number(d.count ?? 0) });
    case 'quest_failed': return t('log.quest_failed', { name: quest(d.quest) });
    case 'quest_rewarded': return t('log.quest_rewarded', { name: quest(d.quest) });
    case 'dialogue_started': return t('log.dialogue_started', { hero: n(d.hero), npc: typeof d.npc_name === 'string' && d.npc_name ? d.npc_name : n(d.npc) });
    case 'dialogue_choice': return d.text ? t('log.dialogue_said', { hero: n(d.hero), text: String(d.text) }) : t('log.dialogue_choice', { hero: n(d.hero) });
    case 'dialogue_ended': return t('log.dialogue_ended');
    case 'narrative': case 'narrate': return String(d.text ?? '');
    case 'event': return d.name ? t('log.event', { name: String(d.name) }) : '';
    case 'challenge_resolved': return t(`log.challenge_${d.outcome === 'success' ? 'success' : 'fail'}`);
    case 'transition': return t('log.transition');
    case 'transition_declined': return t('log.transition_declined');
    case 'transition_cancelled': return t('log.transition_cancelled');
    // D23: an unknown kind is an internal step, never shown to players as a raw identifier
    default: return '';
  }
}

/** D23: the journal. Prefers the server's saved chronicle (survives reloads, other devices, crashes), grouped by
 *  scene and round, newest first; falls back to this device's own live log when the server sends no chronicle. */
export function LogList({ view, logs, nameOf }: { view: GameView; logs: LogEntry[]; nameOf: NameOf }) {
  const t = useT();
  if (view.chronicle) return <Chronicle view={view} nameOf={nameOf} />;
  const shown = logs.slice(-60).reverse();
  return (
    <ol className="g-log" data-testid="log" aria-live="polite">
      {shown.length === 0 && <li className="muted">{t('play.log_empty')}</li>}
      {shown.map((e) => ({ e, line: logLine(view, e, nameOf, t) })).filter((x) => x.line).map(({ e, line }) => <li key={`${e.seq}-${e.kind}`} data-kind={e.kind}>{line}</li>)}
    </ol>
  );
}

function Chronicle({ view, nameOf }: { view: GameView; nameOf: NameOf }) {
  const t = useT();
  const entries = view.chronicle ?? [];
  const sceneNames = new Map<string, string>();
  for (const e of entries) if (e.kind === 'scene_entered' && e.data.name) sceneNames.set(String(e.data.scene), String(e.data.name));
  if (view.scene) sceneNames.set(view.scene.id, view.scene.name);
  // a line logged before the first scene (the game start) belongs to that first scene's group
  const firstScene = entries.find((e) => e.scene)?.scene ?? null;
  const lines = entries.map((e) => ({ e, line: logLine(view, e, nameOf, t), scene: e.scene ?? firstScene })).filter((x) => x.line).reverse();
  const items: ReactNode[] = [];
  let lastKey = '';
  for (const { e, line, scene: sid } of lines) {
    const key = `${sid ?? ''}|${e.round}`;
    if (key !== lastKey) {
      const scene = sid ? sceneNames.get(sid) ?? '' : '';
      const head = [scene, e.round > 0 ? t('log.round_header', { n: e.round }) : ''].filter(Boolean).join(' · ');
      if (head) items.push(<li key={`h-${e.seq}`} className="g-log-head" data-testid="chronicle-head">{head}</li>);
      lastKey = key;
    }
    items.push(<li key={`${e.seq}-${e.kind}`} data-kind={e.kind} className={e.kind === 'narrative' || e.kind === 'narrate' ? 'g-log-story' : undefined}>{line}</li>);
  }
  return (
    <ol className="g-log" data-testid="log" data-source="chronicle" aria-live="polite">
      {items.length === 0 ? <li className="muted">{t('play.log_empty')}</li> : items}
    </ol>
  );
}

export function ErrorLine({ err, onClose }: { err: { code: string; message: string } | null; onClose: () => void }) {
  if (!err) return null;
  return <div className="notice err" role="alert" data-testid="command-error" onClick={onClose}>{errorText({ code: `play.${err.code}`, message: err.message || err.code })}</div>;
}

export function Tabs<K extends string>({ tabs, value, onChange, label }: { tabs: { key: K; label: string; badge?: number }[]; value: K; onChange: (k: K) => void; label: string }) {
  return (
    <div className="g-tabs" role="tablist" aria-label={label}>
      {tabs.map((tb) => (
        <button key={tb.key} role="tab" aria-selected={value === tb.key} className={value === tb.key ? 'active' : ''} onClick={() => onChange(tb.key)} data-testid={`tab-${tb.key}`}>
          {tb.label}{tb.badge ? <span className="badge">{tb.badge}</span> : null}
        </button>
      ))}
    </div>
  );
}
