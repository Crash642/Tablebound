/**
 * Typed inputs for definition fields (schema.ts descriptors). Choices are enums or existing
 * library entities picked by their unique name — never free text where the contract has a
 * closed list, never a mechanic inferred from a name or tag.
 */
import { useId, useState } from 'react';
import { ENUMS, OP_FIELDS, blankOp, type EnumName, type FieldSpec } from '../../api/schema';
import {
  BEHAVIOUR_ACTIONS, OP_NAMES, STATS,
  type Attack, type Behaviour, type CharacterBody, type CheckSpec, type Condition, type DialogueNode, type DialogueOption,
  type DialogueStart, type EffectBody, type EncounterMember, type GroupQuery, type Interaction, type Kind, type Objective, type Op,
} from '../../api/types';
import { useT } from '../../i18n';
import { useLibraryIndex } from '../libraryIndex';
import { AreaField } from '../maps/pickers';
import { showToast } from '../ui';
import { givesItem, newNodeId, newOptionId, withCheck, withCondition, withGive } from './dialogue';

/** A state's player-facing word (`play.state.<s>`), with the author's own name when it differs. */
function stateLabel(t: (k: string) => string, s: string): string {
  const key = `play.state.${s}`;
  const v = t(key);
  return v === key || v === s ? s : `${v} (${s})`;
}

type Rec = Record<string, unknown>;
type SetFn = (v: unknown) => void;

// ------------------------------------------------------------------ primitives

/** Stable React keys for rows of an editable list (C-FTS-20): a row keeps its key when an earlier row is removed,
 *  so a row's own state (an open condition, a number being typed) never moves to its neighbour. One hook serves
 *  several lists by name; call ``drop`` with the removed row's index together with the change that removes it. */
export function createRowKeys() {
  const lists = new Map<string, number[]>();
  let next = 0;
  const keys = (name: string, length: number): number[] => {
    const k = lists.get(name) ?? [];
    while (k.length < length) k.push(next++);
    if (k.length > length) k.length = length;
    lists.set(name, k);
    return k;
  };
  const drop = (name: string, index: number) => { lists.get(name)?.splice(index, 1); };
  return { keys, drop };
}

export function useRowKeys() {
  return useState(createRowKeys)[0];
}

export function NumberField({ value, min, max, step, onChange, id, label, testId }: { value: number | null | undefined; min: number; max: number; step?: number; onChange: (v: number) => void; id?: string; label?: string; testId?: string }) {
  const [text, setText] = useState<string | null>(null);
  const shown = text ?? (value === null || value === undefined ? '' : String(value));
  return (
    <input id={id} className="num" type="number" min={min} max={max} step={step ?? 1} value={shown} aria-label={label} data-testid={testId}
      onChange={(e) => {
        setText(e.target.value);
        const n = Number(e.target.value);
        if (e.target.value !== '' && Number.isFinite(n) && n >= min && n <= max) onChange(step && step < 1 ? n : Math.round(n));
      }}
      onBlur={() => setText(null)} />
  );
}

export function EnumSelect({ list, value, onChange, optional, id, label, testId, labelOf }: { list: EnumName | readonly string[]; value: unknown; onChange: (v: string | null) => void; optional?: boolean; id?: string; label?: string; testId?: string; labelOf?: (v: string) => string }) {
  const t = useT();
  const values = typeof list === 'string' ? ENUMS[list] : list;
  const optLabel = (v: string) => (typeof list === 'string' ? t(`enum.${list}.${v}`) : labelOf ? labelOf(v) : v); // plain lists (states, node ids) show the value
  return (
    <select id={id} value={typeof value === 'string' ? value : ''} aria-label={label} data-testid={testId}
      onChange={(e) => onChange(e.target.value === '' ? null : e.target.value)}>
      {(optional || typeof value !== 'string' || !values.includes(value)) && <option value="">{t('common.none')}</option>}
      {values.map((v) => <option key={v} value={v}>{optLabel(v)}</option>)}
    </select>
  );
}

export function RefSelect({ kinds, purpose, value, onChange, optional, id, label, testId }: { kinds: Kind[]; purpose?: string; value: unknown; onChange: (v: string | null) => void; optional?: boolean; id?: string; label?: string; testId?: string }) {
  const t = useT();
  const idx = useLibraryIndex();
  const opts = idx.ofKinds(kinds, purpose);
  const v = typeof value === 'string' ? value : '';
  const known = !v || opts.some((o) => o.id === v);
  const multi = kinds.length !== 1;
  return (
    <span className="ref-select">
      <select id={id} value={v} aria-label={label} data-testid={testId} onChange={(e) => onChange(e.target.value || null)}>
        <option value="">{optional ? t('common.none') : t('common.choose')}</option>
        {!known && <option value={v}>{t('ws.ref_unknown', { id: v })}</option>}
        {opts.map((o) => <option key={o.id} value={o.id}>{multi ? `${o.name} · ${t(`kind.${o.kind}`)}` : o.name}</option>)}
      </select>
      {idx.loading && !idx.items && <span className="muted">{t('common.loading')}</span>}
      {!idx.loading && opts.length === 0 && <span className="muted">{t('ws.ref_none', { kinds: kinds.map((k) => t(`kind.${k}`)).join(', ') || t('ws.any_kind') })}</span>}
    </span>
  );
}

