/**
 * Creation = one card, one clear next step (type/role → mechanics → autobalance → description/media
 * → states/actions → groups/tags → check/save). Editing = ONE card with every applicable field.
 * The same typed form feeds the same server validator for manual, procedural and AI paths.
 */
import { useEffect, useMemo, useState } from 'react';
import { ApiError } from '../../api/http';
import { BALANCED_KINDS, blankDefinition, fieldsOf, stepsOf, subtypeOf, type FieldSpec, type Step } from '../../api/schema';
import { KINDS, type Definition, type Kind } from '../../api/types';
import { v2, type AutobalanceResult, type ValidationReport, type WhereUsed } from '../../api/v2';
import { navigate } from '../../app/router';
import { describeError, isMissing, Labeled, NotAvailable } from '../../app/ui';
import { useT } from '../../i18n';
import { FieldEditor } from '../forms/fields';
import { invalidateLibrary } from '../libraryIndex';
import { newId } from '../ids';

type Rec = Record<string, unknown>;

/** Which field an API error is about (uniqueness errors land on the name input). */
function errorField(e: unknown): string | null {
  if (!(e instanceof ApiError)) return null;
  if (/name/.test(e.code)) return 'name';
  if (typeof e.params.field === 'string' && e.params.field) {
    const parts = e.params.field.replace(/^body\./, '').split('.');
    if ((KINDS as readonly string[]).includes(parts[0]) && parts.length > 1) parts.shift(); // discriminated union tag
    return parts[0];
  }
  return null;
}

export const KIND_GROUPS: { id: string; kinds: Kind[] }[] = [
  { id: 'characters', kinds: ['class', 'hero_template', 'npc', 'enemy'] },
  { id: 'items', kinds: ['weapon', 'gear', 'consumable', 'tool', 'item'] },
  { id: 'world', kinds: ['world_object'] },
  { id: 'powers', kinds: ['ability', 'effect'] },
  { id: 'story', kinds: ['event', 'encounter', 'quest', 'dialogue'] },
  { id: 'links', kinds: ['group'] },
];

