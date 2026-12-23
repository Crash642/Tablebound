/**
 * The ordinary edit card of a stored definition (D4 v3 reference): no wizard re-walk — every applicable section
 * at once as an open `form-group`, with quick jumps to each section; on the right the «Определение» card (type,
 * version, save), «Где используется» (the server's where-used with human names), the review (summary + the
 * server's dry run), «Создать копию» and delete (the server refuses while the definition is used — the reason
 * is shown).
 */
import { useEffect, useRef, useState } from 'react';
import type { Definition, Kind } from '../../api/types';
import { v2, type WhereUsed } from '../../api/v2';
import { navigate } from '../../app/router';
import { describeError, isMissing, NotAvailable } from '../../app/ui';
import { useT } from '../../i18n';
import { invalidateLibrary } from '../libraryIndex';
import { leaveSaved, useWork } from '../session';
import { Dialog, EditorTop, Pill, showToast } from '../ui';
import { BalancePanel } from './balance';
import { EntityCard } from './EntityCard';
import { dryRun, nameTaken, suggestName, useDryRun } from './draft';
import { FeaturesPart } from './features';
import { LinksPart } from './links';
import { MediaPart } from './media';
import type { Rec } from './model';
import { NamePart, ReviewIssues, sectionsOf, SummaryCard, TagsPart, typeLine, type SectionId } from './parts';
import { PropsPart } from './props';
import { typeOf } from './taxonomy';
import { AreaScope } from '../maps/pickers';

