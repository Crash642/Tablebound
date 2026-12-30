/**
 * Building blocks shared by the play screens (solo PC, GM desktop, phone). Each one renders a part of
 * a role view and offers only commands the engine has; the server decides legality and the answer
 * (accepted / refused with a reason) is shown as is. Nothing here computes game outcomes.
 */
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { navigate } from '../app/router';
import { errorText, useT } from '../i18n';
import { play } from './api';
import type { Aim } from './aims';
import { cellAt } from './Board';
import { DefIcon } from './Icon';
import { toMenu } from './leave';
import { questLines } from './questText';
import { useAfterDice, useStageCut } from './rollStage';
import type { DefInfo } from './names';
import type { AbilityOption, ActAvail, CharView, DialogueOptionView, DialogueView, ExitView, GameView, ItemAction, LogEntry, MeView, ObjView, PartyQuestionView, QuestView, Reach, ReviveState, UnmetReason } from './types';
import { STAT_KEYS } from './types';

/** keepPanel: a step of a two-command action (go there, then do it) — the cell panel stays on the target */
export type Cmd = (type: string, payload?: Record<string, unknown>, opts?: { keepPanel?: boolean }) => Promise<unknown>;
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
      {/* a finished game has no turn: the outcome pill below says what happened */}
      {!view.outcome && <span data-testid="turn-active">{active ? t('play.turn.of', { name: who }) : t('play.turn.none')}</span>}
      {!view.outcome && view.turn.movement_left != null && active && active !== 'hidden' && view.turn.side === 'heroes' && (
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
  const shifted = full && STAT_KEYS.map((k) => ({ cur: full.effective_stats[k], diff: (full.effective_stats[k] ?? 0) - (full.base_stats[k] ?? full.effective_stats[k] ?? 0) }))
    .find((s) => s.cur != null && s.diff !== 0);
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
          {/* U10: «6 (+2)» reads like one more bonus — say that the number already holds it */}
          {shifted && <p className="muted small" data-testid="stats-included">{t('play.stat_included', { cur: shifted.cur, diff: shifted.diff > 0 ? `+${shifted.diff}` : `−${-shifted.diff}` })}</p>}
          <div className="muted g-derived">
            <span>{t('play.defense', { n: full.defense })}</span>
            <span>{t('play.movement_cells', { count: full.movement })}</span>
          </div>
        </>
      )}
      <Statuses list={me.statuses} nameOf={nameOf} />
      {(me.revive?.attempts_left ?? me.revive_left ?? 0) > 0 && <div className="muted">{t('play.revive_left', { n: me.revive?.attempts_left ?? me.revive_left ?? 0 })}</div>}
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
export function tOr(t: (k: string, p?: Record<string, string | number>) => string, key: string, fallback: string): string {
  const v = t(key);
  return v === key ? fallback.replace(/[_-]+/g, ' ') : v;
}

const SLOTS = ['weapon', 'armor', 'shield', 'accessory'] as const;

/** "Защита +1 · Урон −2": the concrete changes the server computed for equipping/removing (D27). */
function changesText(t: ReturnType<typeof useT>, ch: Record<string, number> | undefined): string {
  const parts = Object.entries(ch ?? {}).map(([k, v]) => `${tOr(t, `stat.${k}`, tOr(t, `play.change.${k}`, k))} ${v > 0 ? '+' : '−'}${Math.abs(v)}`);
  return parts.length ? parts.join(' · ') : t('play.change.none');
}

