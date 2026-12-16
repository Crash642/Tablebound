/**
 * Building blocks shared by the play screens (solo PC, GM desktop, phone). Each one renders a part of
 * a role view and offers only commands the engine has; the server decides legality and the answer
 * (accepted / refused with a reason) is shown as is. Nothing here computes game outcomes.
 */
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { errorText, useT } from '../i18n';
import { cellAt } from './Board';
import { DefIcon } from './Icon';
import type { DefInfo } from './names';
import type { CharView, GameView, LogEntry, MeView, ObjView } from './types';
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
      {view.outcome && <strong className={`pill ${view.outcome === 'victory' ? 'ok' : 'err'}`} data-testid="outcome">{t(`play.outcome.${view.outcome}`)}</strong>}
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
            {STAT_KEYS.map((k) => (
              <div key={k} className="g-stat">
                <dt>{t(`stat.${k}`)}</dt>
                <dd>{full.effective_stats[k] ?? full.base_stats[k] ?? '—'}{full.base_stats[k] !== undefined && full.effective_stats[k] !== full.base_stats[k] && <small className="muted"> ({full.base_stats[k]})</small>}</dd>
              </div>
            ))}
          </dl>
          <div className="muted">{t('play.defense', { n: full.defense })} · {t('play.movement', { n: full.movement })}</div>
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
const USABLE = new Set(['consumable']);
const EQUIPPABLE = new Set(['weapon', 'gear']);