export function RefList({ kinds, purpose, value, onChange, testId }: { kinds: Kind[]; purpose?: string; value: unknown; onChange: (v: string[]) => void; testId?: string }) {
  const t = useT();
  const idx = useLibraryIndex();
  const list = Array.isArray(value) ? (value as string[]) : [];
  return (
    <div className="chips" data-testid={testId}>
      {list.map((id) => (
        <span key={id} className="chip">
          {idx.byId(id)?.name ?? t('ws.ref_unknown', { id })}
          <button className="chip-x" aria-label={t('common.remove')} onClick={() => onChange(list.filter((x) => x !== id))}>×</button>
        </span>
      ))}
      <RefSelect kinds={kinds} purpose={purpose} value="" optional label={t('common.add')} onChange={(id) => id && !list.includes(id) && onChange([...list, id])} />
    </div>
  );
}

export function StrList({ value, onChange, max, label, testId }: { value: unknown; onChange: (v: string[]) => void; max?: number; label?: string; testId?: string }) {
  const t = useT();
  const list = Array.isArray(value) ? (value as string[]) : [];
  const [text, setText] = useState('');
  const add = () => {
    const parts = text.split(',').map((s) => s.trim()).filter((s) => s && !list.includes(s));
    if (parts.length) onChange([...list, ...parts].slice(0, max ?? 64));
    setText('');
  };
  return (
    <div className="chips" data-testid={testId}>
      {list.map((s) => (
        <span key={s} className="chip">{s}<button className="chip-x" aria-label={t('common.remove')} onClick={() => onChange(list.filter((x) => x !== s))}>×</button></span>
      ))}
      <input value={text} aria-label={label ?? t('common.add')} placeholder={t('ws.add_comma')} onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); add(); } }} onBlur={add} />
    </div>
  );
}

export function Stats({ value, onChange, min, max, all }: { value: unknown; onChange: (v: Rec) => void; min: number; max: number; all?: boolean }) {
  const t = useT();
  const v = (value ?? {}) as Record<string, number>;
  return (
    <div className="stats-grid">
      {STATS.map((s) => (
        <label key={s} className="stat-cell">
          <span>{t(`stat.${s}`)}</span>
          <NumberField value={v[s] ?? (all ? 0 : null)} min={min} max={max} label={t(`stat.${s}`)} testId={`stat-${s}`}
            onChange={(n) => {
              const next = { ...v, [s]: n };
              if (!all && n === 0) delete next[s];
              onChange(next);
            }} />
        </label>
      ))}
    </div>
  );
}

function Toggle({ value, onChange, label, testId }: { value: unknown; onChange: (v: boolean) => void; label: string; testId?: string }) {
  return <label className="toggle"><input type="checkbox" checked={!!value} onChange={(e) => onChange(e.target.checked)} data-testid={testId} /> {label}</label>;
}

// ------------------------------------------------------------------ composite editors

export function OpsEditor({ value, onChange, testId }: { value: unknown; onChange: (v: Op[]) => void; testId?: string }) {
  const t = useT();
  const ops = Array.isArray(value) ? (value as Rec[]) : [];
  const setAt = (i: number, o: Rec) => onChange(ops.map((x, j) => (j === i ? o : x)) as Op[]);
  const rk = useRowKeys();
  const keys = rk.keys('ops', ops.length);
  return (
    <div className="ops" data-testid={testId}>
      {ops.length === 0 && <span className="muted">{t('ws.no_ops')}</span>}
      {ops.map((o, i) => (
        <div key={keys[i]} className="op-row">
          <strong>{t(`op.${String(o.op)}`)}</strong>
          {(OP_FIELDS[String(o.op)] ?? []).map((f) => (f.k === 'area' ? (
            <AreaField key={f.name} value={String(o[f.name] ?? '')} label={t(`opf.${f.name}`)} onChange={(v) => setAt(i, { ...o, [f.name]: v })} />
          ) : (
            <label key={f.name} className="inline">
              <span className="muted">{t(`opf.${f.name}`)}</span>
              {f.k === 'int' && <NumberField value={o[f.name] as number} min={f.min ?? 0} max={f.max ?? 50} onChange={(n) => setAt(i, { ...o, [f.name]: n })} label={t(`opf.${f.name}`)} />}
              {f.k === 'target' && <EnumSelect list="target" value={o[f.name] ?? 'self'} onChange={(x) => setAt(i, { ...o, [f.name]: x })} label={t(`opf.${f.name}`)} />}
              {f.k === 'ref' && <RefSelect kinds={f.kinds ?? []} value={o[f.name]} optional={f.optional} onChange={(x) => setAt(i, { ...o, [f.name]: x })} label={t(`opf.${f.name}`)} />}
              {f.k === 'text' && <input value={String(o[f.name] ?? '')} onChange={(e) => setAt(i, { ...o, [f.name]: e.target.value || (f.optional ? null : '') })} aria-label={t(`opf.${f.name}`)} />}
              {f.k === 'bool' && <input type="checkbox" checked={o[f.name] !== false} onChange={(e) => setAt(i, { ...o, [f.name]: e.target.checked })} aria-label={t(`opf.${f.name}`)} />}
              {f.k === 'choice' && <EnumSelect list={f.choices ?? []} value={o[f.name] ?? f.choices?.[0]} labelOf={(v) => t(`opf.${f.name}.${v}`)} onChange={(x) => setAt(i, { ...o, [f.name]: x ?? f.choices?.[0] })} label={t(`opf.${f.name}`)} />}
            </label>
          )))}
          <button className="chip-x" aria-label={t('common.remove')} onClick={() => { rk.drop('ops', i); onChange(ops.filter((_, j) => j !== i) as Op[]); }}>×</button>
          {o.op === 'npc_state' && <span className="caption">{t('ws.op.npc_state_hint')}</span>}
        </div>
      ))}
      <select value="" aria-label={t('ws.add_op')} data-testid={testId ? `${testId}-add` : undefined} onChange={(e) => e.target.value && onChange([...ops, blankOp(e.target.value)] as Op[])}>
        <option value="">{t('ws.add_op')}</option>
        {OP_NAMES.map((n) => <option key={n} value={n}>{t(`op.${n}`)}</option>)}
      </select>
    </div>
  );
}

