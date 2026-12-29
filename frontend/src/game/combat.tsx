/**
 * D2 «Бой — отдельный режим» (shared/DECISIONS, START §4): portrait cards of the enemies this player SEES in the
 * current scene, in one strip of one combat screen (two enemies → two cards, one falls → one card; no tab per enemy).
 * A card shows whose turn it is, the selected target, health and states, and whether this hero can attack it now and
 * why not — every verdict comes from the server's `actions_by_hero` (nothing judged here). Tapping a card selects the
 * enemy's cell: the attack, the approach and every other allowed action stay the ordinary cell actions below.
 *
 * Experimental, off by default and reversible (a UX hypothesis of the prototype, not a rule): keep the chosen target
 * between turns and preselect the only reachable one. It only SELECTS (never attacks), says so in words, and lets go of
 * a target that died, vanished from sight or went out of reach: then the player is asked to choose, nobody is chosen for
 * them (U8). A held enemy is selected where it stands NOW — it may have moved since the last turn.
 */
import { useEffect, useMemo, useState } from 'react';
import { errorText, useT } from '../i18n';
import { mediaObjectUrl } from './api';
import { HeroPicture, IconSvg } from './Icon';
import { charGlyph } from './icons';
import { charName, Statuses, type NameOf } from './panels';
import type { CharAction, CharView, GameView } from './types';

type Cell = { x: number; y: number } | null;
export const HOLD_KEY = 'tb.exp.hold_target';
const TARGET = new Map<string, string>();
const DONE = new Map<string, string>();

export function readHold(): boolean {
  try { return localStorage.getItem(HOLD_KEY) === '1'; } catch { return false; }
}

/** The enemies of the current scene this client sees (the view never carries hidden ones), alive, with a cell. */
export function visibleEnemies(view: GameView): CharView[] {
  return view.enemies.filter((e) => e.alive && !e.hidden && e.pos.scene === view.scene?.id && e.pos.x != null && e.pos.y != null);
}

/** The hero this one fights in a training bout, if it is in the ring against a companion. */
export function rivalOf(view: GameView, heroId: string | null | undefined): string | null {
  const two = view.world?.spar?.fighters ?? [];
  return heroId && two.includes(heroId) ? two.find((h) => h !== heroId) ?? null : null;
}

/** Everybody `heroId` may strike here: the enemies it sees and, in a training bout, its rival. */
export function foesOf(view: GameView, heroId: string | null | undefined): CharView[] {
  const rival = rivalOf(view, heroId);
  return [...visibleEnemies(view), ...view.heroes.filter((h) => h.id === rival && h.alive && h.pos.x != null && h.pos.y != null)];
}

/** The attack entries the server offers this hero against `enemyId` (attack, unarmed), best first. */
export function attackOf(view: GameView, heroId: string | null | undefined, enemyId: string): CharAction | null {
  if (!heroId) return null;
  const list = (view.actions_by_hero?.[heroId]?.characters[enemyId] ?? []).filter((a) => a.type === 'attack' || a.type === 'unarmed');
  return list.find((a) => a.available) ?? list.find((a) => a.approach) ?? list[0] ?? null;
}

export type HoldNote = 'held' | 'single' | 'lost' | null;

/** Pure: what the experimental hold should select at the start of this hero's turn (null = nothing, keep as is). */
export function holdPick(view: GameView, heroId: string, lastTarget: string | null): { id: string; note: Exclude<HoldNote, null> } | { id: null; note: 'lost' | null } {
  const foes = foesOf(view, heroId);
  const usable = (id: string) => { const a = attackOf(view, heroId, id); return !!a && (a.available || !!a.approach); };
  if (lastTarget) {
    if (foes.some((e) => e.id === lastTarget) && usable(lastTarget)) return { id: lastTarget, note: 'held' };
    // the remembered target died, left the sight or the reach: say so and wait for a choice, even with one enemy left
    return { id: null, note: 'lost' };
  }
  const single = foes.filter((e) => usable(e.id));
  return single.length === 1 ? { id: single[0].id, note: 'single' } : { id: null, note: null };
}

/** The enemy's attached picture (an uploaded file or a pack id the server confirmed), else its family's glyph. */
function Portrait({ icon, glyph, look }: { icon: string | null | undefined; glyph: ReturnType<typeof charGlyph>; look?: string | null }) {
  const [src, setSrc] = useState<{ id: string; url: string | null } | null>(null);
  useEffect(() => {
    if (!icon) return;
    let live = true;
    void mediaObjectUrl(icon).then((url) => live && setSrc({ id: icon, url }));
    return () => { live = false; };
  }, [icon]);
  const url = icon && src?.id === icon ? src.url : null;
  if (url) return <img src={url} alt="" data-testid="combat-card-img" />;
  const own = glyph ? <IconSvg name={glyph} size={40} bg="#5b231c" /> : null;
  return <HeroPicture look={look} face>{own}</HeroPicture>;
}