export function Inventory({ me, nameOf, cmd, canAct, big, target, ally }: { me: MeView; nameOf: NameOf; cmd: Cmd; canAct: boolean; big?: boolean; target?: string | null; ally?: string | null }) {
  const t = useT();
  const opts = me.item_options;
  const counts = useMemo(() => {
    const m = new Map<string, number>();
    me.inventory.forEach((i) => m.set(i, (m.get(i) ?? 0) + 1));
    return [...m.entries()];
  }, [me.inventory]);
  const why = (a: { available: boolean; reason: string | null }) => (a.available ? undefined : errorText({ code: `play.${a.reason}`, message: a.reason ?? '' }));
  // U23: a tap opens the item's whole card (the full player-facing text, never cut)
  const [open, setOpen] = useState<string | null>(null);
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
            <li key={id} className={`g-item ${open === id ? 'open' : ''}`} data-testid={`item-${id}`}>
              <DefIcon def={d} />
              <div className="grow">
                <button type="button" className="g-item-name" aria-expanded={open === id} onClick={() => setOpen(open === id ? null : id)} data-testid={`item-open-${id}`}>
                  <strong>{d.name}</strong>{n > 1 && <span className="muted"> ×{n}</span>}
                  {d.flavor && <span className="muted small" aria-hidden="true"> {open === id ? '▴' : '▾'}</span>}
                </button>
                {d.flavor && <div className={`muted small g-flavor ${open === id ? 'full' : 'clamp'}`} data-testid="item-flavor">{d.flavor}</div>}
                {sameWorn && <div className="muted small" data-testid="item-same-worn">{t('play.same_worn')}</div>}
                {acts.filter((a) => a.type === 'use').map((a) => idleItem(a, ally, me.id)).filter(Boolean).map((r) => <div key={r} className="muted small" data-testid="item-idle">{errorText({ code: `play.${r}`, message: r! })}</div>)}
                {acts.filter((a) => a.type === 'equip').map((a) => (
                  <div key="eq" className="muted small" data-testid="item-equip-info">
                    {t(`play.slot.${a.slot}`)}{a.replaces ? ` · ${t('play.replaces', { item: nameOf(a.replaces).name })}` : ''} · {changesText(t, a.changes)}
                  </div>
                ))}
                {!acts.length && (d.kind === 'tool' || d.kind === 'item') && <div className="muted small">{t(d.kind === 'tool' ? 'play.item_tool_hint' : 'play.item_plain_hint')}</div>}
              </div>
              {acts.map((a) => a.type === 'use'
                ? <button key="use" disabled={!canAct || !a.available || !!idleItem(a, ally, me.id) || (a.target === 'enemy' && !target)} title={why(a) ?? (a.target === 'enemy' && !target ? t('play.ability_pick_target') : undefined)}
                    onClick={() => void cmd('use_item', { hero: me.id, item: id, ...(a.target === 'ally' || a.target === 'enemy' ? targetFor(a.target, target, ally, me.id) : a.target !== 'self' && target ? { target } : {}) })} data-testid="item-use">{t('play.use')}</button>
                : <button key="equip" disabled={!canAct || !a.available} title={why(a)} onClick={() => void cmd('equip', { hero: me.id, item: id })} data-testid="item-equip">{t('play.equip')}</button>)}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// ------------------------------------------------------------------ abilities

/** Night task §1.2: a too-far action next to a reachable cell is offered as «go there and do it» — two ordinary commands,
 * each judged by the server; the second only follows a step that was made. U19: when the walk started the storyteller
 * (a pause), `onDefer` keeps the action until the pause is closed instead of a second, identical tap. */
export type Defer = (type: string, payload: Record<string, unknown>, walkOn?: boolean) => void;
export async function goThenDo(cmd: Cmd, hero: string, to: [number, number], type: string, payload: Record<string, unknown>, onDefer?: Defer): Promise<void> {
  const r = await cmd('move', { hero, x: to[0], y: to[1] }, { keepPanel: true }) as { status?: string; log?: LogEntry[] } | null;
  if (r?.status !== 'committed') return;
  // a trap or an enemy come into sight stopped the hero: whether to go on is the player's choice again
  const walk = (r.log ?? []).findLast((e) => e.kind === 'moved')?.data, end = (walk?.path as [number, number][] | undefined)?.at(-1);
  const alarm = !!walk?.stopped && walk.stopped !== 'pause' && (end?.[0] !== to[0] || end[1] !== to[1]);
  if (onDefer && (r.log ?? []).some((e) => e.kind === 'narrative' || e.kind === 'transition_proposed')) { onDefer(type, payload, !alarm); return; }
  if (alarm) return;
  await cmd(type, payload);
}

/** U10: an attack's own correction of the roll, said before the tap (0: nothing to say). */
export const accuracyText = (t: (k: string, p?: Record<string, string | number>) => string, a: number | undefined): string =>
  (a ? t('play.hint.accuracy', { n: a > 0 ? `+${a}` : `−${-a}` }) : '');

/** The target an ability or item gets from the selected cell, by its kind: an enemy for an enemy action, a hero (a
 * companion or oneself) for an ally action — an ally heal never goes to the selected enemy, and a companion can be
 * healed by choosing their cell; with no hero chosen an ally action falls back to `self` (the server does the same). */
export function targetFor(kind: string, enemy: string | null | undefined, ally: string | null | undefined, self: string | null): { target?: string } {
  if (kind === 'enemy') return enemy ? { target: enemy } : {};
  if (kind === 'ally') return ally ? { target: ally } : self ? { target: self } : {};
  if (kind === 'any_character') return enemy ? { target: enemy } : ally ? { target: ally } : {};
  return {};
}

/** B5.3: a help that would change nothing now is not offered: the server names the reason, or whom the thing would help. */
const IDLE = new Set(['full_health', 'nobody_hurt', 'nothing_to_lift', 'no_need']);
export function idleItem(a: ItemAction, ally: string | null | undefined, self: string): string | null {
  if (!a.available) return a.reason && IDLE.has(a.reason) ? a.reason : null;
  return a.idle?.[targetFor(a.target ?? '', null, ally, self).target ?? self] ?? null;
}

/** How many of the visible enemies it reaches from here, before one of them is chosen. */
const reachText = (t: (k: string, p?: Record<string, string | number>) => string, all: Aim[]): string => {
  const n = all.filter((x) => x.ready).length;
  return n ? t('play.aim.ready', { n, all: all.length }) : t(all.some((x) => x.step) ? 'play.aim.step' : 'play.aim.none');
};

/** An ability for one's own side names everybody it may go to: each hero has a button of their own, closed with the reason
 * when out of reach. The hero chosen on the map (oneself when nobody is) keeps the row's main button. */
function AllyButtons({ ability, me, aims, chosen, canAct, cmd, onDefer }: {
  ability: string; me: MeView; aims: Aim[]; chosen: string; canAct: boolean; cmd: Cmd; onDefer?: Defer }) {
  const t = useT();
  const main = aims.some((x) => x.id === chosen) ? chosen : me.id;
  const reason = (x: Aim) => (!x.ready && !x.step && x.reason ? errorText({ code: `play.${x.reason}`, message: x.reason }) : undefined);
  // P8: a closed button says why, visibly: a tooltip never shows on a phone
  const closed = new Map<string, string[]>();
  for (const x of aims) if (x.reason && !TURN_WIDE.has(x.reason) && reason(x)) closed.set(reason(x)!, [...closed.get(reason(x)!) ?? [], x.self ? t('play.aim.self') : x.name]);
  return (
    <span className="ability-aims" role="group" aria-label={t('play.aim.whom')}>
      {aims.map((x) => {
        const payload = { hero: me.id, ability, target: x.id };
        return (
          <button key={x.id} type="button" className={x.id === main ? 'chosen' : ''} disabled={!canAct || (!x.ready && !x.step)} title={reason(x)}
            data-target={x.id} data-approach={x.step?.join(',')} data-reason={x.reason ?? ''} data-testid={x.id === main ? `ability-${ability}` : `ability-${ability}-on-${x.id}`}
            onClick={() => void (x.step ? goThenDo(cmd, me.id, x.step, 'use_ability', payload, onDefer) : cmd('use_ability', payload))}>
            {x.step && t('play.act.approach')}{x.self ? t('play.aim.self') : x.name}</button>
        );
      })}
      {[...closed].map(([why, who]) => <span key={why} className="muted small" data-testid={`ability-closed-${ability}`}>{who.join(', ')}: {why}</span>)}
    </span>
  );
}

export function Abilities({ me, nameOf, cmd, canAct, target, ally, compact, enemiesInSight = true, verdicts, onDefer, aims, onAim }: {
  me: MeView; nameOf: NameOf; cmd: Cmd; canAct: boolean; target?: string | null; ally?: string | null; compact?: boolean; enemiesInSight?: boolean;
  /** U9: the server's verdict on each ability against each enemy (`actions_by_hero[me].abilities`) */
  verdicts?: Record<string, Record<string, ActAvail & Reach>>; onDefer?: Defer;
  /** B5.2: whom an ability reaches (`aimsOf`), and the one whose targets the map marks now */
  aims?: (ability: string) => Aim[]; onAim?: (ability: string | null) => void }) {
  const t = useT();
  const [about, setAbout] = useState<string | null>(null);
  // the panel goes to another tab with a row open: its marks leave the map with it
  useEffect(() => () => onAim?.(null), [onAim]);
  if (!me.abilities.length) return null;
  // D15: the server says each ability's context and whether it can be used now; an ability of the other context
  // (combat buff while exploring, exploration skill in a fight) is not offered, passives have no use button
  const opts: AbilityOption[] = me.ability_options ?? me.abilities.map((id) => ({ id, context: 'any' as const, target: 'self', range: 0,
    cooldown: me.cooldowns[id] ?? 0, cooldown_turns: 0, usable: (me.cooldowns[id] ?? 0) === 0, reason: null, ends_turn: false }));
  // the dock does not offer an attack while no enemy is in sight (the hero sheet still lists it)
  const active = opts.filter((o) => o.context !== 'passive' && o.reason !== 'wrong_context' && !(compact && o.target === 'enemy' && !enemiesInSight));
  const passive = opts.filter((o) => o.context === 'passive');
  const hidden = opts.length - active.length - passive.length;
  // the map marks the targets of the row under the pointer or the focus; the one opened by a tap keeps its marks
  const marks = (a: string | null) => (onAim && a ? { onPointerEnter: () => onAim(a), onFocus: () => onAim(a), onPointerLeave: () => onAim(about), onBlur: () => onAim(about) } : {});
  // night task §1.2: the dock lists only what can be tried in this situation; the hero sheet keeps the full list
  if (compact && !active.length) return null;
  return (
    <section className={`abilities ${compact ? 'compact' : ''}`} data-testid="abilities">
      <h4>{t('play.abilities')}</h4>
      <ul>
        {active.map((o) => {
          const a = o.id;
          const chosen = targetFor(o.target, target, ally, null).target ?? null;
          const noTarget = o.target === 'enemy' && !target;
          // U9: whether it reaches THIS enemy is known before the tap — in reach, a step away, or not this turn
          const v = o.target === 'enemy' && target ? verdicts?.[a]?.[target] : undefined;
          const step = o.usable && v && !v.available && v.reason === 'out_of_range' ? v.approach : undefined;
          const closed = o.usable && !!v && !v.available && !step;
          const all = o.usable && (o.target === 'enemy' || o.target === 'ally') ? aims?.(a) ?? [] : [];
          const why = !o.usable && o.reason && o.reason !== 'cooldown' ? t(`play.ability_reason.${o.reason}`) : noTarget && o.usable ? t('play.ability_pick_target')
            : closed && v?.reason && !TURN_WIDE.has(v.reason) ? errorText({ code: `play.${v.reason}`, message: v.reason }) : '';
          const payload = { hero: me.id, ability: a, ...(chosen ? { target: chosen } : {}) };
          const line = nameOf(a).flavor;
          return (
            <li key={a} className="ability-row" data-context={o.context} {...marks(all.length > 0 ? a : null)}>
              <span className="grow ability-text">
                {/* what it does, in words: always on the hero sheet, by a tap on the name in the dock */}
                {compact && line ? (
                  <button type="button" className="ability-name ability-more" aria-expanded={about === a} onClick={() => { setAbout(about === a ? null : a); onAim?.(about === a ? null : a); }}
                    data-testid={`ability-about-${a}`}>{nameOf(a).name}<span className="muted small" aria-hidden="true"> {about === a ? '▴' : '▾'}</span></button>
                ) : <span className="ability-name">{nameOf(a).name}</span>}
                <span className="ability-meta">
                  {(o.target === 'enemy' || o.target === 'ally') && o.range > 0 && <span className="muted small">{t('play.hint.range', { n: o.range })}</span>}
                  {!!o.accuracy && <span className="muted small" data-testid={`ability-accuracy-${a}`}>{accuracyText(t, o.accuracy)}</span>}
                  {o.ends_turn && <span className="tag-ends" data-testid={`ability-ends-${a}`}>{t('play.hint.ends_turn')}</span>}
                  {o.cooldown > 0 && <span className="pill">{t('play.cooldown', { n: o.cooldown })}</span>}
                  {o.target === 'enemy' && all.length > 0 && <span className="muted small" data-testid={`ability-reach-${a}`}>{reachText(t, all)}</span>}
                  {why && <span className="muted small" data-testid={`ability-reason-${a}`}>{why}</span>}
                </span>
              </span>
              {o.target === 'ally' && all.length
                ? <AllyButtons ability={a} me={me} aims={all} chosen={ally ?? me.id} canAct={canAct} cmd={cmd} onDefer={onDefer} />
                : <button disabled={!canAct || !o.usable || noTarget || closed} data-approach={step?.join(',')} data-reason={v?.reason ?? o.reason ?? ''}
                  onClick={() => void (step ? goThenDo(cmd, me.id, step, 'use_ability', payload, onDefer) : cmd('use_ability', payload))}
                  data-testid={`ability-${a}`}>{step && t('play.act.approach')}{chosen && chosen !== me.id ? t('play.use_on_target') : t('play.use')}</button>}
              {line && (!compact || about === a) && <span className="muted small ability-line" data-testid={`ability-line-${a}`}>{line}</span>}
            </li>
          );
        })}
      </ul>
      {!compact && passive.length > 0 && (
        <ul className="passives" data-testid="abilities-passive">
          {passive.map((o) => (
            <li key={o.id} className="ability-row muted">
              <span className="grow">{nameOf(o.id).name}</span><span className="pill">{t('play.ability_passive')}</span>
              {nameOf(o.id).flavor && <span className="small ability-line" data-testid={`ability-line-${o.id}`}>{nameOf(o.id).flavor}</span>}</li>
          ))}
        </ul>
      )}
      {!compact && hidden > 0 && <div className="muted small" data-testid="abilities-other-context">{t(me.ability_options?.some((o) => o.context === 'exploration' && o.reason === 'wrong_context') ? 'play.ability_hidden_exploration' : 'play.ability_hidden_combat', { n: hidden })}</div>}
    </section>
  );
}

// ------------------------------------------------------------------ actions for the selected cell

// P8: turn-wide reasons are shown once (the turn line says them), not under every button
const TURN_WIDE = new Set(['busy', 'not_your_turn', 'dialogue_active', 'turn_ending', 'dead', 'paused', 'check_pending']);

/** A styling hint for an action button (its icon in the personal panel): the command, or the object action's name. */
function actKind(type: string, payload: Record<string, unknown>): string {
  if (type === 'interact') return String(payload.action ?? 'interact');
  if (type === 'take_item') return 'take';
  if (type === 'dialogue_start') return 'talk';
  if (type === 'attack') return payload.unarmed ? 'unarmed' : 'attack';
  return type;
}

/**
 * What the acting hero can try on the selected cell: move (when the cell is a legal destination), and exactly the
 * actions the server lists for that hero (D17: view.actions_by_hero — interactions, one take per concrete item,
 * attack/unarmed, talk, revive), each with the reason when it is closed. Nothing is guessed from an object's kind.
 */
export function CellActions({ view, hero, cell, legal, cmd, canAct, nameOf, onClose, onDefer }: {
  view: GameView; hero: MeView | CharView | null; cell: { x: number; y: number } | null; legal: boolean; cmd: Cmd; canAct: boolean; nameOf: NameOf; onClose?: () => void;
  /** U19: the step opened a narration/confirmation pause — keep the action and do it once the pause is closed */
  onDefer?: Defer;
}) {
  const t = useT();
  if (!cell || !hero) return <p className="muted" data-testid="cell-actions-empty">{t('play.select_cell')}</p>;
  const { chars, objs } = cellAt(view, cell.x, cell.y);
  const H = hero.id;
  const btn = (key: string, label: string, type: string, payload: Record<string, unknown>, primary = false) => (
    <button key={key} className={primary ? 'primary' : ''} disabled={!canAct} onClick={() => void cmd(type, payload)} data-testid={`act-${key}`} data-act={actKind(type, payload)}>{label}</button>
  );
  const items: ReactNode[] = [];
  // moving is the main action only on an empty cell; next to an object or a character their actions come first
  if (legal) items.push(btn('move', t('play.act.move'), 'move', { hero: H, x: cell.x, y: cell.y }, chars.length === 0 && objs.length === 0));
  const acts = view.actions_by_hero?.[H];
  const why = (a: { available: boolean; reason: string | null; reason_detail?: UnmetReason | null }) => (a.available ? ''
    : a.reason === 'condition_unmet' && a.reason_detail ? reasonText(t, a.reason_detail) : errorText({ code: `play.${a.reason}`, message: a.reason ?? '' }));
  // P8: a disabled button says why, visibly (a tooltip never shows on a phone)
  const far = (a: { available: boolean; reason: string | null }) => !a.available && (a.reason === 'too_far' || a.reason === 'out_of_range');
  const sbtn = (key: string, label: ReactNode, a: { available: boolean; reason: string | null; reason_detail?: UnmetReason | null }, type: string, payload: Record<string, unknown>, primary = false,
    reach?: Reach | null) => reach?.approach && far(a) ? (
    <span key={key} className="act-with-reason">
      <button className={primary ? 'primary' : ''} disabled={!canAct} onClick={() => void goThenDo(cmd, H, reach.approach!, type, payload, onDefer)}
        data-testid={`act-${key}`} data-act={actKind(type, payload)} data-approach={reach.approach.join(',')}>{t('play.act.approach')}{label}</button>
    </span>
  ) : (
    <span key={key} className="act-with-reason">
      <button className={primary ? 'primary' : ''} disabled={!canAct || !a.available} title={why(a) || undefined}
        onClick={() => void cmd(type, payload)} data-testid={`act-${key}`} data-act={actKind(type, payload)} data-reason={a.reason ?? ''}>{label}</button>
      {/* a far target with a step towards it says so once, on that step (below), not on every action */}
      {!a.available && a.reason && !TURN_WIDE.has(a.reason) && !(reach?.toward && far(a)) && <span className="muted small act-reason" data-testid={`act-reason-${key}`}>{why(a)}</span>}
    </span>
  );
  // playtest: out of reach this turn — one ordinary move along the shortest walk (the next turns go on from there)
  const towardBtn = (key: string, reach?: Reach | null) => reach?.toward ? (
    <span key={`toward-${key}`} className="act-with-reason">
      <button disabled={!canAct} onClick={() => void cmd('move', { hero: H, x: reach.toward![0], y: reach.toward![1] })}
        data-testid={`act-toward-${key}`} data-act="move" data-toward={reach.toward.join(',')}>{t('play.act.toward')}</button>
      <span className="muted small act-reason">{t('play.toward_hint')}</span>
    </span>
  ) : null;
  const exits = (view.exits ?? []).filter((e) => e.x === cell.x && e.y === cell.y);
  // a hatch or a gate standing on an exit: the exit's own «go» (with the party roll call) is the one way to leave
  // U11: a spent one-time action stays visible as «already done» (the server refuses a repeat), it does not vanish
  const actButtons = (o: ObjView) => (acts?.objects[o.id]?.interactions ?? []).filter((a) => a.reason !== 'not_available'
    && !(a.action === 'travel' && exits.length > 0)).map((a) => {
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
      a.key === 'missing' ? t('play.act_needs_key') : a.key === 'held' ? t('play.act_has_key') : '', ...(a.spent ? [t('play.hint.spent')] : fx),
      fullNow ? t('play.hint.hp_full') : '',
      // UX audit: a meaningful check ends the turn whatever the result — say so before the click
      a.kind === 'check' ? t('play.hint.ends_turn') : ''].filter(Boolean).join(' · ');
    const rest = a.action === 'use' && (a.effects ?? []).some((h) => h.kind === 'heal');
    return sbtn(`${a.action}-${o.id}`, <>{rest ? t('play.act.rest') : tOr(t, `play.act.${a.action}`, a.action)}{hint && <span className="muted small"> ({hint})</span>}</>, a,
      'interact', { hero: H, object: o.id, action: a.action }, false, acts?.objects[o.id]);
  });
  // D16: one take per concrete item of this object, labelled with the item (and the object when several are here)
  const takeButtons = (o: ObjView) => (acts?.objects[o.id]?.take ?? []).map((x) =>
    sbtn(`take-${o.id}-${x.item}`, <>{t('play.act.take')} {nameOf(x.item).name}{x.count > 1 ? ` ×${x.count}` : ''}{objs.length > 1 ? <span className="muted small"> ({o.name})</span> : null}</>,
      x, 'take_item', { hero: H, object: o.id, item: x.item }, false, acts?.objects[o.id]));
  const exitAvail = (e: ExitView) => exitAvailability(e, H, !!view.combat);
  for (const e of exits) {
    const others = (e.can_pass ?? []).filter((h) => h !== H);
    const closedForMe = !exitOpenFor(e, H);
    items.push(
      <div key={`exit-${e.transition}`} className="act-group" data-testid={`exit-${e.transition}`}>
        <div><strong>{t('play.exit')}</strong> <span className="muted">{e.to_scene_name ?? t('play.exit_unknown')}{!closedForMe ? '' : others.length ? ` · ${t('play.exit_not_for', { who: charName(view, H) })}` : ` · ${t('play.exit_closed')}`}</span></div>
        {closedForMe && others.length > 0 && (
          <div className="small warn" data-testid={`exit-handover-${e.transition}`}>
            {t('play.exit_handover', { who: others.map((h) => charName(view, h)).join(', ') })}
          </div>
        )}
        {(e.party_near ?? []).length + (e.party_far ?? []).length > 1 && (
          // D37: everyone must gather here and agree — show who is here and who is still away (a lone hero needs no roll call)
          <div className="muted small" data-testid={`exit-party-${e.transition}`}>
            {(e.party_near ?? []).length === 0
              ? <span className="warn">{t('play.exit_gather', { who: (e.party_far ?? []).map((h) => charName(view, h)).join(', ') })}</span>
              : <>{t('play.exit_near', { who: (e.party_near ?? []).map((h) => charName(view, h)).join(', ') })}
                {(e.party_far ?? []).length > 0 && <> · <span className="warn">{t('play.exit_far', { who: (e.party_far ?? []).map((h) => charName(view, h)).join(', ') })}</span></>}</>}
          </div>
        )}
        <div className="act-buttons">{towardBtn(`exit-${e.transition}`, acts?.exits?.[e.transition])}
          {sbtn(`travel-${e.transition}`, e.to_scene_name ? t('play.act.travel_to', { name: e.to_scene_name }) : t('play.act.travel'), exitAvail(e), 'travel', { hero: H, transition: e.transition }, true, acts?.exits?.[e.transition])}</div>
      </div>,
    );
  }
  for (const o of objs) {
    const buttons = [towardBtn(o.id, acts?.objects[o.id]), ...actButtons(o), ...takeButtons(o)].filter(Boolean);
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
      const hint = ends ? [accuracyText(t, a.accuracy), t('play.hint.ends_turn')].filter(Boolean).join(' · ')
        : a.check ? t('play.dialogue.check', { stat: t(`enum.stat.${a.check.stat}`), difficulty: t(`enum.difficulty.${a.check.difficulty}`) }) : '';
      return sbtn(`${a.type}-${c.id}`, <>{t(LABEL[a.type])}{hint && <span className="muted small"> ({hint})</span>}</>, a, type, payload, a.type === 'attack' || a.type === 'talk', a);
    });
    const toward = towardBtn(c.id, list.find((a) => a.toward));
    if (toward) buttons.unshift(toward);
    items.push(
      <div key={c.id} className="act-group" data-testid={`${c.side === 'enemy' ? 'enemy' : c.side === 'npc' ? 'npc' : 'char'}-${c.id}`}>
        <div><strong>{c.name}</strong>{c.side !== 'npc' && <span className="muted"> {t('play.hp_value', { hp: c.hp, max: c.max_hp })}</span>}</div>
        {/* §2.2 «Описание»: the player-facing line of who this is (D28 flavor), no roll, no command */}
        {c.side !== 'hero' && nameOf(c.ref).flavor && <div className="muted small g-flavor" data-testid={`char-flavor-${c.id}`}>{nameOf(c.ref).flavor}</div>}
        {buttons.length > 0 && <div className="act-buttons">{buttons}</div>}
      </div>,
    );
  }
  if (acts?.blocked && items.length) items.unshift(<div key="blocked" className="muted small" data-testid="cell-actions-blocked">{errorText({ code: `play.${acts.blocked}`, message: acts.blocked })}</div>);
  return (
    <section className="cell-actions" data-testid="cell-actions">
      <h4 className="cell-head">{t('play.cell', { x: cell.x + 1, y: cell.y + 1 })}
        {onClose && <button className="ghost cell-close" onClick={onClose} aria-label={t('play.dismiss')} data-testid="cell-close">×</button>}</h4>
      {items.length ? items : <p className="muted" data-testid="cell-nothing">{t(view.scene?.explored?.length && view.scene.explored[cell.y]?.[cell.x] !== '1' ? 'play.cell_unexplored'
        : view.scene?.terrain?.walls?.[cell.y]?.[cell.x] === '#' ? 'play.cell_wall' : 'play.nothing_here')}</p>}
    </section>
  );
}