export function ConditionEditor({ value, onChange }: { value: unknown; onChange: (v: Condition) => void }) {
  const t = useT();
  const c = (value ?? {}) as Condition;
  const set = (k: keyof Condition, v: unknown) => {
    const next: Rec = { ...c, [k]: v };
    if (v === null || v === '' || (typeof v === 'object' && v && Object.keys(v).length === 0)) delete next[k];
    onChange(next as Condition);
  };
  const [open, setOpen] = useState(Object.keys(c).length > 0);
  if (!open) return <button className="link" onClick={() => setOpen(true)}>{t('ws.add_condition')}</button>;
  return (
    <div className="sub-card">
      <div className="muted">{t('ws.condition_and')}</div>
      <label className="inline"><span>{t('cond.has_item')}</span><RefSelect kinds={['weapon', 'gear', 'consumable', 'tool', 'item', 'world_object']} value={c.has_item} optional onChange={(v) => set('has_item', v)} /></label>
      <label className="inline"><span>{t('cond.has_item_in_group')}</span><RefSelect kinds={['group']} value={c.has_item_in_group} optional onChange={(v) => set('has_item_in_group', v)} /></label>
      <label className="inline"><span>{t('cond.quest_active')}</span><RefSelect kinds={['quest']} value={c.quest_active} optional onChange={(v) => set('quest_active', v)} /></label>
      <label className="inline"><span>{t('cond.quest_done')}</span><RefSelect kinds={['quest']} value={c.quest_done} optional onChange={(v) => set('quest_done', v)} /></label>
      <label className="inline"><span>{t('cond.flag')}</span><input value={c.flag ?? ''} onChange={(e) => set('flag', e.target.value)} /></label>
      <label className="inline"><span>{t('cond.flag_absent')}</span><input value={c.flag_absent ?? ''} onChange={(e) => set('flag_absent', e.target.value)} /></label>
      <div className="inline"><span>{t('cond.flags_all')}</span><StrList value={c.flags_all} max={32} label={t('cond.flags_all')} onChange={(v) => set('flags_all', v)} /></div>
      <div className="inline"><span>{t('cond.flags_none')}</span><StrList value={c.flags_none} max={32} label={t('cond.flags_none')} onChange={(v) => set('flags_none', v)} /></div>
      <div className="muted">{t('cond.stat_at_least')}</div>
      <Stats value={c.stat_at_least} min={-5} max={30} onChange={(v) => set('stat_at_least', v)} />
    </div>
  );
}

export function CheckEditor({ value, onChange, optional }: { value: unknown; onChange: (v: CheckSpec | null) => void; optional: boolean }) {
  const t = useT();
  const c = value as CheckSpec | null | undefined;
  if (!c) {
    return optional
      ? <button className="link" onClick={() => onChange({ stat: 'dexterity', difficulty: 'normal', tool_group: null, tool_required: false })}>{t('ws.add_check')}</button>
      : null;
  }
  return (
    <div className="sub-card row">
      <label className="inline"><span>{t('field.stat')}</span><EnumSelect list="stat" value={c.stat} onChange={(v) => onChange({ ...c, stat: (v ?? 'dexterity') as CheckSpec['stat'] })} /></label>
      <label className="inline"><span>{t('field.difficulty')}</span><EnumSelect list="difficulty" value={c.difficulty} onChange={(v) => onChange({ ...c, difficulty: (v ?? 'normal') as CheckSpec['difficulty'] })} /></label>
      <label className="inline"><span>{t('field.tool_group')}</span><RefSelect kinds={['group']} purpose="tool" value={c.tool_group} optional onChange={(v) => onChange({ ...c, tool_group: v })} /></label>
      <Toggle value={c.tool_required} label={t('field.tool_required')} onChange={(v) => onChange({ ...c, tool_required: v })} />
      {optional && <button className="chip-x" aria-label={t('common.remove')} onClick={() => onChange(null)} data-testid="check-remove">×</button>}
    </div>
  );
}

export function AttackEditor({ value, onChange, optional, testId }: { value: unknown; onChange: (v: Attack | null) => void; optional: boolean; testId?: string }) {
  const t = useT();
  const a = value as Attack | null | undefined;
  if (!a) {
    return optional ? <button className="link" onClick={() => onChange({ name: t('ws.attack_default'), stat: 'strength', range: 1, damage: 2, accuracy: 0, on_hit: [] })}>{t('ws.add_attack')}</button> : null;
  }
  return (
    <div className="sub-card" data-testid={testId}>
      <div className="row">
        <label className="inline"><span>{t('field.attack_name')}</span><input value={a.name} maxLength={60} onChange={(e) => onChange({ ...a, name: e.target.value })} /></label>
        <label className="inline"><span>{t('field.stat')}</span><EnumSelect list="stat" value={a.stat} onChange={(v) => onChange({ ...a, stat: (v ?? 'strength') as Attack['stat'] })} /></label>
        <label className="inline"><span>{t('field.range')}</span><NumberField value={a.range} min={1} max={12} onChange={(n) => onChange({ ...a, range: n })} testId={testId ? `${testId}-range` : undefined} /></label>
        <label className="inline"><span>{t('field.damage')}</span><NumberField value={a.damage} min={0} max={30} onChange={(n) => onChange({ ...a, damage: n })} testId={testId ? `${testId}-damage` : undefined} /></label>
        <label className="inline"><span>{t('field.accuracy')}</span><NumberField value={a.accuracy ?? 0} min={-4} max={4} onChange={(n) => onChange({ ...a, accuracy: n })} /></label>
        {optional && <button className="chip-x" aria-label={t('common.remove')} onClick={() => onChange(null)}>×</button>}
      </div>
      <div className="muted">{t('field.on_hit')}</div>
      <OpsEditor value={a.on_hit} onChange={(ops) => onChange({ ...a, on_hit: ops })} />
    </div>
  );
}

