/**
 * «Свойства»: the kind's mechanics as property cards. Required properties are present from the start and say why;
 * every other APPLICABLE property is added one by one with «+ Добавить свойство» (a list of only the properties
 * this kind supports, each with one line of what it does) and can be removed again. Every property is a real
 * field of the rules v2 contract (backend/app/game/catalog.py) — nothing here invents a mechanic.
 */
import { useState, type ReactNode } from 'react';
import type { Kind } from '../../api/types';
import { STATS } from '../../api/types';
import { useT } from '../../i18n';
import {
  AttackEditor, BehaviourEditor, BodyEditor, CheckEditor, DialogueEditor, EnumSelect, MembersEditor, NumberField,
  ObjectiveEditor, OpsEditor, QueryEditor, RefList, RefSelect, Stats, StrList, useRowKeys,
} from '../forms/fields';
import { deepEqual, getPath, setPath, type Rec } from './model';

type T = ReturnType<typeof useT>;
type On = (v: unknown) => void;

export interface Prop {
  /** label `d4.prop.<id>`, explanation `d4.prop.<id>.what` */
  id: string;
  path: string;
  required?: boolean;
  /** the value that means «not added» (written back when the author removes the property) */
  absent: unknown;
  /** the value of a freshly added property */
  initial: (t: T, d: Rec) => unknown;
  render: (v: unknown, on: On, d: Rec, setDef: (d: Rec) => void) => ReactNode;
  when?: (d: Rec) => boolean;
}

const ITEM_KINDS: Kind[] = ['weapon', 'gear', 'consumable', 'tool', 'item', 'world_object'];
const attack = (t: T) => ({ name: t('ws.attack_default'), stat: 'strength', range: 1, damage: 2, accuracy: 0, on_hit: [] });
const num = (min: number, max: number, step?: number) => (v: unknown, on: On) =>
  <NumberField value={v as number} min={min} max={max} step={step} onChange={on} testId="prop-number" />;
const check = (v: unknown, on: On) => <CheckEditor value={v} optional={false} onChange={on} />;
const ops = (v: unknown, on: On) => <OpsEditor value={v} onChange={on} testId="prop-ops" />;
const text = (max: number, multiline?: boolean) => (v: unknown, on: On) => (multiline
  ? <textarea value={String(v ?? '')} maxLength={max} onChange={(e) => on(e.target.value)} data-testid="prop-text" />
  : <input value={String(v ?? '')} maxLength={max} onChange={(e) => on(e.target.value)} data-testid="prop-text" />);
const yes = () => <OnText />;
const STAT_CHECK = { stat: 'dexterity', difficulty: 'normal', tool_group: null, tool_required: false };
const effMode = (d: Rec) => String(getPath(d, 'effect.mode') ?? 'instant');