// ------------------------------------------------------------------ turn state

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

/** P5: a turn change is announced (in a solo game the same hero acts again in the next round — visibly). */
/** U18: in combat — who fights, in which fixed order, whose turn it is now, everyone's visible HP and states. */
export function CombatOrder({ view, nameOf }: { view: GameView; nameOf: NameOf }) {
  const t = useT();
  const order = view.turn.order;
  if (!view.combat || !order?.length || view.outcome) return null;
  const all = [...view.heroes, ...view.enemies];
  return (
    <div className="combat-order" data-testid="combat-order" role="group" aria-label={t('play.combat_order')}>
      <span className="combat-order-head">{t('play.combat_round', { n: view.round })}</span>
      <ol>
        {order.map((o) => {
          const c = all.find((x) => x.id === o.id);
          if (!c) return null;
          const pct = c.max_hp > 0 ? Math.max(0, Math.min(100, (100 * c.hp) / c.max_hp)) : 0;
          const now = view.turn.active === o.id;
          return (
            <li key={o.id} className={`co-${o.side} ${now ? 'now' : ''}`} data-testid={`co-${o.id}`} aria-current={now ? 'step' : undefined}>
              <span className="co-name">{now && <span aria-hidden="true">▶ </span>}{c.name}</span>
              <span className="co-hp" aria-label={t('play.hp_value', { hp: c.hp, max: c.max_hp })}><span style={{ width: `${pct}%` }} /></span>
              <span className="co-num">{c.hp}/{c.max_hp}</span>
              {c.statuses.length > 0 && <span className="co-st" title={c.statuses.map((s) => nameOf(s.effect).name).join(', ')}>✦{c.statuses.length}</span>}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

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
  if (shown !== key || view.outcome) return null;
  return (
    <div className="g-turn-banner" role="status" data-testid="turn-banner">
      {t('play.turn_banner', { n: view.round, who: charName(view, view.turn.active) })}
    </div>
  );
}

import { SpoonPicture } from './SpoonPicture';

// ------------------------------------------------------------------ pause (narrative / transition)

/** Audit-2 P2: an answer names the pause it was given to and, for a transition, the exact proposal (tr-N), so a
 * late or retried answer can never be applied to a newer proposal (the server refuses it). */
export function ackBinding(p: { id: string; kind: string; proposal?: string | null; data?: Record<string, unknown> }): Record<string, unknown> {
  const proposal = p.proposal ?? (p.data?.proposal as string | undefined) ?? null;
  return { pause: p.id, ...(p.kind === 'transition' && proposal ? { proposal } : {}) };
}

/** The answer button takes the keyboard focus WITHOUT scrolling: autoFocus scrolled the phone's dock down to the
 * button and hid the beginning of a long narration under the map (night task §13, 320 px). Stable identity, so
 * React calls it on mount only and never steals the focus back on a re-render. */
const focusQuietly = (el: HTMLButtonElement | null) => el?.focus({ preventScroll: true });

export function PausePanel({ view, heroIds, gm, cmd, logs, host, busy }: { view: GameView; heroIds: string[]; gm?: boolean; cmd: Cmd; logs: LogEntry[]; host?: boolean; busy?: boolean }) {
  const t = useT();
  // U3: the words of the story tell what a roll decided, so they are read after its dice; the button does not wait
  const dice = useStageCut(logs) !== Infinity;
  const p = view.pause;
  if (!p) return null;
  // a call to go on has only its own words: the last story text was read before and is not about the way ahead
  const own = p.text || (p.data?.text as string | undefined);
  const text = p.kind === 'transition' ? own : own || view.world?.narrative?.text || lastNarration(logs);
  // the GM answers as the GM and for the heroes played at this computer (`heroIds`): nobody else can speak for them
  const asGm = !!gm && p.awaiting.includes('gm');
  const mine = heroIds.filter((h) => p.awaiting.includes(h));
  const canAck = asGm || mine.length > 0;
  // playtest: «waiting for…» and «don't wait» only concern other people — never the viewer's own heroes (solo)
  const others = p.awaiting.filter((a) => (a === 'gm' ? !gm : !heroIds.includes(a)));
  // several own heroes answer one after another: each answer moves the revision, so parallel answers would collide
  // (C-FTS-15); one refusal ends the proposal
  const ack = async (accept: boolean) => {
    const bind = ackBinding(p);
    if (asGm) await cmd('ack', { accept, ...bind });
    else for (const h of accept ? mine : mine.slice(0, 1)) await cmd('ack', { hero: h, accept, ...bind });
  };
  // S2: the one who called everyone on, the host and the GM may take the proposal back while somebody has not answered
  // (a phone may be gone); nobody answers for the missing player, and the binding keeps a late click off a newer proposal
  const mayWithdraw = p.kind === 'transition' && !canAck && (gm || host || (!!p.by && heroIds.includes(p.by)));
  const withdraw = () => cmd('ack', { ...(gm || host ? {} : { hero: p.by }), accept: false, ...ackBinding(p) });
  return (
    <section className={`pause-panel pause-${p.kind}`} data-testid="pause-panel" role="dialog" aria-label={t(`play.pause.${p.kind}`)}>
      <h3>{t(`play.pause.${p.kind}`)}</h3>
      {p.kind === 'transition' && (
        // who calls everyone on and where to (a scene not entered yet stays an unexplored place)
        <p data-testid="pause-to-scene">{p.by
          ? t('play.pause.proposed', { who: charName(view, p.by), name: p.to_scene_name ?? t('play.exit_unknown') })
          : t('play.pause.to_scene', { name: p.to_scene_name ?? t('play.exit_unknown') })}</p>
      )}
      {dice && p.kind === 'narrative' ? <p className="muted" data-testid="pause-dice">{t('play.pause.dice')}</p> : <>
        {p.audio?.startsWith('sp.v.') && <SpoonPicture view={view} audio={p.audio} speaker={text?.split(' — ')[0]} />}
        {text ? <p className="narrative" data-testid="narrative-text">{text}</p> : p.kind !== 'transition' && <p className="muted">{t('play.pause.no_text')}</p>}
      </>}
      {others.length > 0 && <div className="muted" data-testid="pause-awaiting">{t('play.pause.awaiting', { who: others.map((a) => (a === 'gm' ? t('play.gm') : charName(view, a))).join(', ') })}</div>}
      <div className="row">
        {canAck && <button className="primary" disabled={busy} onClick={() => void ack(true)} data-testid="pause-ack" ref={focusQuietly}>{p.kind === 'transition' ? t('play.pause.accept') : t('play.pause.continue')}</button>}
        {canAck && p.kind === 'transition' && <button disabled={busy} onClick={() => void ack(false)} data-testid="pause-decline">{t('play.pause.decline')}</button>}
        {mayWithdraw && <button disabled={busy} onClick={() => void withdraw()} data-testid="pause-withdraw">{t('play.pause.withdraw')}</button>}
        {host && p.kind === 'narrative' && others.length > 0 && <button disabled={busy} onClick={() => void cmd('narrative_skip_wait', {})} data-testid="pause-skip">{t('play.pause.skip_wait')}</button>}
      </div>
    </section>
  );
}

/** Playtest: the end of the adventure is a card of its own — what happened, how long it took, what was achieved — and
 * on the host device the one way on: save the finished game (the menu then shows it as won/lost) and return. */
export function OutcomeCard({ view, logs, host, saved }: { view: GameView; logs: LogEntry[]; host: boolean; saved?: boolean }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (!view.outcome) return null;
  const text = view.world?.narrative?.text || lastNarration(logs);
  const done = view.quests.filter((q) => q.status === 'done').map((q) => q.name ?? q.title).filter(Boolean);
  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      await play.saveAndFinish(view.id);
      await toMenu();
    } catch (e) {
      setErr(errorText(e as { code: string; message: string }));
      setBusy(false);
    }
  };
  return (
    <section className={`outcome-card outcome-${view.outcome}`} data-testid="outcome-card" role="status">
      <h3>{t(`play.outcome.${view.outcome}`)}</h3>
      {text && <p className="narrative" data-testid="outcome-text">{text}</p>}
      <p className="muted small">{t('play.end.rounds', { n: view.round })}</p>
      {done.length > 0 && <p className="small" data-testid="outcome-quests">{t('play.end.quests_done', { list: done.join(', ') })}</p>}
      {host ? (saved ? <button className="primary" onClick={() => navigate('/')} data-testid="outcome-menu">{t('play.end.to_menu')}</button>
        : <button className="primary" disabled={busy} onClick={() => void save()} data-testid="outcome-save">{t('play.end.save_exit')}</button>)
        : <p className="muted small">{t('play.end.host_saves')}</p>}
      {err && <p className="err small" role="alert">{err}</p>}
    </section>
  );
}

export function lastNarration(logs: LogEntry[]): string | null {
  for (let i = logs.length - 1; i >= 0; i--) {
    const d = logs[i].data;
    if ((logs[i].kind === 'narrate' || logs[i].kind === 'narrative') && typeof d.text === 'string') return d.text;
  }
  return null;
}

/** The words left standing under the map of the Seventh Spoon. A conversation held since then has moved the scene on:
 * «Fedor has climbed the barrel» must not stay there after he jumped down to embrace you. */
export function standingWords(view: GameView, logs: LogEntry[]): string | null {
  if (!view.scene?.image?.startsWith('sp.map.')) return lastNarration(logs);
  const since = logs.findLastIndex((e) => e.kind === 'dialogue_started');
  return lastNarration(logs.slice(since + 1));
}

// ------------------------------------------------------------------ dialogue

/** U07: the server's reason in words (item / stat / known quest / «not yet»). */
export function reasonText(t: (k: string, p?: Record<string, string | number>) => string, r: UnmetReason | null | undefined): string {
  if (!r) return '';
  const p: Record<string, string | number> = { item: r.item ?? '', quest: r.quest ?? '', value: r.value ?? 0, stat: r.stat ? t(`enum.stat.${r.stat}`) : '' };
  const key = `reason.${r.code}`;
  const s = t(key, p);
  return s === key ? t('reason.not_yet') : s;
}

/** U5: whether this screen may give this answer — the speaking hero's own device, or the GM in an open talk, never a
 * secret answer and never the hero's own word (the server's own rule; it refuses anybody else in any case). */
export function mayAnswer(d: DialogueView, heroIds: string[], gm: boolean, o?: DialogueOptionView): boolean {
  if (d.party) return d.party.seats.length > 0;
  return heroIds.includes(d.hero) || (gm && !d.private && !d.own && !o?.secret);
}

/** Whether the open conversation is this screen's own: its hero speaks, or everybody is asked. */
export function ownTalk(d: DialogueView | null | undefined, heroIds: string[]): boolean {
  return !!d && (d.party ? asked(d.party).some((h) => heroIds.includes(h)) : heroIds.includes(d.hero));
}

/** Everybody who may answer: those who are awaited and those the computer went on without. */
const asked = (p: PartyQuestionView): string[] => [...p.heroes, ...(p.left_out ?? [])];

/** Whether something is still wanted from this screen: a voice already given only waits for the others. */
export function answerDue(d: DialogueView | null | undefined, heroIds: string[]): boolean {
  if (!d?.party || d.party.mode === 'any') return ownTalk(d, heroIds);
  return !d.party.dispute && asked(d.party).some((h) => heroIds.includes(h) && !d.party!.voted.includes(h));
}

/** The heroes the computer may go on without, one at a time: awaited, their phones are gone, and somebody else is left
 * to decide. */
export function mayGoWithout(p: PartyQuestionView): string[] {
  return p.mode === 'vote' && !p.dispute && p.heroes.length > 1 ? (p.offline ?? []).filter((h) => p.heroes.includes(h) && !p.voted.includes(h)) : [];
}

/** The computer goes on without one lost phone. Who it is and what then happens is said first; the question is about the
 * table of this very moment: when the phone is back, or its answer came, there is nothing to confirm any more. */
function GoWithout({ view, d, p, cmd, busy }: { view: GameView; d: DialogueView; p: PartyQuestionView; cmd: Cmd; busy?: boolean }) {
  const t = useT();
  const [ask, setAsk] = useState<string | null>(null);
  const [came, setCame] = useState<string | null>(null);
  const lost = mayGoWithout(p);
  const now = `${d.session}:${d.step}`;
  const about = (mark: string | null) => (mark?.endsWith(`@${now}`) ? mark.slice(0, -now.length - 1) : '');
  const asked = about(ask);
  const sure = lost.find((h) => h === asked);
  const waits = (h: string) => !!h && !lost.includes(h) && p.heroes.includes(h) && !p.voted.includes(h) && !p.dispute;
  const returned = waits(asked);
  // the phone came back while the computer was asked «are you sure?»: the question is over, a new loss asks anew
  useEffect(() => { if (returned) { setCame(`${asked}@${now}`); setAsk(null); } }, [returned, asked, now]);
  const back = returned ? asked : waits(about(came)) ? about(came) : null;
  const others = p.heroes.filter((h) => h !== sure && !p.voted.includes(h));
  const name = (h: string) => charName(view, h);
  return (
    <>
      {sure ? (
        <div className="party-without" role="alertdialog" aria-label={t('play.party.without', { hero: name(sure) })} data-testid="party-without-ask">
          <p>{t('play.party.without_ask', { hero: name(sure) })}</p>
          <p className="muted small">{others.length ? t('play.party.without_rest', { who: others.map(name).join(', ') }) : t('play.party.without_last')} {t('play.party.without_back')}</p>
          <div className="row">
            <button disabled={busy} onClick={() => void cmd('dialogue_skip_wait', { talk: d.session, step: Number(d.step), hero: sure })} data-testid="party-without-yes">{t('play.party.without_yes', { hero: name(sure) })}</button>
            <button className="primary" onClick={() => setAsk(null)} data-testid="party-without-no">{t('play.party.without_no')}</button>
          </div>
        </div>
      ) : lost.map((h) => (
        <div key={h} className="row party-lost" data-testid={`party-lost-${h}`}>
          <span className="grow">{t('play.party.lost', { hero: name(h) })}</span>
          <button disabled={busy} onClick={() => setAsk(`${h}@${now}`)} data-testid={`party-without-${h}`}>{t('play.party.without', { hero: name(h) })}</button>
        </div>
      ))}
      {back && <p className="muted" role="status" data-testid="party-back">{t('play.party.back', { hero: name(back) })}</p>}
      {p.heroes.length === 1 && p.offline?.includes(p.heroes[0]) && <p className="muted" role="status" data-testid="party-lost-all">{t('play.party.lost_all', { hero: name(p.heroes[0]) })}</p>}
    </>
  );
}

/** A question to the whole party. Every hero answers from the own list; a voice is chosen, confirmed and then stays.
 * `shared`: everybody looks at this screen. The list of a hero who plays from it is opened on purpose, and neither the
 * answer that is picked nor the voice that is given is ever marked or named on it. */
function PartyAnswers({ view, d, p, host, shared, cmd, busy }: { view: GameView; d: DialogueView; p: PartyQuestionView; host: boolean; shared: boolean; cmd: Cmd; busy?: boolean }) {
  const t = useT();
  const [who, setWho] = useState<string | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [shownFor, setShownFor] = useState<string | null>(null);
  const vote = p.mode === 'vote';
  const seat = p.seats.find((s) => s.hero === who && !s.vote) ?? p.seats.find((s) => !s.vote && s.hero === d.hero) ?? p.seats.find((s) => !s.vote) ?? p.seats[0];
  const names = (ids: string[]) => ids.map((h) => charName(view, h)).join(', ');
  const left = p.heroes.filter((h) => !p.voted.includes(h));
  const open = !!seat && !seat.vote && !p.dispute && !d.awaiting_check;
  const mark = seat ? `${seat.hero}:${d.step}:` : '';
  const chosen = seat && picked?.startsWith(mark) ? picked.slice(mark.length) : null;
  const covered = shared && vote && (shownFor !== mark || !!chosen);        // closed at first, and again once picked
  const send = (option: string) => void cmd('dialogue_choose', { session: d.session, step: Number(d.step), option, hero: seat!.hero });
  return (
    <div className="party-question" data-testid="party-question" data-mode={p.mode}>
      <p className="party-rule" data-testid="party-rule">{t(vote ? 'play.party.vote' : 'play.party.any')}</p>
      {p.dispute && <p className="party-dispute" role="status" data-testid="party-dispute">{t('play.party.dispute', { who: names(p.dispute) })}</p>}
      {open && p.seats.filter((s) => !s.vote).length > 1 && (
        <div className="row party-who" role="group" aria-label={t('play.party.who')}>
          {p.seats.filter((s) => !s.vote).map((s) => <button key={s.hero} aria-pressed={s.hero === seat.hero} className={s.hero === seat.hero ? 'on' : ''}
            onClick={() => setWho(s.hero)} data-testid={`party-who-${s.hero}`}>{charName(view, s.hero)}</button>)}
        </div>
      )}
      {open && p.seats.length > 1 && <p className="muted small" data-testid="party-speaks">{t('play.party.speaks', { hero: charName(view, seat.hero) })}</p>}
      {open && covered && !chosen && <>
        <p className="muted small">{t('play.party.covered')}</p>
        <button className="primary" disabled={busy} onClick={() => setShownFor(mark)} data-testid="party-uncover">{t('play.party.uncover', { hero: charName(view, seat.hero) })}</button>
      </>}
      {open && covered && chosen && <>
        <p role="status" data-testid="party-picked">{t('play.party.picked', { hero: charName(view, seat.hero) })}</p>
        <button disabled={busy} onClick={() => setPicked(null)} data-testid="party-again">{t('play.party.again')}</button>
      </>}
      {open && !covered && (
        <ol className="dialogue-options">
          {seat.options.map((o) => (
            <li key={o.id} className={o.available === false ? 'closed' : ''}>
              <button disabled={busy || o.available === false} className={chosen === o.id ? 'on' : ''} aria-pressed={vote ? chosen === o.id : undefined}
                onClick={() => (vote ? setPicked(mark + o.id) : send(o.id))} data-testid={`dlg-${o.id}`}>
                {o.text}{o.risky && <span className="pill">{t('play.dialogue.risky')}</span>}{o.secret && <span className="pill">{t('play.dialogue.secret')}</span>}
              </button>
              {o.risky && o.stat && o.available !== false && <span className="muted small dlg-check" data-testid={`dlg-check-${o.id}`}>
                {t('play.dialogue.check', { stat: t(`enum.stat.${o.stat}`), difficulty: t(`enum.difficulty.${o.difficulty ?? 'normal'}`) })}</span>}
              {o.available === false && o.reason && <span className="muted small dlg-reason" data-testid={`dlg-reason-${o.id}`}>{reasonText(t, o.reason)}</span>}
            </li>
          ))}
        </ol>
      )}
      {open && vote && (!covered || chosen) && <button className="primary party-give" disabled={busy || !chosen} onClick={() => chosen && send(chosen)} data-testid="party-give">{t(chosen ? 'play.party.give' : 'play.party.pick')}</button>}
      {vote && p.seats.filter((s) => s.vote).map((s) => (
        <p key={s.hero} className="party-given" data-testid={`party-given-${s.hero}`}>{p.seats.length > 1
          ? t('play.party.given_by', { hero: charName(view, s.hero) }) : t('play.party.given', { text: s.options.find((o) => o.id === s.vote)?.text ?? '' })}</p>
      ))}
      {vote && shared && p.voted.length > 0 && <p className="muted" role="status" data-testid="party-voted">{t('play.party.voted', { who: names(p.voted) })}</p>}
      {vote && !p.dispute && left.length > 0 && (p.voted.length > 0 || !p.seats.length) && <p className="muted" role="status" data-testid="party-wait">{t('play.party.wait', { who: names(left) })}</p>}
      {vote && !p.dispute && !!p.left_out?.length && <p className="muted" role="status" data-testid="party-left-out">{p.seats.some((s) => p.left_out!.includes(s.hero))
        ? t('play.party.left_out_you') : t('play.party.left_out', { who: names(p.left_out) })}</p>}
      {host && vote && <GoWithout view={view} d={d} p={p} cmd={cmd} busy={busy} />}
    </div>
  );
}

/** `host`: this computer keeps the game going (it may go on without a phone that is gone). `shared`: the whole table looks
 * at this screen. */
export function DialoguePanel({ view: now, logs, heroIds, gm = false, host = false, shared = false, cmd, busy }: { view: GameView; logs: LogEntry[]; heroIds: string[]; gm?: boolean; host?: boolean; shared?: boolean; cmd: Cmd; busy?: boolean }) {
  const t = useT();
  // U3: what the other side says to a risky answer is the result of the roll: it is read after the dice, not before them
  const { told: view, waiting } = useAfterDice(now, logs, ownTalk(now.world?.dialogue, heroIds));
  const talk = view.world?.dialogue;
  const d = talk && waiting ? { ...talk, awaiting_check: true } : talk;
  if (!d || (view.scene?.image?.startsWith('sp.map.') && view.pause)) return null;
  const contact = view.npcs.find((npc) => npc.id === d.npc);
  const step = Number(d.step);
  const mine = mayAnswer(d, heroIds, gm);
  const choose = (o: DialogueOptionView) => void cmd('dialogue_choose', { session: d.session, step, option: o.id });
  // U1: the server's «go on here» leads; the author's own answers keep their order below it
  const more = d.options.find((o) => o.more);
  const answers = d.options.filter((o) => !o.more);
  const open = answers.some((o) => o.available !== false);
  return (
    <section className="dialogue" data-testid="dialogue">
      <div className="muted small">{d.party ? charName(view, d.npc) : t('play.dialogue.with', { npc: charName(view, d.npc), hero: charName(view, d.hero) })}{d.private ? ` · ${t('play.dialogue.private')}` : ''}</div>
      {view.scene?.image?.startsWith('sp.map.') && <SpoonPicture view={view} audio={d.audio} speaker={d.speaker ?? undefined}
        icon={!d.audio && contact ? view.names?.[contact.ref]?.icon : null} />}
      {d.speaker && <strong>{d.speaker}</strong>}
      {d.text && <p className="narrative" data-testid="dialogue-text">{d.text}</p>}
      {d.aside && <p className="dialogue-aside" data-testid="dialogue-aside"><span>{t('play.dialogue.aside')}</span> {d.aside}</p>}
      {d.awaiting_check && <p className="muted">{t('play.dialogue.awaiting_check')}</p>}
      {d.party ? <PartyAnswers view={view} d={d} p={d.party} host={host || gm} shared={shared} cmd={cmd} busy={busy} /> : <>
      {!mine && <p className="dialogue-listen" data-testid="dialogue-listen">{t('play.dialogue.answers', { hero: charName(view, d.hero) })}</p>}
      {mine && more && !d.awaiting_check && <button className="primary dialogue-more" disabled={busy} onClick={() => choose(more)} data-testid="dlg-more">{t('play.dialogue.more')}</button>}
      <ol className="dialogue-options">
        {answers.map((o) => !mayAnswer(d, heroIds, gm, o) ? (
          <li key={o.id} className={`heard ${o.available === false ? 'closed' : ''}`} data-testid={`dlg-heard-${o.id}`}>
            {o.text}{o.risky && <span className="pill">{t('play.dialogue.risky')}</span>}{o.secret && <span className="pill">{t('play.dialogue.secret')}</span>}
            {o.done && <span className="pill ok">{t('play.dialogue.done')}</span>}
          </li>
        ) : (
          <li key={o.id} className={o.available === false ? 'closed' : ''}>
            <button disabled={busy || o.available === false || d.awaiting_check} onClick={() => choose(o)} data-testid={`dlg-${o.id}`}>
              {o.text}{o.risky && <span className="pill">{t('play.dialogue.risky')}</span>}{o.secret && <span className="pill">{t('play.dialogue.secret')}</span>}
              {o.done && <span className="pill ok">{t('play.dialogue.done')}</span>}
            </button>
            {/* §2.1: before a meaningful check — which stat and how hard; U07: why an answer is closed */}
            {o.risky && o.stat && o.available !== false && <span className="muted small dlg-check" data-testid={`dlg-check-${o.id}`}>
              {t('play.dialogue.check', { stat: t(`enum.stat.${o.stat}`), difficulty: t(`enum.difficulty.${o.difficulty ?? 'normal'}`) })}</span>}
            {o.available === false && o.reason && <span className="muted small dlg-reason" data-testid={`dlg-reason-${o.id}`}>{reasonText(t, o.reason)}</span>}
          </li>
        ))}
      </ol>
      {!d.awaiting_check && (d.later ? <p className="muted small" data-testid="dialogue-later">{t('play.dialogue.later')}</p>
        : mine && !more && !open && <p className="muted small" data-testid="dialogue-over">{t('play.dialogue.nothing_left')}</p>)}
      </>}
      {mine && !d.forced && !d.party?.voted.length && <button disabled={busy || d.awaiting_check} onClick={() => void cmd('dialogue_leave', { session: d.session })} data-testid="dlg-leave">{t('play.dialogue.leave')}</button>}
    </section>
  );
}

// ------------------------------------------------------------------ physical challenges (world.challenges)

/** Hero devices: vote as a judge (or self-confirm), or decline as the performer. GM: vote/close. */
export function ChallengesPanel({ view, heroIds, gm, cmd, busy }: { view: GameView; heroIds: string[]; gm?: boolean; cmd: Cmd; busy?: boolean }) {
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
                <button className="primary" disabled={busy} onClick={() => void cmd('challenge_vote', { challenge: c.id, verdict: true, ...(gmJudge ? {} : { judge: voter }) })} data-testid={`challenge-yes-${c.id}`}>{t('play.challenge.yes')}</button>
                <button disabled={busy} onClick={() => void cmd('challenge_vote', { challenge: c.id, verdict: false, ...(gmJudge ? {} : { judge: voter }) })} data-testid={`challenge-no-${c.id}`}>{t('play.challenge.no')}</button>
              </>}
              {!gm && heroIds.includes(c.performer) && <button disabled={busy} onClick={() => void cmd('challenge_refuse', { challenge: c.id })} data-testid={`challenge-refuse-${c.id}`}>{t('play.challenge.refuse')}</button>}
              {gm && <button disabled={busy} onClick={() => void cmd('challenge_close', { challenge: c.id })} data-testid={`challenge-close-${c.id}`}>{t('play.challenge.close')}</button>}
            </div>
          </div>
        );
      })}
    </section>
  );
}