export function BodyEditor({ value, onChange, optional }: { value: unknown; onChange: (v: CharacterBody | null) => void; optional: boolean }) {
  const t = useT();
  const rk = useRowKeys();
  const b = value as CharacterBody | null | undefined;
  if (!b) {
    return optional ? <button className="link" onClick={() => onChange({ stats: Object.fromEntries(STATS.map((s) => [s, 1])), hp: null, attacks: [], abilities: [] })}>{t('ws.add_body')}</button> : null;
  }
  const attacks = b.attacks ?? [];
  const akeys = rk.keys('attacks', attacks.length);
  return (
    <div className="sub-card">
      <Stats value={b.stats} all min={-3} max={20} onChange={(v) => onChange({ ...b, stats: v as CharacterBody['stats'] })} />
      <label className="inline"><span>{t('field.hp')}</span>
        <NumberField value={b.hp ?? null} min={1} max={200} onChange={(n) => onChange({ ...b, hp: n })} />
        {b.hp != null && <button className="link" onClick={() => onChange({ ...b, hp: null })}>{t('ws.hp_derived')}</button>}
        {b.hp == null && <span className="muted">{t('ws.hp_derived_hint')}</span>}
      </label>
      <div className="muted">{t('field.attacks')}</div>
      {attacks.map((a, i) => (
        <AttackEditor key={akeys[i]} value={a} optional onChange={(x) => { if (!x) rk.drop('attacks', i); onChange({ ...b, attacks: x ? attacks.map((y, j) => (j === i ? x : y)) : attacks.filter((_, j) => j !== i) }); }} />
      ))}
      <button className="link" onClick={() => onChange({ ...b, attacks: [...attacks, { name: t('ws.attack_default'), stat: 'strength', range: 1, damage: 2, accuracy: 0, on_hit: [] }] })}>{t('ws.add_attack')}</button>
      <div className="muted">{t('field.abilities')}</div>
      <RefList kinds={['ability']} value={b.abilities} onChange={(v) => onChange({ ...b, abilities: v })} />
      {optional && <button className="link danger-text" onClick={() => onChange(null)}>{t('ws.remove_body')}</button>}
    </div>
  );
}

export function BehaviourEditor({ value, onChange }: { value: unknown; onChange: (v: Behaviour) => void }) {
  const t = useT();
  const b = (value ?? { profile: 'aggressive', weights: {} }) as Behaviour;
  return (
    <div className="sub-card">
      <label className="inline"><span>{t('field.profile')}</span><EnumSelect list="behaviour_profile" value={b.profile} onChange={(v) => onChange({ ...b, profile: (v ?? 'aggressive') as Behaviour['profile'] })} /></label>
      <div className="row">
        {BEHAVIOUR_ACTIONS.map((a) => (
          <label key={a} className="inline"><span>{t(`enum.behaviour_action.${a}`)}</span>
            <NumberField value={b.weights[a] ?? 0} min={0} max={10} step={0.1} onChange={(n) => {
              const w = { ...b.weights, [a]: n };
              if (n === 0) delete w[a];
              onChange({ ...b, weights: w });
            }} />
          </label>
        ))}
      </div>
    </div>
  );
}

export function StatesEditor({ def, set }: { def: Rec; set: (name: string, v: unknown) => void }) {
  const t = useT();
  const states = Array.isArray(def.states) ? (def.states as string[]) : ['default'];
  const blocks = (def.blocks_movement ?? {}) as Record<string, boolean>;
  return (
    <div className="sub-card">
      <StrList value={states} label={t('field.states')} onChange={(v) => {
        const next = v.length ? v : ['default'];
        set('states', next);
        if (!next.includes(String(def.initial_state))) set('initial_state', next[0]);
        set('blocks_movement', Object.fromEntries(Object.entries(blocks).filter(([k]) => next.includes(k))));
      }} />
      <label className="inline"><span>{t('field.initial_state')}</span><EnumSelect list={states} labelOf={(x) => stateLabel(t, x)} value={def.initial_state} onChange={(v) => set('initial_state', v ?? states[0])} /></label>
      <div className="row">
        {states.map((s) => (
          <Toggle key={s} value={blocks[s]} label={t('ws.blocks_in_state', { state: stateLabel(t, s) })} onChange={(v) => set('blocks_movement', { ...blocks, [s]: v })} />
        ))}
      </div>
    </div>
  );
}

