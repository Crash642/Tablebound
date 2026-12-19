/**
 * Autobalance in the content card (POST /api/v2/autobalance — the single server function):
 * - «Подобрать значения»: a request in human terms (role + difficulty, tier + desired property +
 *   real counterweights, a risk, the event's ops...) → concrete values with Russian explanations,
 *   allowed alternatives, or a refusal with its reason. Values are applied only on click.
 * - live assessment of the current draft (budget / threat / impact, verdict, issues) recalculated
 *   while the author edits, with the server's suggested correction when it has one.
 * Nothing is computed here: every number comes from the server.
 */
import { useEffect, useState } from 'react';
import type { AutobalanceAssessment, AutobalanceProposal } from '../../api/v2';
import { v2 } from '../../api/v2';
import { STATS, type Definition, type Kind } from '../../api/types';
import { describeError, isMissing, NotAvailable } from '../../app/ui';
import { useT } from '../../i18n';
import { RefSelect } from '../forms/fields';
import { BALANCED_KINDS } from '../../api/schema';
import { IssueList } from './IssueList';

type Rec = Record<string, unknown>;

/** Kinds the server's autobalance supports (app.game.autobalance.SUPPORTED_KINDS). */
export const AUTOBALANCE_KINDS: Kind[] = BALANCED_KINDS;

type Opt = { v: string; label: string };
type ReqField =
  | { key: string; k: 'select'; opts: (t: (k: string) => string) => Opt[]; optional?: boolean }
  | { key: string; k: 'int'; min: number; max: number }
  | { key: string; k: 'multi'; opts: (t: (k: string) => string) => Opt[] }
  | { key: string; k: 'ref'; kinds: Kind[] }
  | { key: string; k: 'text' };

const list = (vals: readonly string[], prefix: string) => (t: (k: string) => string) => vals.map((v) => ({ v, label: t(`${prefix}.${v}`) }));
const TIERS = ['common', 'fine', 'masterwork'];
const STAT_OPTS = list(STATS, 'enum.stat');

const REQUEST: Record<string, ReqField[]> = {
  enemy: [
    { key: 'role', k: 'select', opts: list(['minion', 'brute', 'skirmisher', 'archer', 'caster', 'support', 'elite', 'boss'], 'enum.enemy_role') },
    { key: 'difficulty', k: 'select', opts: list(['easy', 'standard', 'hard'], 'ab.edifficulty') },
    { key: 'range', k: 'int', min: 1, max: 12 },
    { key: 'on_hit_effect', k: 'ref', kinds: ['effect'] },
  ],
  weapon: [
    { key: 'category', k: 'select', opts: list(['melee', 'ranged', 'magic'], 'enum.weapon_category') },
    { key: 'tier', k: 'select', opts: list(TIERS, 'ab.tier') },
    { key: 'properties.damage', k: 'int', min: -3, max: 8 },
    { key: 'properties.accuracy', k: 'int', min: -4, max: 4 },
    { key: 'properties.range', k: 'int', min: -5, max: 8 },
    { key: 'properties.on_hit_effect', k: 'ref', kinds: ['effect'] },
    { key: 'counterweights', k: 'multi', opts: list(['two_handed', 'heavy', 'accuracy', 'damage'], 'ab.cw') },
  ],
  gear: [
    { key: 'slot', k: 'select', opts: list(['armor', 'shield', 'accessory'], 'enum.gear_slot') },
    { key: 'tier', k: 'select', opts: list(TIERS, 'ab.tier') },
    { key: 'properties.defense', k: 'int', min: -3, max: 6 },
    { key: 'properties.movement', k: 'int', min: -3, max: 2 },
    { key: 'counterweights', k: 'multi', opts: (t) => [...list(['movement', 'defense'], 'ab.cw')(t), ...STAT_OPTS(t)] },
  ],
  consumable: [
    { key: 'tier', k: 'select', opts: list(TIERS, 'ab.tier') },
    { key: 'properties.heal', k: 'int', min: 0, max: 20 },
    { key: 'properties.effect', k: 'ref', kinds: ['effect'] },
    { key: 'risk.check', k: 'select', optional: true, opts: list(['trivial', 'easy', 'normal', 'hard', 'very_hard', 'heroic'], 'enum.difficulty') },
    { key: 'risk.stat', k: 'select', optional: true, opts: STAT_OPTS },
    { key: 'risk.damage_on_fail', k: 'int', min: 0, max: 20 },
    { key: 'risk.effect_on_fail', k: 'ref', kinds: ['effect'] },
  ],
  event: [
    { key: 'category', k: 'select', opts: list(['positive', 'negative', 'neutral', 'story'], 'enum.event_category') },
  ],
  effect: [
    { key: 'canonical', k: 'text' },
    { key: 'polarity', k: 'select', opts: list(['debuff', 'buff'], 'enum.polarity') },
    { key: 'mode', k: 'select', opts: list(['modifier', 'periodic', 'instant', 'control'], 'enum.effect_mode') },
    { key: 'strength', k: 'select', opts: list(['minor', 'moderate', 'strong', 'severe', 'extreme'], 'ab.strength') },
    { key: 'duration', k: 'int', min: 0, max: 10 },
    { key: 'field', k: 'select', optional: true, opts: (t) => [...list(['damage_mod', 'defense_mod', 'movement_mod'], 'ab.field')(t), ...STAT_OPTS(t)] },
    { key: 'control', k: 'select', optional: true, opts: list(['stun', 'root', 'silence'], 'enum.control') },
    { key: 'severity', k: 'select', optional: true, opts: list(['light', 'normal', 'heavy'], 'ab.severity') },
  ],
};