// ------------------------------------------------------------------ quests / team / log

/** Whether an exit is open for this hero: the server's per-hero verdict when it sends one (a device controlling
 * several heroes), else the exit's single condition. */
export function exitOpenFor(e: ExitView, heroId: string): boolean {
  return e.condition_met_by?.[heroId] ?? e.condition_met;
}

/** Whether `H` may take this exit now and why not, from the server's exit fields (the server judges `travel` anyway).
 * Another hero still away: walking up alone would not let the party leave — no «approach → go» that the server then
 * refuses after the steps are spent. F20: the exit lets another hero through (the condition is judged for the hero
 * who travels): say whom to hand the turn to — a name, never the item in that hero's bag. */
export function exitAvailability(e: ExitView, H: string, combat = false): { available: boolean; reason: string | null } {
  if (combat) return { available: false, reason: 'combat_in_progress' };     // nobody leaves a fight (the engine refuses it)
  const others = (e.can_pass ?? []).filter((h) => h !== H);
  const reason = !exitOpenFor(e, H) ? (others.length ? 'exit_other_hero' : 'condition_unmet')
    : (e.party_far ?? []).some((h) => h !== H) ? 'party_not_gathered'
      : e.party_near && !e.party_near.includes(H) ? 'too_far' : null;
  return { available: reason === null, reason };
}