export function InteractionsEditor({ value, onChange, states }: { value: unknown; onChange: (v: Interaction[]) => void; states: string[] }) {
  const t = useT();
  const list = Array.isArray(value) ? (value as Interaction[]) : [];
  const setAt = (i: number, x: Interaction) => onChange(list.map((y, j) => (j === i ? x : y)));
  const rk = useRowKeys();
  const keys = rk.keys('interactions', list.length);
  return (
    <div className="col" data-testid="interactions">
      {list.map((it, i) => (
        <div key={keys[i]} className="sub-card">
          <div className="row">
            <label className="inline"><span>{t('field.action')}</span><EnumSelect list="interaction_action" value={it.action} onChange={(v) => setAt(i, { ...it, action: (v ?? 'open') as Interaction['action'] })} /></label>
            <label className="inline"><span>{t('field.to_state')}</span><EnumSelect list={states} labelOf={(x) => stateLabel(t, x)} optional value={it.to_state} onChange={(v) => setAt(i, { ...it, to_state: v })} /></label>
            <label className="inline"><span>{t('field.open_group')}</span><RefSelect kinds={['group']} purpose="open" value={it.open_group} optional onChange={(v) => setAt(i, { ...it, open_group: v })} /></label>
            <Toggle value={it.consumes_key} label={t('field.consumes_key')} onChange={(v) => setAt(i, { ...it, consumes_key: v })} />
            <button className="chip-x" aria-label={t('common.remove')} onClick={() => { rk.drop('interactions', i); onChange(list.filter((_, j) => j !== i)); }}>×</button>
          </div>
          <div className="row">
            <span className="muted">{t('field.from_states')}</span>
            {states.map((st) => (
              <Toggle key={st} value={(it.from_states ?? []).includes(st)} label={stateLabel(t, st)}
                onChange={(on) => setAt(i, { ...it, from_states: on ? [...(it.from_states ?? []), st] : (it.from_states ?? []).filter((x) => x !== st) })} />
            ))}
            {!(it.from_states ?? []).length && <span className="muted">{t('ws.any_state')}</span>}
          </div>
          <CheckEditor value={it.check} optional onChange={(v) => setAt(i, { ...it, check: v })} />
          <ConditionEditor value={it.condition} onChange={(v) => setAt(i, { ...it, condition: v })} />
          <OpsEditor value={it.ops} onChange={(v) => setAt(i, { ...it, ops: v })} />
          <label className="inline full"><span>{t('d4.interaction.text')}</span>
            <textarea maxLength={1200} value={String((it as unknown as Rec).text ?? '')} onChange={(e) => setAt(i, { ...it, text: e.target.value } as Interaction)} />
          </label>
          {it.check && (
            <label className="inline full"><span>{t('d4.interaction.fail_text')}</span>
              <textarea maxLength={600} value={String((it as unknown as Rec).fail_text ?? '')} onChange={(e) => setAt(i, { ...it, fail_text: e.target.value } as Interaction)} />
            </label>
          )}
        </div>
      ))}
      <button className="link" onClick={() => onChange([...list, { action: 'open', condition: {}, from_states: [], check: null, consumes_key: false, to_state: null, ops: [] }])} data-testid="add-interaction">{t('ws.add_interaction')}</button>
    </div>
  );
}

export function EffectEditor({ value, onChange }: { value: unknown; onChange: (v: EffectBody) => void }) {
  const t = useT();
  const e = value as EffectBody;
  const set = (k: keyof EffectBody, v: unknown) => onChange({ ...e, [k]: v });
  return (
    <div className="sub-card">
      <div className="row">
        <label className="inline"><span>{t('field.canonical')}</span><input value={e.canonical} pattern="^[a-z][a-z0-9_]{0,40}$" onChange={(x) => set('canonical', x.target.value)} data-testid="effect-canonical" /></label>
        <label className="inline"><span>{t('field.polarity')}</span><EnumSelect list="polarity" value={e.polarity} onChange={(v) => set('polarity', v ?? 'neutral')} /></label>
        <label className="inline"><span>{t('field.mode')}</span><EnumSelect list="effect_mode" value={e.mode} onChange={(v) => onChange({ ...e, mode: (v ?? 'instant') as EffectBody['mode'], duration_turns: v === 'instant' ? 0 : Math.max(1, e.duration_turns) })} /></label>
        <label className="inline"><span>{t('field.potency')}</span><NumberField value={e.potency} min={0} max={20} onChange={(n) => set('potency', n)} /></label>
        {e.mode !== 'instant' && <label className="inline"><span>{t('field.duration_turns')}</span><NumberField value={e.duration_turns} min={1} max={20} onChange={(n) => set('duration_turns', n)} /></label>}
      </div>
      {(e.mode === 'instant' || e.mode === 'periodic') && (
        <div className="row">
          <label className="inline"><span>{t('field.damage')}</span><NumberField value={e.damage ?? 0} min={0} max={50} onChange={(n) => set('damage', n)} /></label>
          <label className="inline"><span>{t('field.heal')}</span><NumberField value={e.heal ?? 0} min={0} max={50} onChange={(n) => set('heal', n)} /></label>
        </div>
      )}
      {e.mode === 'modifier' && (
        <>
          <Stats value={e.stat_mods} min={-10} max={10} onChange={(v) => set('stat_mods', v)} />
          <div className="row">
            <label className="inline"><span>{t('field.defense_mod')}</span><NumberField value={e.defense_mod ?? 0} min={-10} max={10} onChange={(n) => set('defense_mod', n)} /></label>
            <label className="inline"><span>{t('field.movement_mod')}</span><NumberField value={e.movement_mod ?? 0} min={-10} max={10} onChange={(n) => set('movement_mod', n)} /></label>
            <label className="inline"><span>{t('field.damage_mod')}</span><NumberField value={e.damage_mod ?? 0} min={-10} max={10} onChange={(n) => set('damage_mod', n)} /></label>
          </div>
        </>
      )}
      {e.mode === 'control' && (
        <div className="row">
          <label className="inline"><span>{t('field.control')}</span><EnumSelect list="control" value={e.control ?? 'none'} onChange={(v) => set('control', v ?? 'none')} /></label>
          {e.control === 'stun' && <label className="inline"><span>{t('field.exit_check')}</span><EnumSelect list="difficulty" value={e.exit_check} onChange={(v) => set('exit_check', v)} /></label>}
        </div>
      )}
      <label className="inline"><span>{t('field.cleanses')}</span><StrList value={e.cleanses} onChange={(v) => set('cleanses', v)} /></label>
    </div>
  );
}