export function KindPicker({ onPick }: { onPick: (k: Kind) => void }) {
  const t = useT();
  return (
    <div className="kind-picker" data-testid="kind-picker">
      <h2>{t('ws.create.choose_kind')}</h2>
      {KIND_GROUPS.map((g) => (
        <section key={g.id}>
          <h3>{t(`ws.kind_group.${g.id}`)}</h3>
          <div className="mode-grid">
            {g.kinds.map((k) => (
              <button key={k} className="mode-card" onClick={() => onPick(k)} data-testid={`kind-${k}`}>
                <strong>{t(`kind.${k}`)}</strong>
                <span className="muted">{t(`kind.${k}.hint`)}</span>
              </button>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

function Fields({ list, def, set, errors, onSuggest }: { list: FieldSpec[]; def: Rec; set: (n: string, v: unknown) => void; errors: Record<string, string>; onSuggest?: () => void }) {
  const t = useT();
  return (
    <>
      {list.map((f) => (
        <Labeled key={f.name} label={t(`field.${f.name}`)} hint={t(`field.${f.name}.hint`) !== `field.${f.name}.hint` ? t(`field.${f.name}.hint`) : undefined} error={errors[f.name]}>
          <div className="row nowrap">
            <div className="grow"><FieldEditor spec={f} def={def} set={set} /></div>
            {f.name === 'name' && onSuggest && <button onClick={onSuggest} data-testid="suggest-name">{t('ws.suggest_name')}</button>}
          </div>
        </Labeled>
      ))}
    </>
  );
}

function useDraft(initial: Definition | null) {
  const [def, setDef] = useState<Definition | null>(initial);
  const [dirty, setDirty] = useState(false);
  const set = (name: string, v: unknown) => {
    setDef((d) => (d ? { ...d, [name]: v } : d));
    setDirty(true);
  };
  return { def, setDef, dirty, setDirty, set };
}

function useSuggest(def: Definition | null, setDef: (fn: (d: Definition | null) => Definition | null) => void, setErr: (e: Record<string, string>) => void) {
  const t = useT();
  return async (force: boolean) => {
    if (!def || (!force && def.name)) return;
    try {
      const name = await v2.library.suggestName(def.kind, { subtype: subtypeOf(def), role: typeof def.role === 'string' ? def.role : undefined });
      // an automatic suggestion never overwrites what the author typed meanwhile
      if (name) setDef((d) => (d && (force || !d.name) ? { ...d, name } : d));
      else if (force) setErr({ name: t('ws.suggest_none') });
    } catch (e) {
      if (force) setErr({ name: isMissing(e) ? t('ws.suggest_missing') : describeError(e) });
    }
  };
}

// ------------------------------------------------------------------ creation

export function CreateDefinition({ kind, returnTo }: { kind: Kind | null; returnTo: string | null }) {
  const t = useT();
  const { def, setDef, set } = useDraft(kind ? blankDefinition(kind, t('ws.attack_default')) : null);
  const [step, setStep] = useState(0);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [general, setGeneral] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<ValidationReport | null | 'missing'>(null);
  const suggest = useSuggest(def, setDef, setErrors);

  if (!def) {
    return <KindPicker onPick={(k) => { setDef(blankDefinition(k, t('ws.attack_default'))); setStep(0); navigate(`/workshop/content/new?kind=${k}${returnTo ? `&return=${encodeURIComponent(returnTo)}` : ''}`, true); }} />;
  }
  const steps = stepsOf(def.kind, true);
  const current: Step = steps[Math.min(step, steps.length - 1)];
  const fields = fieldsOf(def.kind).filter((f) => f.step === current);
  const go = (i: number) => {
    setStep(i);
    setGeneral(null);
    if (steps[i] === 'describe') void suggest(false);
  };

  const save = async () => {
    setBusy(true);
    setErrors({});
    setGeneral(null);
    try {
      const body = { ...def, id: def.id || newId(def.kind, def.name) };
      const saved = await v2.library.create(body);
      invalidateLibrary();
      const id = saved?.id ?? body.id;
      navigate(returnTo ? withCreated(returnTo, id) : `/workshop/content/${encodeURIComponent(id)}?created=1`);
    } catch (e) {
      const f = errorField(e);
      if (f) {
        setErrors({ [f]: describeError(e) });
        const at = steps.findIndex((s) => fieldsOf(def.kind).some((x) => x.step === s && x.name === f));
        if (at >= 0 && at !== step) setStep(at);
      } else setGeneral(describeError(e));
    } finally {
      setBusy(false);
    }
  };

  const check = async () => {
    try {
      setReport(await v2.library.validate({ ...def, id: def.id || newId(def.kind, def.name) }));
    } catch (e) {
      if (isMissing(e)) setReport('missing');
      else setGeneral(describeError(e));
    }
  };

  return (
    <div className="def-card" data-testid="create-card">
      <header className="def-head">
        <span className="pill">{t(`kind.${def.kind}`)}</span>
        <h2>{def.name || t('ws.create.untitled')}</h2>
      </header>
      <ol className="stepper" aria-label={t('ws.create.steps')}>
        {steps.map((s, i) => (
          <li key={s} className={i === step ? 'on' : i < step ? 'done' : ''}>
            <button className="link" onClick={() => go(i)} aria-current={i === step ? 'step' : undefined}>{i + 1}. {t(`ws.step.${s}`)}</button>
          </li>
        ))}
      </ol>
      <section className="step-body" data-testid={`step-${current}`}>
        <p className="muted">{t(`ws.step.${current}.hint`)}</p>
        {current === 'balance' && <BalancePanel def={def} onApply={(p) => setDef({ ...def, ...p } as Definition)} />}
        {current === 'review' ? (
          <ReviewPanel def={def} report={report} onCheck={check} />
        ) : (
          <Fields list={fields} def={def} set={set} errors={errors} onSuggest={current === 'describe' ? () => void suggest(true) : undefined} />
        )}
        {general && <div className="notice err" role="alert" data-testid="save-error">{general}</div>}
      </section>
      <footer className="def-foot">
        <button onClick={() => (step === 0 ? navigate(returnTo ?? '/workshop/content') : go(step - 1))}>{step === 0 ? t('common.cancel') : t('common.back')}</button>
        <span className="grow" />
        {current !== 'review'
          ? <button className="primary" onClick={() => go(step + 1)} data-testid="step-next">{t('common.next')}</button>
          : <button className="primary" disabled={busy || !def.name.trim()} onClick={save} data-testid="save-new">{t('ws.save_new')}</button>}
      </footer>
    </div>
  );
}

function withCreated(url: string, id: string): string {
  const u = new URL(url, location.origin);
  u.searchParams.set('created', id);
  return u.pathname + u.search;
}

function ReviewPanel({ def, report, onCheck }: { def: Definition; report: ValidationReport | null | 'missing'; onCheck: () => void }) {
  const t = useT();
  const missingName = !def.name.trim();
  return (
    <div className="col">
      <dl className="summary">
        <dt>{t('field.name')}</dt><dd>{def.name || '—'}</dd>
        <dt>{t('field.kind')}</dt><dd>{t(`kind.${def.kind}`)}</dd>
        {subtypeOf(def) && <><dt>{t('field.subtype')}</dt><dd>{subtypeOf(def)}</dd></>}
        <dt>{t('field.tags')}</dt><dd>{(def.tags ?? []).join(', ') || '—'}</dd>
      </dl>
      {missingName && <div className="notice warn">{t('ws.name_required')}</div>}
      <div className="row">
        <button onClick={onCheck} data-testid="validate-def">{t('ws.validate')}</button>
        <span className="muted">{t('ws.validate_hint')}</span>
      </div>
      {report === 'missing' && <NotAvailable what="/api/v2/library/validate" />}
      {report && report !== 'missing' && <IssueList issues={report.issues} />}
    </div>
  );
}

export function IssueList({ issues, onOpen }: { issues: ValidationReport['issues']; onOpen?: (i: ValidationReport['issues'][number]) => void }) {
  const t = useT();
  if (!issues.length) return <div className="notice ok">{t('ws.no_issues')}</div>;
  const order = { error: 0, warning: 1, ok: 2 } as const;
  return (
    <ul className="issues" data-testid="issues">
      {[...issues].sort((a, b) => order[a.level] - order[b.level]).map((i, n) => (
        <li key={n} className={`issue ${i.level}`}>
          <span className={`pill ${i.level === 'error' ? 'offline' : i.level === 'warning' ? 'warn' : 'ok'}`}>{t(`issue.${i.level}`)}</span>
          {onOpen && (i.scene || i.ref)
            ? <button className="link" onClick={() => onOpen(i)} data-testid="issue-open">{i.message}</button>
            : <span>{i.message}</span>}
          <span className="muted"> {i.code}{i.scene ? ` · ${i.scene}` : ''}{i.ref ? ` · ${i.ref}` : ''}</span>
        </li>
      ))}
    </ul>
  );
}

function BalancePanel({ def, onApply }: { def: Definition; onApply: (proposal: Rec) => void }) {
  const t = useT();
  const [res, setRes] = useState<AutobalanceResult | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const key = JSON.stringify(def);
  useEffect(() => {
    if (!BALANCED_KINDS.includes(def.kind)) return;
    const timer = window.setTimeout(() => {
      v2.autobalance(def).then((r) => { setRes(r); setErr(null); }, setErr);
    }, 400); // recalculated when the draft changes
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  if (err) return isMissing(err) ? <NotAvailable error={err} /> : <div className="notice err">{describeError(err)}</div>;
  if (!res) return <p className="muted">{t('common.loading')}</p>;
  return (
    <div className={`notice ${res.ok ? 'ok' : 'warn'}`} data-testid="autobalance">
      {res.ok ? t('ws.balance.ok') : t('ws.balance.refused', { reason: res.refusal ?? '' })}
      {res.threat !== undefined && <div>{t('ws.balance.threat', { value: res.threat })}</div>}
      {res.explanations?.length ? <ul>{res.explanations.map((x, i) => <li key={i}>{x}</li>)}</ul> : null}
      {res.proposal && Object.keys(res.proposal).length > 0 && <button onClick={() => onApply(res.proposal!)} data-testid="apply-balance">{t('ws.balance.apply')}</button>}
    </div>
  );
}

// ------------------------------------------------------------------ editing (one card)

export function EditDefinition({ id, justCreated }: { id: string; justCreated: boolean }) {
  const t = useT();
  const { def, setDef, dirty, setDirty, set } = useDraft(null);
  const [loadErr, setLoadErr] = useState<unknown>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(justCreated ? { kind: 'ok', text: t('ws.created') } : null);
  const [used, setUsed] = useState<WhereUsed[] | 'missing' | null>(null);
  const [busy, setBusy] = useState(false);
  const suggest = useSuggest(def, (fn) => { setDef(fn); setDirty(true); }, setErrors);

  useEffect(() => {
    setDef(null);
    setLoadErr(null);
    setUsed(null);
    v2.library.get(id).then((d) => { setDef(d); setDirty(false); }, setLoadErr);
  }, [id, setDef, setDirty]);

  const sections = useMemo(() => {
    if (!def) return [];
    const f = fieldsOf(def.kind);
    return stepsOf(def.kind, false).filter((s) => s !== 'review').map((s) => ({ step: s, fields: f.filter((x) => x.step === s) }));
  }, [def]);

  if (loadErr) return isMissing(loadErr) ? <NotAvailable error={loadErr} /> : <div className="notice err" role="alert">{describeError(loadErr)}</div>;
  if (!def) return <p className="muted">{t('common.loading')}</p>;

  const save = async () => {
    setBusy(true);
    setErrors({});
    setMsg(null);
    try {
      const saved = await v2.library.update(id, def, def.version);
      if (saved?.definition) setDef({ ...saved.definition, version: saved.version });
      setDirty(false);
      invalidateLibrary();
      setMsg({ kind: 'ok', text: t('ws.saved') });
    } catch (e) {
      const f = errorField(e);
      if (f) setErrors({ [f]: describeError(e) });
      setMsg({ kind: 'err', text: describeError(e) });
    } finally {
      setBusy(false);
    }
  };
  const clone = async () => {
    try {
      const c = await v2.library.clone(id);
      invalidateLibrary();
      navigate(`/workshop/content/${encodeURIComponent(c.id)}?created=1`);
    } catch (e) {
      setMsg({ kind: 'err', text: describeError(e) });
    }
  };
  const whereUsed = async () => {
    try {
      setUsed(await v2.library.whereUsed(id));
    } catch (e) {
      if (isMissing(e)) setUsed('missing');
      else setMsg({ kind: 'err', text: describeError(e) });
    }
  };
  const remove = async () => {
    if (!window.confirm(t('ws.delete_confirm', { name: def.name }))) return;
    try {
      await v2.library.remove(id);
      invalidateLibrary();
      navigate('/workshop/content');
    } catch (e) {
      setMsg({ kind: 'err', text: t('ws.delete_refused', { reason: describeError(e) }) });
      void whereUsed();
    }
  };

  return (
    <div className="def-card" data-testid="edit-card">
      <header className="def-head">
        <span className="pill">{t(`kind.${def.kind}`)}</span>
        <h2>{def.name}</h2>
        <span className="muted">{def.id} · v{def.version ?? 1}</span>
        {def.status && def.status !== 'supported' && <span className="pill warn">{t(`enum.def_status.${def.status}`)}</span>}
        <span className="grow" />
        <button onClick={clone} data-testid="clone">{t('ws.clone')}</button>
        <button onClick={whereUsed} data-testid="where-used">{t('ws.where_used')}</button>
        <button className="danger" onClick={remove} data-testid="delete">{t('common.delete')}</button>
      </header>
      {msg && <div className={`notice ${msg.kind}`} role="status" data-testid="card-msg">{msg.text}</div>}
      {used === 'missing' && <NotAvailable what="/api/v2/library/{id}/where-used" />}
      {Array.isArray(used) && (
        <div className="notice" data-testid="where-used-list">
          {used.length === 0 ? t('ws.not_used') : (
            <>
              <strong>{t('ws.used_in')}</strong>
              <ul>{used.map((u, i) => <li key={i}>{t(`usage.${u.kind}`)}: {u.name ?? u.id}{u.version ? ` v${u.version}` : ''}{u.detail ? ` — ${u.detail}` : ''}</li>)}</ul>
            </>
          )}
        </div>
      )}
      <div className="sections">
        {sections.map((s) => (
          <section key={s.step} className="card-section">
            <h3>{t(`ws.step.${s.step}`)}</h3>
            {s.step === 'balance' ? null : <Fields list={s.fields} def={def} set={set} errors={errors} onSuggest={s.step === 'describe' ? () => void suggest(true) : undefined} />}
          </section>
        ))}
        {BALANCED_KINDS.includes(def.kind) && (
          <section className="card-section">
            <h3>{t('ws.step.balance')}</h3>
            <BalancePanel def={def} onApply={(p) => { setDef({ ...def, ...p } as Definition); setDirty(true); }} />
          </section>
        )}
      </div>
      <footer className="def-foot sticky">
        <span className="muted">{dirty ? t('ws.unsaved') : t('ws.no_changes')}</span>
        <span className="grow" />
        <button className="primary" disabled={!dirty || busy} onClick={save} data-testid="save">{t('common.save')}</button>
      </footer>
    </div>
  );
}

export const isKind = (k: string | null): k is Kind => !!k && (KINDS as readonly string[]).includes(k);