/** F01: whether the GM may fail the quest (the server's verdict; an older server sends none: allowed). */
export function gmFailState(q: QuestView): NonNullable<QuestView['gm_fail']> {
  return q.gm_fail ?? { allowed: true, reason: null };
}

/** F07: what a fallen hero's player reads — from the server's revive verdict when it sends one, else the old counter. */
export function deadNotice(hero: CharView, deathMode: string | undefined, t: (k: string, p?: Record<string, string | number>) => string): { text: string; revivable: boolean; reason: string | null } {
  const rv: ReviveState | null | undefined = hero.revive;
  if (rv) {
    // possible=false: never in this game (permadeath, or a solo party with nobody to help)
    if (rv.possible === false) {
      const r = rv.reason && rv.reason !== 'permadeath' && rv.reason !== 'game_over' ? tOr(t, `revive.reason.${rv.reason}`, rv.reason) : '';
      return { text: r ? t('phone.dead_no_revive', { reason: r }) : t('phone.dead'), revivable: false, reason: rv.reason };
    }
    if (rv.available) return { text: t('phone.dead_revivable', { n: rv.attempts_left }), revivable: true, reason: null };
    const why = rv.reason ? tOr(t, `revive.reason.${rv.reason}`, errorText({ code: `play.${rv.reason}`, message: rv.reason })) : '';
    return { text: rv.attempts_left > 0 && why ? t('phone.dead_revive_closed', { reason: why, n: rv.attempts_left }) : t('phone.dead'), revivable: false, reason: rv.reason };
  }
  return deathMode === 'lenient' && (hero.revive_left ?? 0) > 0
    ? { text: t('phone.dead_revivable', { n: hero.revive_left ?? 0 }), revivable: true, reason: null }
    : { text: t('phone.dead'), revivable: false, reason: null };
}