export function MembersEditor({ value, onChange }: { value: unknown; onChange: (v: EncounterMember[]) => void }) {
  const t = useT();
  const idx = useLibraryIndex();
  const list = Array.isArray(value) ? (value as EncounterMember[]) : [];
  const rk = useRowKeys();
  const keys = rk.keys('members', list.length);
  return (
    <div className="col" data-testid="members">
      {list.map((m, i) => (
        <div key={keys[i]} className="row">
          <span>{idx.byId(m.ref)?.name ?? m.ref}</span>
          <NumberField value={m.count} min={1} max={8} label={t('field.count')} onChange={(n) => onChange(list.map((x, j) => (j === i ? { ...x, count: n } : x)))} />
          <button className="chip-x" aria-label={t('common.remove')} onClick={() => { rk.drop('members', i); onChange(list.filter((_, j) => j !== i)); }}>×</button>
        </div>
      ))}
      <RefSelect kinds={['enemy', 'npc']} value="" optional label={t('common.add')} onChange={(id) => id && onChange([...list, { ref: id, count: 1 }])} />
    </div>
  );
}

const THINGS: Kind[] = ['weapon', 'gear', 'consumable', 'tool', 'item', 'world_object'];
/** What each type of goal really reads (app.game.quests): the kinds of its target, whether a group or a number makes
 *  sense, the meaning of the free codes. Anything else is not offered: «visit» with an item for a target was a quest
 *  nobody could ever finish, and the form did not say why. */
const GOALS: Record<string, { target?: Kind[]; group?: boolean; count?: boolean; area?: 'visit' | 'deliver'; flag?: 'flag' | 'option' }> = {
  collect: { target: THINGS, group: true, count: true },
  deliver: { target: THINGS, group: true, count: true, area: 'deliver' },
  use_item: { target: THINGS, group: true, count: true },
  defeat: { target: ['enemy', 'npc'], group: true, count: true },
  visit: { area: 'visit' },
  interact: { target: ['world_object'], group: true, count: true },
  dialogue: { target: ['dialogue'], flag: 'option' },
  event: { target: ['event'], group: true, count: true },
  flag: { flag: 'flag' },
  quest: { target: ['quest'] },
  real_world: {},
};

/** A goal of another type keeps only what that type reads. */
export function retype(o: Objective, type: string, kindOf: (id: string) => Kind | undefined): Objective {
  const g = GOALS[type] ?? {};
  const kind = o.target ? kindOf(o.target) : undefined;
  return { ...o, type: type as Objective['type'], target: kind && g.target?.includes(kind) ? o.target : null, group: g.group ? o.group : null,
    count: g.count ? o.count : 1, area: g.area ? o.area : null, flag: g.flag === GOALS[o.type]?.flag ? o.flag : null };
}

export function ObjectiveEditor({ value, onChange }: { value: unknown; onChange: (v: Objective) => void }) {
  const t = useT();
  const idx = useLibraryIndex();
  const o = (value ?? { type: 'visit' }) as Objective;
  const g = GOALS[o.type] ?? {};
  const set = (k: keyof Objective, v: unknown) => onChange({ ...o, [k]: v });
  // the game counts one place (one named answer) once: such a number can only have come with an older or an imported card
  const once = (o.count ?? 1) > 1 && (o.type === 'visit' || (o.type === 'dialogue' && !!o.flag));
  // a value the type does not read (an older card) stays on screen, so nothing is kept in secret
  return (
    <div className="sub-card" data-testid="objective">
      <div className="row">
        <label className="inline"><span>{t('field.objective_type')}</span><EnumSelect list="objective_type" value={o.type} testId="objective-type" label={t('field.objective_type')}
          onChange={(v) => onChange(retype(o, v ?? 'visit', (id) => idx.byId(id)?.kind))} /></label>
        {(g.count || (o.count ?? 1) > 1) && <label className="inline"><span>{t('field.count')}</span><NumberField value={o.count ?? 1} min={1} max={50} onChange={(n) => set('count', n)} /></label>}
      </div>
      <span className="caption" data-testid="objective-hint">{t(`ws.goal.${o.type}`)}</span>
      {once && (
        <div className="notice warn" role="status" data-testid="objective-count-note">
          <span>{t(`ws.goal.once.${o.type}`, { count: o.count ?? 1 })}</span>
          <div className="row"><button className="small" onClick={() => set('count', 1)} data-testid="objective-count-fix">{t('ws.goal.once.fix')}</button></div>
        </div>
      )}
      {(g.target || g.group || o.target || o.group) && (
        <div className="row">
          {(g.target || o.target) && <label className="inline"><span>{t('field.target')}</span><RefSelect kinds={g.target ?? []} value={o.target} optional onChange={(v) => set('target', v)} label={t('field.target')} testId="objective-target" /></label>}
          {(g.group || o.group) && <label className="inline"><span>{t('field.group')}</span><RefSelect kinds={['group']} purpose={o.type === 'event' ? undefined : 'quest_target'} value={o.group} optional onChange={(v) => set('group', v)} /></label>}
        </div>
      )}
      {(g.area || o.area || g.flag || o.flag) && (
        <div className="row">
          {(g.area || o.area) && <label className="inline"><span>{t(g.area ? `ws.goal.area.${g.area}` : 'field.area')}</span><input value={o.area ?? ''} data-testid="objective-area" onChange={(e) => set('area', e.target.value || null)} /></label>}
          {(g.flag || o.flag) && <label className="inline"><span>{t(g.flag === 'option' ? 'ws.goal.option' : 'field.flag')}</span><input value={o.flag ?? ''} data-testid="objective-flag" onChange={(e) => set('flag', e.target.value || null)} /></label>}
        </div>
      )}
      {o.type === 'real_world' && <label className="inline"><span>{t('field.instruction')}</span><textarea maxLength={400} value={o.instruction ?? ''} onChange={(e) => set('instruction', e.target.value)} /></label>}
    </div>
  );
}