function getAt(o: Rec, path: string): unknown {
  return path.split('.').reduce<unknown>((x, k) => (x && typeof x === 'object' ? (x as Rec)[k] : undefined), o);
}
function setAt(o: Rec, path: string, v: unknown): Rec {
  const [head, ...rest] = path.split('.');
  if (!rest.length) {
    const copy = { ...o };
    if (v === undefined || v === null || v === '' || (Array.isArray(v) && !v.length)) delete copy[head];
    else copy[head] = v;
    return copy;
  }
  const inner = setAt((o[head] as Rec) ?? {}, rest.join('.'), v);
  const copy = { ...o };
  if (Object.keys(inner).length) copy[head] = inner;
  else delete copy[head];
  return copy;
}

/** The starting request, taken from what the draft already says. */
export function initialRequest(def: Definition): Rec {
  const d = def as Rec;
  const effect = (d.effect ?? {}) as Rec;
  switch (def.kind) {
    case 'enemy': return { role: d.role ?? 'minion', difficulty: 'standard' };
    case 'weapon': return { category: d.category ?? 'melee', tier: 'common' };
    case 'gear': return { slot: d.slot ?? 'armor', tier: 'common' };
    case 'consumable': return { tier: 'common', properties: { heal: 5 } };
    case 'event': return { category: d.category ?? 'neutral' };
    case 'effect': return { canonical: effect.canonical ?? '', polarity: effect.polarity ?? 'debuff', mode: effect.mode ?? 'modifier', strength: 'moderate', duration: 2 };
    default: return {};
  }
}

/** Fields the server takes from the draft itself rather than from the form. */
function withDraft(def: Definition, req: Rec): Rec {
  const d = def as Rec;
  const out = { ...req };
  if (def.kind === 'enemy') {
    if (typeof d.subtype === 'string' && d.subtype) out.subtype = d.subtype;
    const atk = ((d.body as Rec | undefined)?.attacks as Rec[] | undefined)?.[0];
    if (typeof atk?.name === 'string' && atk.name) out.attack_name = atk.name;
  }
  if (def.kind === 'weapon') {
    const name = (d.attack as Rec | undefined)?.name;
    if (typeof name === 'string' && name) out.attack_name = name;
  }
  if (def.kind === 'event') out.ops = d.ops ?? [];
  return out;
}