const P: Partial<Record<Kind, Prop[]>> = {
  class: [
    { id: 'class_stats', path: 'stat_mods', absent: {}, initial: () => ({ strength: 1 }), render: (v, on) => <Stats value={v} min={-5} max={5} onChange={on} /> },
    { id: 'hp_bonus', path: 'hp_bonus', absent: 0, initial: () => 2, render: num(-5, 10) },
    { id: 'free_points', path: 'free_points', absent: 0, initial: () => 1, render: num(0, 2) },
    { id: 'weapon_categories', path: 'weapon_categories', absent: ['melee', 'ranged', 'magic'], initial: () => ['melee'],
      render: (v, on) => <EnumChecks list="weapon_category" value={v} onChange={on} /> },
  ],
  hero_template: [
    { id: 'base_stats', path: 'base_stats', required: true, absent: null, initial: () => Object.fromEntries(STATS.map((s) => [s, 1])),
      render: (v, on) => <Stats value={v} all min={-3} max={20} onChange={on} /> },
  ],
  npc: [
    { id: 'npc_body', path: 'body', absent: null, initial: () => ({ stats: Object.fromEntries(STATS.map((s) => [s, 1])), hp: null, attacks: [], abilities: [] }),
      render: (v, on) => <BodyEditor value={v} optional={false} onChange={on} /> },
  ],
  enemy: [
    { id: 'enemy_stats', path: 'body.stats', required: true, absent: null, initial: () => Object.fromEntries(STATS.map((s) => [s, 1])),
      render: (v, on) => <Stats value={v} all min={-3} max={20} onChange={on} /> },
    { id: 'enemy_attacks', path: 'body.attacks', required: true, absent: [], initial: (t) => [attack(t)],
      render: (v, on) => <AttackList value={v} onChange={on} /> },
    { id: 'behaviour', path: 'behaviour', required: true, absent: null, initial: () => ({ profile: 'aggressive', weights: { attack: 1, advance: 1 } }),
      render: (v, on) => <BehaviourEditor value={v} onChange={on} /> },
    { id: 'enemy_hp', path: 'body.hp', absent: null, initial: () => 10, render: num(1, 200) },
  ],
  weapon: [
    { id: 'weapon_attack', path: 'attack', required: true, absent: null, initial: attack, render: (v, on) => <AttackEditor value={v} optional={false} onChange={on} testId="f-attack" /> },
    { id: 'two_handed', path: 'two_handed', absent: false, initial: () => true, render: yes },
    { id: 'weapon_movement', path: 'movement_mod', absent: 0, initial: () => -1, render: num(-3, 0) },
  ],
  gear: [
    { id: 'defense', path: 'defense', absent: 0, initial: () => 1, render: num(-3, 6) },
    { id: 'gear_stats', path: 'stat_mods', absent: {}, initial: () => ({ strength: 1 }), render: (v, on) => <Stats value={v} min={-5} max={5} onChange={on} /> },
    { id: 'gear_movement', path: 'movement_mod', absent: 0, initial: () => -1, render: num(-3, 2) },
    { id: 'resist', path: 'resist', absent: [], initial: () => ['poison'], render: (v, on) => <StrList value={v} onChange={on} max={16} /> },
  ],
  consumable: [
    { id: 'use_ops', path: 'ops', required: true, absent: [], initial: () => [{ op: 'heal', amount: 3, target: 'self' }], render: ops },
    { id: 'use_range', path: 'range', absent: 0, initial: () => 1, render: num(0, 8) },
    { id: 'use_attack', path: 'attack', absent: null, initial: attack, render: (v, on) => <AttackEditor value={v} optional={false} onChange={on} /> },
    { id: 'risk_check', path: 'risk_check', absent: null, initial: () => STAT_CHECK, render: check },
    { id: 'risk_ops', path: 'risk', absent: [], initial: () => [{ op: 'damage', amount: 2, target: 'self' }], render: ops, when: (d) => !!d.risk_check },
  ],
  tool: [
    { id: 'tool_bonus', path: 'bonus', required: true, absent: 1, initial: () => 1, render: num(0, 3) },
    { id: 'consumed', path: 'consumed_on_use', absent: false, initial: () => true, render: yes },
  ],
  item: [
    { id: 'material', path: 'material', absent: '', initial: () => '', render: text(40) },
  ],
  world_object: [
    { id: 'fill_group', path: 'fill_group', absent: null, initial: () => null, when: (d) => d.subtype === 'container',
      render: (v, on) => <RefSelect kinds={['group']} purpose="fill" value={v} onChange={on} testId="prop-fill-group" /> },
    { id: 'fill_count', path: 'fill_count', absent: 0, initial: () => 2, render: num(0, 10), when: (d) => d.subtype === 'container' },
    { id: 'trap_ops', path: 'trap', required: true, absent: [], initial: () => [{ op: 'damage', amount: 3, target: 'self' }], render: ops, when: (d) => d.subtype === 'trap' },
    { id: 'trap_detect', path: 'trap_detect', absent: null, initial: () => ({ ...STAT_CHECK, stat: 'perception' }), render: check, when: (d) => d.subtype === 'trap' },
    { id: 'trap_save', path: 'trap_save', absent: null, initial: () => STAT_CHECK, render: check, when: (d) => d.subtype === 'trap' },
  ],
  effect: [
    { id: 'canonical', path: 'effect.canonical', required: true, absent: '', initial: () => '',
      render: (v, on) => <input value={String(v ?? '')} pattern="^[a-z][a-z0-9_]{0,40}$" maxLength={41} onChange={(e) => on(e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, ''))} data-testid="effect-canonical" /> },
    { id: 'potency', path: 'effect.potency', required: true, absent: 1, initial: () => 1, render: num(0, 20) },
    { id: 'duration', path: 'effect.duration_turns', required: true, absent: 1, initial: () => 2, render: num(1, 20), when: (d) => effMode(d) !== 'instant' },
    { id: 'effect_damage', path: 'effect.damage', absent: 0, initial: () => 2, render: num(0, 50), when: (d) => ['instant', 'periodic'].includes(effMode(d)) },
    { id: 'effect_heal', path: 'effect.heal', absent: 0, initial: () => 2, render: num(0, 50), when: (d) => ['instant', 'periodic'].includes(effMode(d)) },
    { id: 'effect_stats', path: 'effect.stat_mods', absent: {}, initial: () => ({ strength: -1 }), render: (v, on) => <Stats value={v} min={-10} max={10} onChange={on} />, when: (d) => effMode(d) === 'modifier' },
    { id: 'defense_mod', path: 'effect.defense_mod', absent: 0, initial: () => -1, render: num(-10, 10), when: (d) => effMode(d) === 'modifier' },
    { id: 'effect_movement', path: 'effect.movement_mod', absent: 0, initial: () => -1, render: num(-10, 10), when: (d) => effMode(d) === 'modifier' },
    { id: 'damage_mod', path: 'effect.damage_mod', absent: 0, initial: () => 1, render: num(-10, 10), when: (d) => effMode(d) === 'modifier' },
    { id: 'exit_check', path: 'effect.exit_check', required: true, absent: null, initial: () => 'normal',
      render: (v, on) => <EnumSelect list="difficulty" value={v} onChange={on} />, when: (d) => getPath(d, 'effect.control') === 'stun' },
    { id: 'cleanses', path: 'effect.cleanses', absent: [], initial: () => ['poison'], render: (v, on) => <StrList value={v} onChange={on} />, when: (d) => effMode(d) === 'instant' },
  ],
  ability: [
    { id: 'ability_range', path: 'range', required: true, absent: 1, initial: () => 1, render: num(0, 12) },
    { id: 'ability_ops', path: 'ops', absent: [], initial: () => [{ op: 'damage', amount: 2, target: 'enemy' }], render: ops },
    { id: 'ability_attack', path: 'attack', absent: null, initial: attack, render: (v, on) => <AttackEditor value={v} optional={false} onChange={on} /> },
    { id: 'ability_check', path: 'check', absent: null, initial: () => STAT_CHECK, render: check },
    { id: 'cooldown', path: 'cooldown_turns', absent: 0, initial: () => 2, render: num(0, 10) },
  ],
  event: [
    { id: 'event_ops', path: 'ops', required: true, absent: [], initial: () => [], render: ops },
    { id: 'impact', path: 'impact', required: true, absent: 1, initial: () => 1, render: num(0, 10, 0.1) },
    { id: 'event_save', path: 'save', absent: null, initial: () => STAT_CHECK, render: check },
    { id: 'repeatable', path: 'repeatable', absent: false, initial: () => true, render: yes },
    { id: 'contexts', path: 'contexts', absent: [], initial: () => ['forest'], render: (v, on) => <StrList value={v} onChange={on} /> },
  ],
  encounter: [
    { id: 'members', path: 'members', required: true, absent: [], initial: () => [], render: (v, on) => <MembersEditor value={v} onChange={on} /> },
    { id: 'min_cells', path: 'min_cells', absent: 9, initial: () => 16, render: num(1, 400) },
  ],
  quest: [
    { id: 'objective', path: 'objective', required: true, absent: null, initial: () => ({ type: 'visit', count: 1 }), render: (v, on) => <ObjectiveEditor value={v} onChange={on} /> },
    { id: 'rewards', path: 'rewards', absent: [], initial: () => [{ op: 'give_item', item: null, group: null, count: 1 }], render: ops },
    { id: 'quest_hint', path: 'hint', absent: '', initial: () => '', render: text(400, true) },
    { id: 'done_text', path: 'done_text', absent: '', initial: () => '', render: text(600, true) },
  ],
  dialogue: [
    { id: 'nodes', path: 'nodes', required: true, absent: [], initial: () => [], render: (_v, _on, d, setDef) => <DialogueEditor def={d} set={(n, x) => setDef({ ...d, [n]: x })} /> },
  ],
  group: [
    { id: 'group_members', path: 'members', absent: [], initial: () => [], render: (v, on) => <RefList kinds={[]} value={v} onChange={on} testId="prop-members" /> },
    { id: 'group_query', path: 'query', absent: null, initial: () => ({ kinds: [], subtypes: [], tags_all: [], setting: null }), render: (v, on) => <QueryEditor value={v} onChange={on} /> },
  ],
};