export function DialogueEditor({ def, set }: { def: Rec; set: (name: string, v: unknown) => void }) {
  const t = useT();
  const nodes = Array.isArray(def.nodes) ? (def.nodes as DialogueNode[]) : [];
  const ids = nodes.map((n) => n.id);
  const setNode = (i: number, n: DialogueNode) => set('nodes', nodes.map((x, j) => (j === i ? n : x)));
  const setOpt = (i: number, k: number, o: DialogueOption) => setNode(i, { ...nodes[i], options: (nodes[i].options ?? []).map((x, j) => (j === k ? o : x)) });
  const starts = Array.isArray(def.starts) ? (def.starts as DialogueStart[]) : [];
  const setStart = (i: number, s: DialogueStart) => set('starts', starts.map((x, j) => (j === i ? s : x)));
  const rk = useRowKeys();
  const nkeys = rk.keys('nodes', nodes.length);
  const skeys = rk.keys('starts', starts.length);
  return (
    <div className="col" data-testid="dialogue">
      <label className="inline"><span>{t('field.start')}</span><EnumSelect list={ids} value={def.start} onChange={(v) => set('start', v ?? ids[0])} /></label>
      {starts.map((s, i) => (
        <div key={skeys[i]} className="sub-card" data-testid="dlg-start">
          <div className="row">
            <label className="inline"><span>{t('ws.dialogue.start_other')}</span><EnumSelect list={ids} value={s.node} label={t('ws.dialogue.start_other')} testId={`dlg-start-node-${i}`} onChange={(v) => setStart(i, { ...s, node: v ?? ids[0] })} /></label>
            <button className="chip-x" aria-label={t('common.remove')} onClick={() => { rk.drop('starts', i); set('starts', starts.filter((_, j) => j !== i)); }}>×</button>
          </div>
          <ConditionEditor value={s.condition} onChange={(v) => setStart(i, { ...s, condition: v })} />
        </div>
      ))}
      <div className="row">
        <button className="link" data-testid="add-start" disabled={!ids.length || starts.length >= 16} onClick={() => set('starts', [...starts, { node: ids[ids.length - 1], condition: {} }])}>{t('ws.dialogue.add_start')}</button>
        <span className="caption">{t('ws.dialogue.start_hint')}</span>
      </div>
      {nodes.map((n, i) => (
        <div key={nkeys[i]} className="sub-card">
          <div className="row">
            <label className="inline"><span>{t('field.node_id')}</span><input value={n.id} pattern="^[a-z0-9_\-]{1,32}$" onChange={(e) => setNode(i, { ...n, id: e.target.value })} /></label>
            <label className="inline"><span>{t('field.speaker')}</span><input value={n.speaker} maxLength={60} onChange={(e) => setNode(i, { ...n, speaker: e.target.value })} /></label>
            {nodes.length > 1 && <button className="chip-x" aria-label={t('common.remove')} onClick={() => { rk.drop('nodes', i); set('nodes', nodes.filter((_, j) => j !== i)); }}>×</button>}
          </div>
          <textarea value={n.text} maxLength={1200} aria-label={t('field.text')} onChange={(e) => setNode(i, { ...n, text: e.target.value })} />
          {(n.options ?? []).map((o, k) => (
            <div key={rk.keys(`options:${nkeys[i]}`, (n.options ?? []).length)[k]} className="sub-card" data-testid="dlg-option">
              <div className="row">
                <input value={o.id} aria-label={t('field.option_id')} className="short" data-testid="dlg-option-id" onChange={(e) => setOpt(i, k, { ...o, id: e.target.value })} />
                <input className="grow" value={o.text} maxLength={300} aria-label={t('field.text')} onChange={(e) => setOpt(i, k, { ...o, text: e.target.value })} />
                <label className="inline"><span>{t('field.next')}</span><EnumSelect list={ids} optional value={o.next} onChange={(v) => setOpt(i, k, { ...o, next: v })} /></label>
                <button className="chip-x" aria-label={t('common.remove')} onClick={() => { rk.drop(`options:${nkeys[i]}`, k); setNode(i, { ...n, options: (n.options ?? []).filter((_, j) => j !== k) }); }}>×</button>
              </div>
              <CheckEditor value={o.check} optional onChange={(v) => {
                const r = withCheck(o, v);
                // the server refuses «after a failed check» without a check: it goes with the check, and the author is told
                if (r.clearedFailNext) showToast(t('ws.dialogue.fail_next_cleared', { id: o.id }));
                setOpt(i, k, r.option);
              }} />
              {o.check && (
                <label className="inline" data-testid={`opt-fail-next-${o.id}`}>
                  <span>{t('field.fail_next')}</span>
                  <EnumSelect list={ids} optional value={o.fail_next} onChange={(v) => setOpt(i, k, { ...o, fail_next: v })} label={t('field.fail_next')} testId={`fail-next-${o.id}`} />
                </label>
              )}
              <ConditionEditor value={o.condition} onChange={(v) => setOpt(i, k, withCondition(o, v))} />
              {o.condition?.has_item && (
                <label className="toggle" data-testid={`opt-give-${o.id}`}>
                  <input type="checkbox" checked={givesItem(o)} onChange={(e) => setOpt(i, k, withGive(o, e.target.checked))} data-testid={`give-${o.id}`} />
                  {' '}{t('ws.dialogue.give')}
                  <span className="caption"> — {t(givesItem(o) ? 'ws.dialogue.give_on' : 'ws.dialogue.give_off')}</span>
                </label>
              )}
              <div className="muted">{t('field.ops')}</div>
              <OpsEditor value={o.ops} onChange={(v) => setOpt(i, k, { ...o, ops: v })} />
              {o.check && <><div className="muted">{t('field.fail_ops')}</div><OpsEditor value={o.fail_ops} onChange={(v) => setOpt(i, k, { ...o, fail_ops: v })} /></>}
            </div>
          ))}
          <button className="link" data-testid={`add-option-${n.id}`} onClick={() => setNode(i, { ...n, options: [...(n.options ?? []), { id: newOptionId(n.options), text: '', next: null, ops: [] }] })}>{t('ws.add_option')}</button>
        </div>
      ))}
      <button className="link" onClick={() => set('nodes', [...nodes, { id: newNodeId(nodes), speaker: '', text: '', options: [] }])}>{t('ws.add_node')}</button>
    </div>
  );
}