export function EditCard({ id, justCreated }: { id: string; justCreated: boolean }) {
  const t = useT();
  const [def, setDef] = useState<Definition | null>(null);
  const [dirty, setDirty] = useState(false);
  const [loadErr, setLoadErr] = useState<unknown>(null);
  const [nameErr, setNameErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);
  const [used, setUsed] = useState<WhereUsed[] | 'missing' | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  const [suggesting, setSuggesting] = useState(false);
  const saveRef = useRef<() => Promise<boolean>>(async () => false);
  const ty = def ? typeOf(def as unknown as { kind: Kind } & Rec) : undefined;
  useWork(def ? { title: def.name, what: ty ? t(`d4.type.${ty.id}`) : t(`kind.${def.kind}`), href: location.pathname, dirty } : null,
    () => saveRef.current(), () => setDirty(false));
  const dry = useDryRun(def, !!def, id);

  const loadUsed = () => v2.library.whereUsed(id).then(setUsed, (e) => setUsed(isMissing(e) ? 'missing' : []));
  useEffect(() => {
    setDef(null);
    setLoadErr(null);
    setUsed(null);
    setRefused(null);
    v2.library.get(id).then((x) => { setDef(x); setDirty(false); }, setLoadErr);
    void loadUsed();
    if (justCreated) showToast(t('d4.saved'));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  if (loadErr) return <div className="page">{isMissing(loadErr) ? <NotAvailable error={loadErr} /> : <div className="notice error" role="alert">{describeError(loadErr)}</div>}</div>;
  if (!def) return <div className="page"><p className="caption">{t('common.loading')}</p></div>;
  const d = def as unknown as Rec;
  const change = (next: Rec) => { setDef(next as unknown as Definition); setDirty(true); setMsg(null); };
  const sections = sectionsOf(d);

  const save = async (): Promise<boolean> => {
    setBusy(true);
    setMsg(null);
    try {
      if (!def.name.trim()) { setNameErr(t('d4.new.need_name')); return false; }
      const taken = await nameTaken(def.name, id).catch(() => null);
      if (taken) { setNameErr(t('d4.base.taken', { name: taken })); setMsg({ kind: 'err', text: t('d4.base.taken', { name: taken }) }); return false; }
      const pre = await dryRun(def);
      if (pre !== 'missing' && pre.issues.some((i) => i.level === 'error')) {
        setMsg({ kind: 'err', text: t('ws.validate_blocked', { count: pre.errors ?? pre.issues.filter((i) => i.level === 'error').length }) });
        return false;
      }
      const saved = await v2.library.update(id, def, def.version);
      if (saved?.definition) setDef({ ...saved.definition, version: saved.version });
      setDirty(false);
      invalidateLibrary();
      setMsg({ kind: 'ok', text: t('d4.saved') });
      showToast(t('d4.saved'));
      return true;
    } catch (e) {
      setMsg({ kind: 'err', text: describeError(e) });
      return false;
    } finally {
      setBusy(false);
    }
  };
  saveRef.current = save;

  const suggest = async () => {
    setSuggesting(true);
    try {
      const name = await suggestName(def);
      if (name) { change({ ...d, name }); setNameErr(null); } else setNameErr(t('ws.suggest_none'));
    } catch (e) { setNameErr(describeError(e)); } finally { setSuggesting(false); }
  };
  const clone = async () => {
    try {
      const c = await v2.library.clone(id);
      invalidateLibrary();
      showToast(t('d4.copied', { name: c.name }));
      navigate(`/workshop/content/${encodeURIComponent(c.id)}`);
    } catch (e) { setMsg({ kind: 'err', text: describeError(e) }); }
  };
  const remove = async () => {
    setConfirmDelete(false);
    try {
      await v2.library.remove(id);
      invalidateLibrary();
      showToast(t('d4.deleted', { name: def.name }));
      leaveSaved('/workshop/content');
    } catch (e) {
      setRefused(describeError(e));
      void loadUsed();
    }
  };
  const jump = (s: SectionId) => document.getElementById(`sec-${s}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  const groups = Array.isArray(used) ? used.filter((u) => u.kind === 'definitions' && u.detail === 'group').map((u) => u.name ?? u.id) : used === null ? null : [];

  const body = (s: SectionId) => {
    switch (s) {
      case 'base': return <NamePart d={d} onChange={(x) => { change(x); setNameErr(null); }} nameError={nameErr} onSuggest={() => void suggest()} suggesting={suggesting} />;
      case 'meta': return <FeaturesPart d={d} onChange={change} compact />;
      case 'props': return <PropsPart d={d} onChange={change} />;
      case 'balance': return <BalancePanel def={def} proposeOpen={false} onApply={(next) => change(next)} />;
      case 'media': return <MediaPart d={d} onChange={change} />;
      case 'links': return <LinksPart d={d} onChange={change} />;
      case 'tags': return <TagsPart d={d} onChange={change} groups={groups} />;
    }
  };

  return (
    <div className="page" data-testid="edit-card">
      <EditorTop onBack={() => navigate('/workshop/content')} title={def.name || t('d4.untitled')} sub={typeLine(t, d)}>
        <button type="button" className="primary" disabled={!dirty || busy} onClick={() => void save()} data-testid="save-top">{t('d4.edit.save')}</button>
      </EditorTop>
      <div className="split">
        <div className="stack">
          <EntityCard d={d} onChange={change} />
          <nav className="editsections" aria-label={t('d4.edit.jump')} data-testid="section-jumps">
            {sections.map((s) => <button key={s} type="button" onClick={() => jump(s)} data-testid={`jump-${s}`}>{t(`d4.step.${s}`)}</button>)}
          </nav>
          <AreaScope.Provider value={{ def: id }}>{sections.map((s) => (
            <details key={s} id={`sec-${s}`} className="form-group" open data-testid={`sec-${s}`}>
              <summary>{t(`d4.step.${s}`)}</summary>
              {body(s)}
            </details>
          ))}</AreaScope.Provider>
        </div>
        <div className="stack sticky">
          <div className="card stack" data-testid="def-card">
            <h3>{t('d4.edit.definition')}</h3>
            <div className="row wrap">
              {ty && <Pill>{t(`d4.type.${ty.id}`)}</Pill>}
              {def.status && def.status !== 'supported' && <Pill tone="warn">{t(`enum.def_status.${def.status}`)}</Pill>}
            </div>
            <span className="muted smalltext" data-testid="def-version">{t('d4.edit.version', { n: def.version ?? 1 })} · {dirty ? t('d4.edit.unsaved') : t('d4.edit.no_changes')}</span>
            <button type="button" className="primary" disabled={!dirty || busy} onClick={() => void save()} data-testid="save">{t('d4.edit.save')}</button>
            {msg && <div className={`notice${msg.kind === 'err' ? ' error' : ''}`} role="status" data-testid="card-msg">{msg.text}</div>}
          </div>
          <div className="card stack" data-testid="where-used">
            <h3>{t('d4.edit.where_used')}</h3>
            {used === null && <p className="caption">{t('common.loading')}</p>}
            {used === 'missing' && <NotAvailable what="/api/v2/library/{id}/where-used" />}
            {Array.isArray(used) && (used.length === 0
              ? <p className="caption" data-testid="where-used-none">{t('d4.edit.not_used')}</p>
              : <div className="stack" style={{ gap: 4 }} data-testid="where-used-list">
                {used.map((u, i) => (
                  <div key={i} className="smalltext">
                    <span className="caption">{t(`d4.used.${u.kind === 'definitions' || u.kind === 'maps' || u.kind === 'campaigns' ? u.kind : 'other'}`)}: </span>
                    {u.name ?? u.id}{u.version ? ` · v${u.version}` : ''}
                  </div>
                ))}
              </div>)}
            <p className="caption">{t('d4.edit.published_note')}</p>
          </div>
          <SummaryCard d={d} />
          <ReviewIssues report={dry.report} busy={dry.busy} missing={dry.missing} />
          <div className="row">
            <button type="button" className="grow" onClick={() => void clone()} data-testid="clone">⧉ {t('d4.make_copy')}</button>
            <button type="button" className="danger" onClick={() => { setRefused(null); setConfirmDelete(true); }} data-testid="delete">{t('d4.edit.delete')}</button>
          </div>
          {refused && <div className="notice error" role="alert" data-testid="delete-refused">{t('d4.edit.delete_refused', { reason: refused })}</div>}
        </div>
      </div>
      {confirmDelete && (
        <Dialog title={t('d4.edit.delete_title')} onClose={() => setConfirmDelete(false)} testId="delete-confirm">
          <div className="stack">
            <p>{t('d4.edit.delete_text', { name: def.name })}</p>
            <div className="row" style={{ justifyContent: 'flex-end' }}>
              <button type="button" onClick={() => setConfirmDelete(false)} data-testid="delete-no">{t('common.cancel')}</button>
              <button type="button" className="primary danger" onClick={() => void remove()} data-testid="delete-yes">{t('d4.edit.delete')}</button>
            </div>
          </div>
        </Dialog>
      )}
    </div>
  );
}