export function propsOf(d: Rec): Prop[] {
  return (P[d.kind as Kind] ?? []).filter((p) => !p.when || p.when(d));
}

export const isPresent = (p: Prop, d: Rec) => !!p.required || !deepEqual(getPath(d, p.path) ?? null, p.absent ?? null);

/** The number of properties the author set (for the review summary). */
export const propCount = (d: Rec) => propsOf(d).filter((p) => isPresent(p, d)).length;

function OnText() {
  const t = useT();
  return <span className="caption">✓ {t('d4.prop.on')}</span>;
}

function EnumChecks({ list, value, onChange }: { list: 'weapon_category'; value: unknown; onChange: On }) {
  const t = useT();
  const cur = Array.isArray(value) ? (value as string[]) : [];
  return (
    <div className="chips">
      {(['melee', 'ranged', 'magic'] as const).map((x) => (
        <label key={x} className="chip"><input type="checkbox" checked={cur.includes(x)} onChange={(e) => onChange(e.target.checked ? [...cur, x] : cur.filter((y) => y !== x))} /> {t(`enum.${list}.${x}`)}</label>
      ))}
    </div>
  );
}

function AttackList({ value, onChange }: { value: unknown; onChange: On }) {
  const t = useT();
  const list = Array.isArray(value) ? (value as Rec[]) : [];
  const rk = useRowKeys();
  const keys = rk.keys('attacks', list.length);
  return (
    <div className="stack" style={{ gap: 8 }}>
      {list.map((a, i) => (
        <AttackEditor key={keys[i]} value={a} optional={list.length > 1} testId={i === 0 ? 'f-attack' : undefined}
          onChange={(x) => { if (!x) rk.drop('attacks', i); onChange(x ? list.map((y, j) => (j === i ? x : y)) : list.filter((_, j) => j !== i)); }} />
      ))}
      <button type="button" className="small" onClick={() => onChange([...list, attack(t)])}>+ {t('ws.add_attack')}</button>
    </div>
  );
}