function RequestForm({ kind, req, setReq }: { kind: Kind; req: Rec; setReq: (r: Rec) => void }) {
  const t = useT();
  return (
    <div className="grid" data-testid="ab-request">
      {(REQUEST[kind] ?? []).map((f) => {
        const id = `ab-${f.key.replace(/\./g, '-')}`;
        const v = getAt(req, f.key);
        return (
          <label key={f.key} className="field" htmlFor={id}>
            <span>{t(`ab.req.${f.key}`)}</span>
            {f.k === 'select' && (
              <select id={id} data-testid={id} value={typeof v === 'string' ? v : ''} onChange={(e) => setReq(setAt(req, f.key, e.target.value || undefined))}>
                {f.optional && <option value="">{t('common.none')}</option>}
                {f.opts(t).map((o) => <option key={o.v} value={o.v}>{o.label}</option>)}
              </select>
            )}
            {f.k === 'int' && (
              <input id={id} data-testid={id} type="number" min={f.min} max={f.max} value={typeof v === 'number' ? v : ''}
                onChange={(e) => setReq(setAt(req, f.key, e.target.value === '' ? undefined : Number(e.target.value)))} />
            )}
            {f.k === 'text' && (
              <input id={id} data-testid={id} value={typeof v === 'string' ? v : ''} pattern="[a-z_]{1,32}" onChange={(e) => setReq(setAt(req, f.key, e.target.value))} />
            )}
            {f.k === 'ref' && <RefSelect id={id} testId={id} kinds={f.kinds} value={v} optional onChange={(x) => setReq(setAt(req, f.key, x ?? undefined))} />}
            {f.k === 'multi' && (
              <span className="chips" id={id}>
                {f.opts(t).map((o) => {
                  const cur = Array.isArray(v) ? (v as string[]) : [];
                  const on = cur.includes(o.v);
                  return (
                    <label key={o.v} className="chip">
                      <input type="checkbox" checked={on} data-testid={`${id}-${o.v}`}
                        onChange={() => setReq(setAt(req, f.key, on ? cur.filter((x) => x !== o.v) : [...cur, o.v]))} />
                      {o.label}
                    </label>
                  );
                })}
              </span>
            )}
          </label>
        );
      })}
      {kind === 'event' && <p className="caption field full">{t('ab.event_ops_hint')}</p>}
    </div>
  );
}

function applyAlternative(req: Rec, alt: Rec): Rec {
  let out = { ...req };
  for (const [k, v] of Object.entries(alt)) {
    if (k === 'add_counterweight') {
      const cur = Array.isArray(out.counterweights) ? (out.counterweights as string[]) : [];
      if (!cur.includes(String(v))) out.counterweights = [...cur, String(v)];
    } else out = { ...out, [k]: v && typeof v === 'object' && !Array.isArray(v) ? { ...((out[k] as Rec) ?? {}), ...(v as Rec) } : v };
  }
  return out;
}

function altLabel(t: ReturnType<typeof useT>, alt: Rec): string {
  return Object.entries(alt).map(([k, v]) => {
    if (k === 'add_counterweight') return t('ab.alt.add_counterweight', { value: t(`ab.cw.${String(v)}`) });
    const label = k === 'tier' ? t(`ab.tier.${String(v)}`) : k === 'difficulty' ? t(`ab.edifficulty.${String(v)}`) : typeof v === 'object' ? JSON.stringify(v) : String(v);
    return `${t(`ab.req.${k}`)}: ${label}`;
  }).join(', ');
}