export const questName = (q: QuestView, t: (k: string) => string): string => q.name ?? q.title ?? t('play.quest.unnamed');

/** Goals that say nothing by themselves («find a way to finish»): the author's hint, when there is one, is told instead. */
const VAGUE_GOALS = new Set(['flag', 'event', 'visit']);

/** The goal of an active quest in words; empty when only the author's hint says something. */
export function goalLine(q: QuestView, t: (k: string, p?: Record<string, string | number>) => string): string {
  const g = q.goal;
  if (!g) return '';
  if (g.instruction) return g.instruction;
  if (q.hint && VAGUE_GOALS.has(g.type) && g.count <= 1) return '';
  return tOr(t, `play.goal.${g.type}`, '').replace('{target}', g.target ?? '').replace(g.count === 1 ? ' ×{count}' : '{count}', g.count === 1 ? '' : String(g.count));
}

/** S4: what is still to be done comes first; the order inside each part stays the server's. */
export function questOrder(quests: QuestView[]): QuestView[] {
  const active = (q: QuestView) => (q.status ?? 'active') === 'active';
  return [...quests.filter(active), ...quests.filter((q) => !active(q))];
}

export function QuestList({ view, me, onFail, onDeliver, canAct, busy }: {
  view: GameView; me?: string | null; onFail?: (id: string) => void; busy?: boolean;
  /** E3: hands the thing of a «deliver» goal over; `canAct` = it is this hero's turn. */
  onDeliver?: (id: string) => void; canAct?: boolean;
}) {
  const t = useT();
  // F01: failing a quest is asked once more, naming it (it may change which endings remain)
  const [confirm, setConfirm] = useState<string | null>(null);
  if (!view.quests.length) return <p className="muted" data-testid="quests-empty">{t('play.quests_empty')}</p>;
  return (
    <ul className="quests" data-testid="quests">
      {questOrder(view.quests).map((q) => {
        const { active, goal, description, hint, result, past, progress } = questLines(q, goalLine(q, t));
        return (
        <li key={q.id} className={`quest-card ${q.secret ? 'secret' : ''} quest-${q.status ?? 'active'}`} data-testid={`quest-${q.id}`}>
          <strong>{questName(q, t)}</strong>
          {q.secret && <span className="pill">{me ? t('play.quest.my_motive') : t('play.quest.secret')}</span>}
          {q.status && <span className={`pill ${q.status === 'done' ? 'ok' : q.status === 'failed' ? 'err' : ''}`}>{t(`play.quest.${q.status}`)}</span>}
          {/* `optional` only says that the rules let the party drop the quest (and it is the default of the format), never
              that the story goes on without it: only what the author marked as main is told */}
          {q.optional === false && !q.secret && <span className="pill">{t('play.quest.main')}</span>}
          {(goal || progress) && (
            <div className="muted small" data-testid={`quest-goal-${q.id}`}>
              {[goal, progress && (goal ? `${progress.done}/${progress.count}` : t('play.quest.progress', { n: progress.done, of: progress.count }))].filter(Boolean).join(' · ')}
            </div>
          )}
          {progress && (
            <div className="quest-bar" role="progressbar" aria-valuemin={0} aria-valuemax={progress.count} aria-valuenow={progress.done}>
              <i style={{ width: `${(100 * progress.done) / progress.count}%` }} />
            </div>
          )}
          {/* U08: the whole journal entry — what it is about, what to do next, what it changed */}
          {description && <p className="quest-desc" data-testid={`quest-desc-${q.id}`}>{description}</p>}
          {hint && <p className="quest-hint" data-testid={`quest-hint-${q.id}`}>{t('play.quest.hint', { hint })}</p>}
          {result && <p className="quest-result" data-testid={`quest-result-${q.id}`}>{t('play.quest.result', { text: result })}</p>}
          {past && (
            <details className="quest-past" data-testid={`quest-past-${q.id}`}>
              <summary>{t('play.quest.past')}</summary>
              <p className="quest-desc">{past}</p>
            </details>
          )}
          {onDeliver && me && q.deliver_by?.[me] && (() => {
            const d = q.deliver_by[me];
            const why = d.allowed ? (canAct ? null : 'turn') : d.reason ?? 'unknown';
            return (
              <div className="row wrap">
                <button disabled={busy || why !== null} onClick={() => onDeliver(q.id)} data-testid={`quest-deliver-${q.id}`} data-reason={why ?? ''}>{t('play.quest.deliver')}</button>
                {why && <span className="muted small">{tOr(t, `play.quest.deliver_why.${why}`, t('play.quest.deliver_why.unknown'))}</span>}
              </div>
            );
          })()}
          {/* D3/C-FTS-03: the GM may fail an active quest from the desktop (gm_quest_fail; the server decides) */}
          {onFail && active && (() => {
            const st = gmFailState(q);
            const name = questName(q, t);
            if (!st.allowed) {
              return (
                <p className="muted small quest-fail-blocked" data-testid={`quest-fail-blocked-${q.id}`}>
                  {t('gm.quest_fail_blocked', { reason: st.reason ? tOr(t, `gm.quest_fail_reason.${st.reason}`, errorText({ code: `play.${st.reason}`, message: st.reason })) : t('gm.quest_fail_reason.unknown') })}
                </p>
              );
            }
            if (confirm === q.id) {
              return (
                <div className="quest-fail-confirm row wrap" role="group" data-testid={`quest-fail-ask-${q.id}`}>
                  <span>{t(st.undecided ? 'gm.quest_fail_ask_undecided' : 'gm.quest_fail_ask', { name })}</span>
                  <button className="danger small" disabled={busy} onClick={() => { setConfirm(null); onFail(q.id); }} data-testid={`quest-fail-confirm-${q.id}`}>{t('gm.quest_fail')}</button>
                  <button className="quiet small" onClick={() => setConfirm(null)} data-testid={`quest-fail-cancel-${q.id}`}>{t('common.cancel')}</button>
                </div>
              );
            }
            return <button className="quiet small" disabled={busy} onClick={() => setConfirm(q.id)} data-testid={`quest-fail-${q.id}`}>{t('gm.quest_fail')}</button>;
          })()}
        </li>
        );
      })}
    </ul>
  );
}