/** Property cards + «+ Добавить свойство». `added` keeps a just-added property visible even at its initial value. */
export function PropsPart({ d, onChange }: { d: Rec; onChange: (d: Rec) => void }) {
  const t = useT();
  const [added, setAdded] = useState<string[]>([]);
  const [picking, setPicking] = useState(false);
  const all = propsOf(d);
  const shown = all.filter((p) => isPresent(p, d) || added.includes(p.id));
  const rest = all.filter((p) => !shown.includes(p));
  if (!all.length) return <p className="caption">{t('d4.prop.none')}</p>;
  const add = (p: Prop) => {
    onChange(setPath(d, p.path, p.initial(t, d)));
    setAdded((a) => [...a, p.id]);
    setPicking(false);
  };
  const remove = (p: Prop) => {
    onChange(setPath(d, p.path, p.absent));
    setAdded((a) => a.filter((x) => x !== p.id));
  };
  return (
    <div className="stack" data-testid="props">
      {shown.length === 0 && <p className="caption">{t('d4.prop.empty')}</p>}
      <div className="proplist">
        {shown.map((p) => (
          <div key={p.id} className="prop-card" data-testid={`prop-${p.id}`}>
            <div className="row between">
              <h4>{t(`d4.prop.${p.id}`)}</h4>
              {p.required
                ? <span className="pill">{t('d4.prop.required')}</span>
                : <button type="button" className="icon danger small" onClick={() => remove(p)} aria-label={`${t('common.remove')}: ${t(`d4.prop.${p.id}`)}`} data-testid={`prop-remove-${p.id}`}>×</button>}
            </div>
            <span className="explain">{t(`d4.prop.${p.id}.what`)}</span>
            {p.render(getPath(d, p.path), (v) => onChange(setPath(d, p.path, v)), d, onChange)}
          </div>
        ))}
      </div>
      {rest.length > 0 && (picking ? (
        <div className="stack" style={{ gap: 8 }}>
          <div className="row between"><span className="caption">{t('d4.prop.pick')}</span><button type="button" className="small ghost" onClick={() => setPicking(false)}>{t('common.cancel')}</button></div>
          <div className="addprop" data-testid="prop-picker">
            {rest.map((p) => (
              <button key={p.id} type="button" onClick={() => add(p)} data-testid={`add-prop-${p.id}`}>
                <span>{t(`d4.prop.${p.id}`)}</span><small>{t(`d4.prop.${p.id}.what`)}</small>
              </button>
            ))}
          </div>
        </div>
      ) : (
        <button type="button" className="block" onClick={() => setPicking(true)} data-testid="add-prop">+ {t('d4.prop.add')}</button>
      ))}
    </div>
  );
}

export { ITEM_KINDS };