export function CombatCards({ view, heroId, myTurn, sel, setSel, nameOf }: {
  view: GameView; heroId: string | null; myTurn: boolean; sel: Cell; setSel: (c: Cell) => void; nameOf: NameOf;
}) {
  const t = useT();
  const foes = useMemo(() => foesOf(view, heroId), [view, heroId]);
  const spar = !!view.world?.spar;
  const [hold, setHold] = useState(readHold);
  const [note, setNote] = useState<HoldNote>(null);
  // the remembered target and the last turn the hold acted on live per playthrough + hero, outside the component: the
  // cards unmount while a pause or a result needs the dock, and a turn may follow the last one without a gap
  const memKey = `${view.id}:${heroId ?? ''}`;
  const selected = sel ? foes.find((e) => e.pos.x === sel.x && e.pos.y === sel.y) ?? null : null;
  useEffect(() => { if (selected) TARGET.set(memKey, selected.id); }, [selected, memKey]);
  // the hold acts once per own turn (round + hero, before the hero acted), never while the player is choosing
  const turnKey = myTurn && heroId && !view.turn.acted ? `${heroId}:${view.round}` : null;
  useEffect(() => {
    if (!turnKey || DONE.get(memKey) === turnKey) return;
    DONE.set(memKey, turnKey);
    if (!hold || !heroId || sel) { setNote(null); return; }
    const pick = holdPick(view, heroId, TARGET.get(memKey) ?? null);
    setNote(pick.note);
    if (pick.id) {
      const e = foes.find((f) => f.id === pick.id)!;
      setSel({ x: e.pos.x!, y: e.pos.y! });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [turnKey, hold]);
  if (!view.combat || view.outcome || foes.length === 0) return null;
  const toggleHold = () => {
    const v = !hold;
    setHold(v);
    setNote(null);
    try { localStorage.setItem(HOLD_KEY, v ? '1' : '0'); } catch { /* private mode: the choice lasts this page */ }
  };
  return (
    <section className="cb" data-testid="combat-cards" aria-label={t(spar ? 'spar.title' : 'play.combat')} data-count={foes.length}>
      <div className="cb-head">
        <strong>{t(spar ? 'spar.title' : 'play.combat')}</strong>
        <span className="muted small">{t(spar ? 'spar.rule' : foes.length === 1 ? 'combat.pick_one' : 'combat.pick', { n: foes.length })}</span>
      </div>
      <ul className="cb-cards">
        {foes.map((e) => {
          const a = attackOf(view, heroId, e.id);
          const isSel = selected?.id === e.id;
          const turn = view.turn.active === e.id;
          const pct = e.max_hp > 0 ? Math.max(0, Math.min(100, (100 * e.hp) / e.max_hp)) : 0;
          const glyph = charGlyph({ side: e.side, ref: e.ref, class_id: e.class_id });
          const state = !heroId ? 'none' : !a ? 'none' : a.available ? 'ok' : a.approach ? 'approach' : 'blocked';
          const reason = !a || a.available ? null : a.approach ? t('combat.approach') : errorText({ code: `play.${a.reason}`, message: a.reason ?? '' });
          return (
            <li key={e.id}>
              <button type="button" className={`cb-card${isSel ? ' sel' : ''}${turn ? ' turn' : ''}`} aria-pressed={isSel}
                onClick={() => setSel(isSel ? null : { x: e.pos.x!, y: e.pos.y! })}
                data-testid={`combat-card-${e.id}`} data-selected={isSel ? '1' : '0'} data-turn={turn ? '1' : '0'} data-attack={state}>
                <span className="cb-pic" aria-hidden="true"><Portrait icon={view.names?.[e.ref]?.icon} glyph={glyph} look={e.look} /></span>
                {turn && <span className="cb-turn">{t('combat.acting')}</span>}
                {isSel && <span className="cb-target">{t('combat.target')}</span>}
                <span className="cb-name">{charName(view, e.id)}</span>
                <span className="cb-hp" aria-label={t('play.hp_value', { hp: e.hp, max: e.max_hp })}>
                  <span className="cb-hp-bar"><span style={{ width: `${pct}%` }} /></span>
                  <span className="cb-hp-num">{e.hp}/{e.max_hp}</span>
                </span>
                {e.statuses.length > 0 && <Statuses list={e.statuses} nameOf={nameOf} />}
                <span className={`cb-avail cb-${state}`} data-testid={`combat-reason-${e.id}`}>
                  {state === 'ok' ? t('combat.can_attack') : reason ?? ''}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      <div className="cb-foot">
        <label className="cb-hold">
          <input type="checkbox" checked={hold} onChange={toggleHold} data-testid="combat-hold" />
          <span>{t('combat.hold')}</span>
        </label>
        {hold && note && <span className={`cb-note cb-note-${note}`} data-testid="combat-hold-note" data-note={note}>{t(`combat.note.${note}`)}</span>}
        {!myTurn && <span className="muted small">{t('combat.wait')}</span>}
      </div>
    </section>
  );
}