export function Inventory({ me, nameOf, cmd, canAct, big, target }: { me: MeView; nameOf: NameOf; cmd: Cmd; canAct: boolean; big?: boolean; target?: string | null }) {
  const t = useT();
  const counts = useMemo(() => {
    const m = new Map<string, number>();
    me.inventory.forEach((i) => m.set(i, (m.get(i) ?? 0) + 1));
    return [...m.entries()];
  }, [me.inventory]);
  return (
    <section className={`inventory ${big ? 'big' : ''}`} data-testid="inventory" aria-label={t('play.inventory')}>
      <h4>{t('play.equipped')}</h4>
      <ul className="equip-list">
        {SLOTS.map((s) => {
          const it = me.equipped?.[s];
          return (
            <li key={s} className="row">
              <span className="muted slot">{t(`play.slot.${s}`)}</span>
              <span className="grow">{it ? nameOf(it).name : '—'}</span>
              {it && <button disabled={!canAct} onClick={() => void cmd('unequip', { hero: me.id, slot: s })} data-testid={`unequip-${s}`}>{t('play.unequip')}</button>}
            </li>
          );
        })}
      </ul>
      <h4>{t('play.inventory')}</h4>
      {counts.length === 0 && <p className="muted">{t('play.inventory_empty')}</p>}
      <ul className="g-items">
        {counts.map(([id, n]) => {
          const d = nameOf(id);
          const known = !!d.kind;
          const usable = !known || USABLE.has(d.kind!);
          const equippable = !known || EQUIPPABLE.has(d.kind!);
          return (
            <li key={id} className="g-item" data-testid={`item-${id}`}>
              <DefIcon name={d.name} icon={d.icon} />
              <div className="grow">
                <strong>{d.name}</strong>{n > 1 && <span className="muted"> ×{n}</span>}
                {d.description && <div className="muted small clamp">{d.description}</div>}
              </div>
              {usable && <button disabled={!canAct} onClick={() => void cmd('use_item', { hero: me.id, item: id, ...(target ? { target } : {}) })} data-testid="item-use">{t('play.use')}</button>}
              {equippable && <button disabled={!canAct} onClick={() => void cmd('equip', { hero: me.id, item: id })} data-testid="item-equip">{t('play.equip')}</button>}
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
  return (
    <section className="abilities" data-testid="abilities">
      <h4>{t('play.abilities')}</h4>
      <ul>
        {me.abilities.map((a) => {
          const cd = me.cooldowns[a] ?? 0;
          return (
            <li key={a} className="row">
              <span className="grow">{nameOf(a).name}</span>
              {cd > 0 && <span className="pill">{t('play.cooldown', { n: cd })}</span>}
              <button disabled={!canAct || cd > 0} onClick={() => void cmd('use_ability', { hero: me.id, ability: a, ...(target ? { target } : {}) })}
                data-testid={`ability-${a}`}>{target ? t('play.use_on_target') : t('play.use')}</button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// ------------------------------------------------------------------ actions for the selected cell

const OBJ_ACTIONS: Record<string, string[]> = {
  door: ['open', 'close', 'unlock', 'pick_lock', 'force'],
  container: ['open', 'search', 'pick_lock', 'force', 'disarm'],
  trap: ['disarm', 'search'],
  mechanism: ['use', 'pull'],
  story_object: ['read', 'use'],
  transition: ['travel'],
  obstacle: ['force', 'search'],
  environment: ['search', 'use'],
  key: [],
};

/** Fallback only for views without the engine's per-object list (GM view, solo with several heroes). */
function guessActions(o: ObjView): string[] {
  let list = OBJ_ACTIONS[o.subtype ?? ''] ?? ['use', 'search'];
  if (o.subtype === 'door') list = o.state === 'open' ? ['close'] : list.filter((a) => a !== 'close');
  if (o.subtype === 'container' && o.state === 'open') list = [];
  return list;
}

/**
 * What the acting hero can try on the selected cell: move (when the cell is a legal destination),
 * object interactions, take, attack/ability on an enemy, talk to an NPC, revive a fallen ally.
 * Candidate actions come from the object kind/state (or the server's own list when it sends one);
 * the engine refuses anything not possible and the reason is shown.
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
  const actButtons = (o: ObjView) => {
    // the engine's list is judged for view.viewer only; for another acting hero never reuse its availability
    if (!o.actions || (view.viewer && view.viewer !== H)) return guessActions(o).map((a) => btn(`${a}-${o.id}`, t(`play.act.${a}`), 'interact', { hero: H, object: o.id, action: a }));
    // the engine's own list: actions that do not exist in this state are hidden, the rest show why they are closed
    return o.actions.filter((a) => a.reason !== 'not_available').map((a) => {
      const hint = [a.kind === 'check' && a.stat ? `${t(`stat.${a.stat}`)}${a.difficulty != null ? ` ${a.difficulty}` : ''}` : '',
        a.needs_key ? t('play.act_needs_key') : ''].filter(Boolean).join(' · ');
      const why = a.available ? '' : errorText({ code: `play.${a.reason}`, message: a.reason ?? '' });
      return (
        <button key={`${a.action}-${o.id}`} disabled={!canAct || !a.available} title={why || undefined}
          onClick={() => void cmd('interact', { hero: H, object: o.id, action: a.action })} data-testid={`act-${a.action}-${o.id}`} data-reason={a.reason ?? ''}>
          {tOr(t, `play.act.${a.action}`, a.action)}{hint && <span className="muted small"> ({hint})</span>}
        </button>
      );
    });
  };
  const exits = (view.exits ?? []).filter((e) => e.x === cell.x && e.y === cell.y);
  for (const e of exits) {
    items.push(
      <div key={`exit-${e.transition}`} className="act-group" data-testid={`exit-${e.transition}`}>
        <div><strong>{t('play.exit')}</strong> <span className="muted">{e.to_scene_name ?? t('play.exit_unknown')}{e.condition_met ? '' : ` · ${t('play.exit_closed')}`}</span></div>
        <div className="act-buttons">{btn(`travel-${e.transition}`, t('play.act.travel'), 'travel', { hero: H, transition: e.transition }, e.condition_met)}</div>
      </div>,
    );
  }
  for (const o of objs) {
    items.push(
      <div key={o.id} className="act-group" data-testid={`obj-${o.id}`}>
        <div><strong>{o.name}</strong> <span className="muted">{o.subtype ? t(`play.subtype.${o.subtype}`) : t('play.loose_item')}{o.state !== 'default' ? ` · ${t(`play.state.${o.state}`)}` : ''}</span></div>
        {o.contents && o.contents.length > 0 && <div className="muted small">{t('play.contents', { items: o.contents.map((c) => nameOf(c).name).join(', ') })}</div>}
        <div className="act-buttons">
          {actButtons(o)}
          {(o.kind === 'loose' || o.subtype === 'container' || o.subtype === 'key' || o.subtype === 'story_object') && !o.looted
            && btn(`take-${o.id}`, t('play.act.take'), 'take_item', { hero: H, object: o.id })}
        </div>
      </div>,
    );
  }
  for (const c of chars) {
    if (c.id === H) continue;
    if (c.side === 'enemy' && c.alive) {
      items.push(
        <div key={c.id} className="act-group" data-testid={`enemy-${c.id}`}>
          <div><strong>{c.name}</strong> <span className="muted">{t('play.hp_value', { hp: c.hp, max: c.max_hp })}</span></div>
          <div className="act-buttons">
            {btn(`attack-${c.id}`, t('play.act.attack'), 'attack', { hero: H, target: c.id }, true)}
            {btn(`unarmed-${c.id}`, t('play.act.unarmed'), 'attack', { hero: H, target: c.id, unarmed: true })}
          </div>
        </div>,
      );
    } else if (c.side === 'npc' && c.alive) {
      items.push(
        <div key={c.id} className="act-group" data-testid={`npc-${c.id}`}>
          <strong>{c.name}</strong>
          <div className="act-buttons">{btn(`talk-${c.id}`, t('play.act.talk'), 'dialogue_start', { hero: H, npc: c.id })}</div>
        </div>,
      );
    } else if (c.side === 'hero' && !c.alive && view.death_mode === 'lenient') {
      items.push(
        <div key={c.id} className="act-group">
          <strong>{c.name}</strong>
          <div className="act-buttons">{btn(`revive-${c.id}`, t('play.act.revive'), 'revive', { hero: H, target: c.id })}</div>
        </div>,
      );
    } else {
      items.push(<div key={c.id} className="act-group"><strong>{c.name}</strong> <span className="muted">{t('play.hp_value', { hp: c.hp, max: c.max_hp })}</span></div>);
    }
  }
  return (
    <section className="cell-actions" data-testid="cell-actions">
      <h4>{t('play.cell', { x: cell.x + 1, y: cell.y + 1 })}</h4>
      {items.length ? items : <p className="muted">{t('play.nothing_here')}</p>}
    </section>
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

export function PausePanel({ view, heroIds, gm, cmd, logs, host }: { view: GameView; heroIds: string[]; gm?: boolean; cmd: Cmd; logs: LogEntry[]; host?: boolean }) {
  const t = useT();
  const p = view.pause;
  if (!p) return null;
  const text = p.text || view.world?.narrative?.text || (p.data?.text as string | undefined) || lastNarration(logs);
  const mine = gm ? p.awaiting.includes('gm') : heroIds.filter((h) => p.awaiting.includes(h));
  const canAck = gm ? p.awaiting.includes('gm') : (mine as string[]).length > 0;
  const ack = (accept: boolean) => {
    if (gm) void cmd('ack', { accept });
    else for (const h of mine as string[]) void cmd('ack', { hero: h, accept });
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
          <strong>{q.name ?? q.title ?? q.id}</strong>
          {q.secret && <span className="pill">{me ? t('play.quest.my_motive') : t('play.quest.secret')}</span>}
          {q.status && <span className={`pill ${q.status === 'done' ? 'ok' : q.status === 'failed' ? 'err' : ''}`}>{t(`play.quest.${q.status}`)}</span>}
          {typeof q.count === 'number' && Array.isArray(q.progress) && <span className="muted"> {q.progress.length}/{q.count}</span>}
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
  const n = (id: unknown) => charName(view, String(id ?? ''));
  const obj = (id: unknown) => view.objects.find((o) => o.id === id)?.name ?? String(id ?? '');
  switch (e.kind) {
    case 'moved': return t('log.moved', { hero: n(d.hero) });
    case 'check': return t('log.check', { actor: n(d.actor), kind: String(d.kind), total: Number(d.total), target: Number(d.target), faces: (d.faces as number[] ?? []).join('+'), result: t(d.success ? 'log.success' : 'log.fail') });
    case 'check_pending': return t('log.check_pending', { hero: n(d.hero), dice: String(d.dice) });
    case 'attack': return t('log.attack', { a: n(d.attacker), b: n(d.target) });
    case 'damage': return t('log.damage', { who: n(d.target ?? d.character), n: Number(d.amount ?? d.damage ?? 0) });
    case 'heal': return t('log.heal', { who: n(d.target ?? d.character), n: Number(d.amount ?? 0) });
    case 'death': return t('log.death', { who: n(d.character ?? d.target) });
    case 'item_taken': return t('log.item_taken', { hero: n(d.hero), obj: obj(d.object) });
    case 'item_used': return t('log.item_used', { hero: n(d.hero), item: nameOf(String(d.item)).name });
    case 'equipped': return t('log.equipped', { hero: n(d.hero), item: nameOf(String(d.item)).name });
    case 'unequipped': return t('log.unequipped', { hero: n(d.hero), item: nameOf(String(d.item)).name });
    case 'interacted': return t('log.interacted', { hero: n(d.hero), obj: obj(d.object), action: t(`play.act.${d.action}`) });
    case 'interact_failed': return t('log.interact_failed', { hero: n(d.hero), obj: obj(d.object), action: t(`play.act.${d.action}`) });
    case 'turn_started': return t('log.turn_started', { who: n(d.character) });
    case 'end_turn': return t('log.end_turn', { who: n(d.hero ?? d.enemy) });
    case 'round_started': return t('log.round_started', { n: Number(d.round) });
    case 'scene_entered': return t('log.scene_entered', { name: String(d.name ?? d.scene) });
    case 'enemy_spotted': return t('log.enemy_spotted', { name: String(d.name ?? n(d.enemy)) });
    case 'enemy_control': return t('log.enemy_control', { mode: t(`play.enemy.${d.mode}`) });
    case 'outcome': return t(`play.outcome.${d.outcome}`);
    case 'quest_started': return t('log.quest_started', { name: String(d.name ?? d.quest) });
    case 'quest_done': return t('log.quest_done', { name: String(d.quest) });
    case 'trap_triggered': return t('log.trap_triggered', { hero: n(d.hero) });
    case 'transition_proposed': return t('log.transition_proposed', { hero: n(d.by) });
    case 'started': return t('log.started');
    default: return `${e.kind}`;
  }
}

export function LogList({ view, logs, nameOf }: { view: GameView; logs: LogEntry[]; nameOf: NameOf }) {
  const t = useT();
  const shown = logs.slice(-60).reverse();
  return (
    <ol className="g-log" data-testid="log" aria-live="polite">
      {shown.length === 0 && <li className="muted">{t('play.log_empty')}</li>}
      {shown.map((e) => <li key={`${e.seq}-${e.kind}`} data-kind={e.kind}>{logLine(view, e, nameOf, t)}</li>)}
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