export function QueryEditor({ value, onChange }: { value: unknown; onChange: (v: GroupQuery | null) => void }) {
  const t = useT();
  const q = value as GroupQuery | null | undefined;
  if (!q) return <button className="link" onClick={() => onChange({ kinds: [], subtypes: [], tags_all: [], setting: null })}>{t('ws.add_query')}</button>;
  return (
    <div className="sub-card">
      <label className="inline"><span>{t('field.kinds')}</span><StrList value={q.kinds} onChange={(v) => onChange({ ...q, kinds: v })} /></label>
      <label className="inline"><span>{t('field.subtypes')}</span><StrList value={q.subtypes} onChange={(v) => onChange({ ...q, subtypes: v })} /></label>
      <label className="inline"><span>{t('field.tags_all')}</span><StrList value={q.tags_all} onChange={(v) => onChange({ ...q, tags_all: v })} /></label>
      <button className="link danger-text" onClick={() => onChange(null)}>{t('ws.remove_query')}</button>
    </div>
  );
}

/** Media are attached in the content card's «Медиа и состояния» section (upload / local pack, per slot), never as raw ids. */
function MediaNote() {
  const t = useT();
  return <span className="caption">{t('d4.media.elsewhere')}</span>;
}

// ------------------------------------------------------------------ dispatcher

export function FieldEditor({ spec, def, set }: { spec: FieldSpec; def: Rec; set: (name: string, v: unknown) => void }) {
  const t = useT();
  const id = useId();
  const v = def[spec.name];
  const on: SetFn = (x) => set(spec.name, x);
  const testId = `f-${spec.name}`;
  switch (spec.k) {
    case 'text':
      if (spec.multiline) return <textarea id={id} value={String(v ?? '')} maxLength={spec.max} onChange={(e) => on(e.target.value)} data-testid={testId} aria-label={t(`field.${spec.name}`)} />;
      return (
        <>
          <input id={id} value={String(v ?? '')} maxLength={spec.max} pattern={spec.pattern} list={spec.suggestions ? `${id}-l` : undefined} onChange={(e) => on(e.target.value)} data-testid={testId} aria-label={t(`field.${spec.name}`)} />
          {spec.suggestions && <datalist id={`${id}-l`}>{spec.suggestions.map((s) => <option key={s} value={s}>{t(`enum.enemy_subtype.${s}`)}</option>)}</datalist>}
        </>
      );
    case 'int': return <NumberField id={id} value={v as number} min={spec.min} max={spec.max} onChange={on} testId={testId} label={t(`field.${spec.name}`)} />;
    case 'float': return <NumberField id={id} value={v as number} min={spec.min} max={spec.max} step={spec.stepBy ?? 0.1} onChange={on} testId={testId} label={t(`field.${spec.name}`)} />;
    case 'bool': return <Toggle value={v} onChange={on} label={t(`field.${spec.name}.on`)} testId={testId} />;
    case 'enum': return <EnumSelect id={id} list={spec.list} value={v} optional={spec.optional} onChange={on} testId={testId} label={t(`field.${spec.name}`)} />;
    case 'enumList': {
      const list = Array.isArray(v) ? (v as string[]) : [];
      return (
        <div className="row" data-testid={testId}>
          {ENUMS[spec.list].map((x) => (
            <Toggle key={x} value={list.includes(x)} label={t(`enum.${spec.list}.${x}`)} onChange={(c) => on(c ? [...list, x] : list.filter((y) => y !== x))} />
          ))}
        </div>
      );
    }
    case 'ref': return <RefSelect id={id} kinds={spec.kinds} purpose={spec.purpose} value={v} optional={spec.optional} onChange={on} testId={testId} label={t(`field.${spec.name}`)} />;
    case 'refList': return <RefList kinds={spec.kinds} purpose={spec.purpose} value={v} onChange={on} testId={testId} />;
    case 'stats': return <Stats value={v} min={spec.min} max={spec.max} all={spec.all} onChange={on} />;
    case 'ops': return <OpsEditor value={v} onChange={on} testId={testId} />;
    case 'check': return <CheckEditor value={v} optional={spec.optional} onChange={on} />;
    case 'attack': return <AttackEditor value={v} optional={spec.optional} onChange={on} testId={testId} />;
    case 'body': return <BodyEditor value={v} optional={spec.optional} onChange={on} />;
    case 'behaviour': return <BehaviourEditor value={v} onChange={on} />;
    case 'interactions': return <InteractionsEditor value={v} onChange={on} states={Array.isArray(def.states) ? (def.states as string[]) : ['default']} />;
    case 'states': return <StatesEditor def={def} set={set} />;
    case 'effect': return <EffectEditor value={v} onChange={on} />;
    case 'dialogue': return <DialogueEditor def={def} set={set} />;
    case 'members': return <MembersEditor value={v} onChange={on} />;
    case 'objective': return <ObjectiveEditor value={v} onChange={on} />;
    case 'strList': return <StrList value={v} onChange={on} max={spec.max} testId={testId} label={t(`field.${spec.name}`)} />;
    case 'query': return <QueryEditor value={v} onChange={on} />;
    case 'media': return <MediaNote />;
  }
}