export function TeamList({ view, nameOf }: { view: GameView; nameOf: NameOf }) {
  const t = useT();
  return (
    <ul className="team" data-testid="team">
      {view.heroes.map((h) => (
        <li key={h.id} className={`row ${h.id === view.turn.active ? 'active' : ''}`}>
          <span className="grow"><strong>{h.name}</strong> {h.class_id && <span className="muted">{nameOf(h.class_id).name}</span>}
            {h.by_pc && view.mode !== 'solo' && <span className="pill" data-testid={`by-pc-${h.id}`}>{t('play.by_pc')}</span>}</span>
          <span className={h.alive ? '' : 'err'}>{h.alive ? t('play.hp_value', { hp: h.hp, max: h.max_hp }) : t('play.dead')}</span>
        </li>
      ))}
    </ul>
  );
}

/** An answer that is itself somebody's words comes with its own quotes: the journal puts one pair around it, not two. */
const bare = (x: unknown): string => String(x).replace(/^«([^«»]*)»$/, '$1');

export function logLine(view: GameView, e: LogEntry, nameOf: NameOf, t: (k: string, p?: Record<string, string | number>) => string): string {
  const d = e.data;
  const who = (d.who_names as Record<string, string> | undefined) ?? {};
  const n = (id: unknown) => { const s = String(id ?? ''); const c = [...view.heroes, ...view.enemies, ...view.npcs].find((x) => x.id === s); return c?.name ?? who[s] ?? (s ? t('log.someone') : ''); };
  // P8: the name recorded when the entry happened (a taken key or an earlier scene's object is no longer in the view);
  // never a raw technical id — an unknown object is just "something"
  const obj = (id: unknown, named?: unknown) => (typeof named === 'string' && named) || view.objects.find((o) => o.id === id)?.name || t('log.something');
  const item = (id: unknown, named?: unknown) => (typeof named === 'string' && named) || nameOf(String(id ?? '')).name;
  const checkKind = (k: unknown) => { const key = `play.check_kind.${String(k)}`; const s = t(key); return s === key ? t('log.check_kind.other') : s; };
  const quest = (id: unknown) => { const q = view.quests.find((x) => x.id === id); return (typeof d.quest_name === 'string' && d.quest_name) || q?.title || q?.name || t('play.quest.unnamed'); };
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
    // B5.3: what a cleansing has really lifted is named; what ran out by itself is not news
    case 'status_ended': return d.reason === 'expired' || !d.effect ? '' : t('log.status_lifted', { who: n(d.target), effect: (typeof d.effect_name === 'string' && d.effect_name) || nameOf(String(d.effect)).name });
    case 'heal': return !Number(d.amount ?? 0) ? '' : t('log.heal', { who: n(d.target ?? d.character), n: Number(d.amount ?? 0) });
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
    case 'quest_started': return t('log.quest_started', { name: String(d.name ?? quest(d.quest)) });
    // a take already names what was taken (`told`); a gain from a trigger, a dialogue or an opened find is told here
    // S4: a quest's reward says what it was given for
    case 'item_gained': return d.told ? '' : typeof d.quest_name === 'string' && d.quest_name
      ? t('log.item_gained_quest', { hero: n(d.hero), item: item(d.item, d.item_name), quest: d.quest_name })
      : t('log.item_gained', { hero: n(d.hero), item: item(d.item, d.item_name) });
    case 'quest_done': return t('log.quest_done', { name: quest(d.quest) });
    case 'trap_triggered': return t('log.trap_triggered', { hero: n(d.hero) });
    case 'transition_proposed': return t('log.transition_proposed', { hero: n(d.by) });
    case 'started': return t('log.started');
    case 'combat_started': return t('log.combat_started');
    case 'trap_found': return t('log.trap_found', { hero: n(d.hero) });
    case 'area_revealed': return t('log.area_revealed');
    case 'revived': return t('log.revived', { who: n(d.target) });
    case 'revive_failed': return t('log.revive_failed', { who: n(d.target) });
    // F03 / F01: what the server refused, for the GM's journal
    case 'world_refused': {
      const r = String(d.reason ?? '');
      if (r.startsWith('missing_item:')) return t('log.world_refused_missing_item', { item: item(r.slice('missing_item:'.length), d.item_name) });
      return r ? t('log.world_refused', { reason: errorText({ code: `play.${r}`, message: r }) }) : '';
    }
    case 'quest_fail_refused': return t('log.quest_fail_refused', { name: quest(d.quest),
      reason: tOr(t, `gm.quest_fail_reason.${String(d.reason ?? 'unknown')}`, t('gm.quest_fail_reason.unknown')) });
    // F08: an enemy nobody can reach any more leaves the fight; a fight with only such enemies ends
    case 'enemy_out_of_reach': return t('log.enemy_out_of_reach', { name: typeof d.name === 'string' && d.name ? d.name : n(d.enemy) });
    case 'combat_ended': return t(d.reason === 'out_of_reach' ? 'log.combat_ended_out_of_reach' : 'log.combat_ended');
    case 'item_delivered': return t('log.item_delivered', { hero: n(d.hero), item: item(d.item, d.item_name) });
    // F03: an item handed over (remove_item) — the inverse of item_gained
    case 'item_removed': {
      const count = Number(d.count ?? 1);
      return t('log.item_removed', { hero: n(d.hero ?? d.actor ?? d.character), item: `${item(d.item, d.item_name)}${count > 1 ? ` ×${count}` : ''}` });
    }
    // the last step is told by «done», which always follows it
    case 'quest_progress': return Number(d.progress ?? 0) >= Number(d.count ?? 0) ? '' : t('log.quest_progress', { name: quest(d.quest), n: Number(d.progress ?? 0), of: Number(d.count ?? 0) });
    case 'quest_failed': return t('log.quest_failed', { name: quest(d.quest) });
    // S4: `given` things went into that hero's bag (their own journal names them); no things — nothing to announce
    case 'quest_rewarded': return typeof d.given !== 'number' || (d.given > 0 && !d.hero) ? t('log.quest_rewarded', { name: quest(d.quest) })
      : d.given > 0 ? t('log.quest_rewarded_to', { name: quest(d.quest), hero: n(d.hero) }) : '';
    case 'dialogue_started': return t('log.dialogue_started', { hero: n(d.hero), npc: typeof d.npc_name === 'string' && d.npc_name ? d.npc_name : n(d.npc) });
    // an answer that only closed the window is not a decision
    case 'dialogue_choice': return d.exit ? '' : d.party && d.text ? t(`log.party_${String(d.party)}`, { hero: n(d.hero), text: bare(d.text) }) : d.text ? t('log.dialogue_said', { hero: n(d.hero), text: bare(d.text) }) : t('log.dialogue_choice', { hero: n(d.hero) });
    case 'spar_started': return t(d.foe ? 'log.spar_started_foe' : 'log.spar_started', { who: (d.heroes as unknown[] ?? []).map(n).join(', '), foe: n(d.foe) });
    case 'spar_down': return t('log.spar_down', { who: n(d.who) });
    case 'spar_over': return d.winner ? t('log.spar_over', { who: n(d.winner) }) : t(d.idle ? 'log.spar_idle' : 'log.spar_draw');
    case 'dialogue_dispute': return t('log.dialogue_dispute', { who: (d.heroes as unknown[] ?? []).map(n).join(', ') });
    case 'dialogue_wait_skipped': return t('log.dialogue_wait_skipped', { who: (d.skipped as unknown[] ?? []).map(n).join(', ') });
    case 'dialogue_ended': return d.later ? t('log.dialogue_ended_later') : '';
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
