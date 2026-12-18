/**
 * Creation = one card, one clear next step (type/role → mechanics → autobalance → description/media
 * → states/actions → groups/tags → check/save). Editing = ONE card with every applicable field.
 * The same typed form feeds the same server validator for manual, procedural and AI paths.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { ApiError } from '../../api/http';
import { blankDefinition, fieldsOf, stepsOf, subtypeOf, type FieldSpec, type Step } from '../../api/schema';
import { KINDS, type Definition, type Kind } from '../../api/types';
import { v2, type LibraryValidation, type WhereUsed } from '../../api/v2';
import { navigate } from '../../app/router';
import { describeError, isMissing, Labeled, NotAvailable } from '../../app/ui';
import { useT } from '../../i18n';
import { FieldEditor } from '../forms/fields';
import { invalidateLibrary } from '../libraryIndex';
import { leaveSaved, useWork } from '../session';
import { newId } from '../ids';
import { AUTOBALANCE_KINDS, BalancePanel } from './balance';
import { IssueList } from './IssueList';

export { IssueList };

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
  const [report, setReport] = useState<LibraryValidation | null | 'missing'>(null);
  const suggest = useSuggest(def, setDef, setErrors);
  const touched = !!def && (!!def.name.trim() || step > 0);
  const saveRef = useRef<() => Promise<void>>(async () => {});
  // saving a new entity finishes the wizard and opens it (or returns to the draft that asked for it)
  useWork(def ? { title: def.name, what: t(`kind.${def.kind}`), href: location.pathname + location.search, dirty: touched } : null,
    async () => { await saveRef.current(); return false; });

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

  const body = () => ({ ...def, id: def.id || newId(def.kind, def.name) });

  const save = async () => {
    setBusy(true);
    setErrors({});
    setGeneral(null);
    try {
      // validate before save: the server's dry run (schema, references, uniqueness, autobalance)
      const pre = await dryRun(body());
      if (pre && pre !== 'missing') {
        setReport(pre);
        if ((pre.errors ?? 0) > 0) {
          const nameIssue = pre.issues.find((i) => i.code === 'name_taken');
          if (nameIssue) setErrors({ name: nameIssue.text || nameIssue.message });
          setGeneral(t('ws.validate_blocked', { count: pre.errors ?? 0 }));
          setStep(steps.length - 1);
          return;
        }
      }
      const b = body();
      const saved = await v2.library.create(b);
      invalidateLibrary();
      const id = saved?.id ?? b.id;
      leaveSaved(returnTo ? withCreated(returnTo, id) : `/workshop/content/${encodeURIComponent(id)}?created=1`);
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

  saveRef.current = save;   // after the early returns: a hook here would change the hook order
  const check = async () => {
    try {
      setReport(await dryRun(body()));
    } catch (e) {
      setGeneral(describeError(e));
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
        {current === 'balance' && <BalancePanel def={def} proposeOpen onApply={(p) => setDef({ ...def, ...p } as Definition)} />}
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

/** POST /library/validate; 'missing' when this backend has no dry run (the store still validates on save). */
async function dryRun(def: Definition): Promise<LibraryValidation | 'missing'> {
  try {
    return await v2.library.validate(def);
  } catch (e) {
    if (isMissing(e)) return 'missing';
    throw e;
  }
}

function ReportView({ report }: { report: LibraryValidation }) {
  const t = useT();
  return (
    <div className="col" data-testid="def-report">
      <div className={`notice ${report.ok ? 'ok' : 'err'}`} data-testid="def-report-summary">
        {report.ok ? t('ws.validate_ok') : t('ws.validate_errors', { errors: report.errors ?? 0, warnings: report.warnings ?? 0 })}
      </div>
      <IssueList issues={report.issues} />
    </div>
  );
}

function ReviewPanel({ def, report, onCheck }: { def: Definition; report: LibraryValidation | null | 'missing'; onCheck: () => void }) {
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
      {report && report !== 'missing' && <ReportView report={report} />}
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
  const [report, setReport] = useState<LibraryValidation | null>(null);
  const suggest = useSuggest(def, (fn) => { setDef(fn); setDirty(true); }, setErrors);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const saveRef = useRef<() => Promise<boolean>>(async () => false);
  useWork(def ? { title: def.name, what: t(`kind.${def.kind}`), href: location.pathname, dirty } : null,
    () => saveRef.current(), () => setDirty(false));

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
      const pre = await dryRun(def);
      setReport(pre === 'missing' ? null : pre);
      if (pre !== 'missing' && (pre.errors ?? 0) > 0) {
        const nameIssue = pre.issues.find((i) => i.code === 'name_taken');
        if (nameIssue) setErrors({ name: nameIssue.text || nameIssue.message });
        setMsg({ kind: 'err', text: t('ws.validate_blocked', { count: pre.errors ?? 0 }) });
        return false;
      }
      const saved = await v2.library.update(id, def, def.version);
      if (saved?.definition) setDef({ ...saved.definition, version: saved.version });
      setDirty(false);
      invalidateLibrary();
      setMsg({ kind: 'ok', text: t('ws.saved') });
      return true;
    } catch (e) {
      const f = errorField(e);
      if (f) setErrors({ [f]: describeError(e) });
      setMsg({ kind: 'err', text: describeError(e) });
      return false;
    } finally {
      setBusy(false);
    }
  };
  saveRef.current = save;   // after the early returns: a hook here would change the hook order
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
    setConfirmDelete(false);
    try {
      await v2.library.remove(id);
      invalidateLibrary();
      leaveSaved('/workshop/content');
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
        <button className="danger" onClick={() => setConfirmDelete(true)} data-testid="delete">{t('common.delete')}</button>
      </header>
      {confirmDelete && (
        <div className="notice warn row" role="alertdialog" aria-label={t('common.delete')} data-testid="delete-confirm">
          <span className="grow">{t('ws.delete_confirm', { name: def.name })}</span>
          <button className="danger" onClick={() => void remove()} data-testid="delete-yes">{t('common.delete')}</button>
          <button onClick={() => setConfirmDelete(false)} data-testid="delete-no">{t('common.cancel')}</button>
        </div>
      )}
      <nav className="row ws-jump" aria-label={t('ws.jump_to')}>
        {sections.map((x) => <a key={x.step} className="button" href={`#sec-${x.step}`}>{t(`ws.step.${x.step}`)}</a>)}
      </nav>
      {msg && <div className={`notice ${msg.kind}`} role="status" data-testid="card-msg">{msg.text}</div>}
      {report && !report.ok && <ReportView report={report} />}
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
          <section key={s.step} id={`sec-${s.step}`} className="card-section">
            <h3>{t(`ws.step.${s.step}`)}</h3>
            {s.step === 'balance' ? null : <Fields list={s.fields} def={def} set={set} errors={errors} onSuggest={s.step === 'describe' ? () => void suggest(true) : undefined} />}
          </section>
        ))}
        {AUTOBALANCE_KINDS.includes(def.kind) && (
          <section className="card-section">
            <h3>{t('ws.step.balance')}</h3>
            <BalancePanel def={def} proposeOpen={false} onApply={(p) => { setDef({ ...def, ...p } as Definition); setDirty(true); }} />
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