/** Proposed / corrected values as the reference's value cards (label + big number), never raw JSON. */
function flatten(v: unknown, path: string[] = []): { path: string[]; value: string | number | boolean }[] {
  if (v === null || v === undefined) return [];
  if (typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean') return [{ path, value: v }];
  if (Array.isArray(v)) {
    if (v.every((x) => typeof x !== 'object')) return [{ path, value: v.join(', ') }];
    return v.flatMap((x, i) => flatten(x, [...path, String(i)]));
  }
  return Object.entries(v as Rec).flatMap(([k, x]) => flatten(x, [...path, k]));
}

function valueLabel(t: ReturnType<typeof useT>, path: string[]): string {
  const named = path.filter((p) => !/^\d+$/.test(p));
  const last = named[named.length - 1] ?? '';
  const one = (k: string) => {
    for (const key of [`stat.${k}`, `field.${k}`, `ab.req.${k}`, `d4.bal.${k}`]) {
      const v = t(key);
      if (v !== key) return v;
    }
    return k.replaceAll('_', ' ');
  };
  const parent = named.length > 1 ? named[named.length - 2] : '';
  return parent && !['body', 'stats', 'effect', 'properties'].includes(parent) ? `${one(parent)} · ${one(last)}` : one(last);
}

function valueText(t: ReturnType<typeof useT>, path: string[], v: string | number | boolean): string {
  if (typeof v === 'boolean') return v ? t('d4.bal.yes') : t('d4.bal.no');
  if (typeof v === 'number') return String(v);
  const last = path.filter((p) => !/^\d+$/.test(p)).pop() ?? '';
  for (const key of [`enum.${last}.${v}`, `enum.enemy_role.${v}`, `enum.behaviour_profile.${v}`, `enum.stat.${v}`, `enum.weapon_category.${v}`, `enum.gear_slot.${v}`, `enum.effect_mode.${v}`, `enum.polarity.${v}`]) {
    const x = t(key);
    if (x !== key) return x;
  }
  return v;
}

function ValueCards({ values, testId }: { values: Rec; testId?: string }) {
  const t = useT();
  const cells = flatten(values).filter((c) => c.path[c.path.length - 1] !== 'name' && c.path[0] !== 'weights' && !c.path.includes('weights'));
  if (!cells.length) return null;
  return (
    <div className="grid" data-testid={testId}>
      {cells.map((c) => (
        <div key={c.path.join('.')} className="card">
          <span className="caption">{valueLabel(t, c.path)}</span>
          <div style={{ fontSize: 22 }} className="num">{valueText(t, c.path, c.value)}</div>
        </div>
      ))}
    </div>
  );
}

function Propose({ def, onApply }: { def: Definition; onApply: (values: Rec) => void }) {
  const t = useT();
  const [req, setReq] = useState<Rec>(() => initialRequest(def));
  const [res, setRes] = useState<AutobalanceProposal | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [applied, setApplied] = useState(false);
  const run = async (r: Rec = req) => {
    setBusy(true);
    setApplied(false);
    try {
      setRes(await v2.autobalance.propose(def.kind, withDraft(def, r)));
      setErr(null);
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="stack">
      <RequestForm kind={def.kind} req={req} setReq={setReq} />
      <div className="row wrap">
        <button type="button" onClick={() => void run()} disabled={busy} data-testid="ab-propose">{t('ab.propose')}</button>
        <span className="caption grow">{t('ab.propose_hint')}</span>
      </div>
      {err != null && (isMissing(err) ? <NotAvailable error={err} /> : <div className="notice error" role="alert">{describeError(err)}</div>)}
      {res && (
        <div className={`stack ${res.ok ? 'ok' : 'warn'}`} data-testid="ab-proposal">
          <div className={`notice${res.ok ? '' : ' warning'}`}>
            <b>{res.ok ? t('ab.proposal_ok') : t('ab.proposal_refused', { reason: res.refusal_text ?? res.refusal_code ?? '' })}</b>
            {res.explanation.length > 0 && <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>{res.explanation.map((x, i) => <li key={i}>{x}</li>)}</ul>}
          </div>
          {res.ok && <ValueCards values={res.values} testId="ab-values" />}
          {res.alternatives.length > 0 && (
            <div className="row wrap">
              <span className="caption">{t('ab.alternatives')}</span>
              {res.alternatives.map((a, i) => (
                <button key={i} type="button" className="small" data-testid="ab-alternative" onClick={() => { const r = applyAlternative(req, a); setReq(r); void run(r); }}>{altLabel(t, a)}</button>
              ))}
            </div>
          )}
          <p className="caption">{t('d4.bal.apply_note')}</p>
          {res.ok && Object.keys(res.values).length > 0 && (
            <button type="button" className="primary" disabled={applied} onClick={() => { onApply(res.values); setApplied(true); }} data-testid="apply-balance">
              {applied ? t('d4.bal.applied') : t('d4.bal.apply')}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function Assessment({ def, onApply }: { def: Definition; onApply: (values: Rec) => void }) {
  const t = useT();
  const [res, setRes] = useState<AutobalanceAssessment | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const key = JSON.stringify(def);
  useEffect(() => {
    let live = true;
    const timer = window.setTimeout(() => {
      // a draft without id/name yet is still assessed on its mechanics (placeholders only for the dry assessment)
      v2.autobalance.evaluate({ ...def, id: def.id || `${def.kind}.draft`, name: def.name.trim() || '-' }).then((r) => { if (live) { setRes(r); setErr(null); } }, (e) => live && setErr(e));
    }, 400); // recalculated while the draft changes
    return () => { live = false; window.clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  if (err != null) return isMissing(err) ? <NotAvailable error={err} /> : <div className="notice error">{describeError(err)}</div>;
  if (!res) return <p className="caption">{t('common.loading')}</p>;
  const tone = res.verdict === 'ok' ? '' : res.verdict === 'out_of_range' || res.verdict === 'refused' ? ' error' : ' warning';
  return (
    <div className={`notice${tone} stack`} style={{ gap: 6 }} data-testid="autobalance">
      <div className="row wrap">
        <b data-testid="ab-verdict" data-verdict={res.verdict}>{t(`ab.verdict.${res.verdict}`)}</b>
        {res.threat != null && <span>{t('ws.balance.threat', { value: res.threat })}</span>}
        {res.impact != null && <span>{t('ab.impact', { value: res.impact })}</span>}
      </div>
      {res.explanation.length > 0 && <ul style={{ margin: 0, paddingLeft: 18 }}>{res.explanation.map((x, i) => <li key={i}>{x}</li>)}</ul>}
      {res.issues.length > 0 && <IssueList issues={res.issues} />}
      {res.proposal && Object.keys(res.proposal).length > 0 && res.verdict !== 'ok' && (
        <>
          <ValueCards values={res.proposal} />
          <button type="button" className="primary" onClick={() => onApply(res.proposal!)} data-testid="ab-apply-fix">{t('d4.bal.apply_fix')}</button>
        </>
      )}
    </div>
  );
}

/** Balance block: what it is, request → proposal (open by default while creating) and the live assessment. */
export function BalancePanel({ def, onApply, proposeOpen }: { def: Definition; onApply: (values: Rec) => void; proposeOpen: boolean }) {
  const t = useT();
  const [open, setOpen] = useState(proposeOpen);
  if (!AUTOBALANCE_KINDS.includes(def.kind)) return <p className="caption">{t('ab.not_applicable')}</p>;
  return (
    <div className="stack" data-testid="balance-panel">
      <div className="explainbox">{t(`d4.bal.lead.${def.kind}`)}</div>
      {open ? <Propose def={def} onApply={onApply} /> : <button type="button" onClick={() => setOpen(true)} data-testid="ab-open">{t('ab.open_propose')}</button>}
      <h4>{t('ab.assessment')}</h4>
      <Assessment def={def} onApply={onApply} />
    </div>
  );
}
