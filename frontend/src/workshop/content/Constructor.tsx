/**
 * «Новая сущность» — the constructor of the approved D4 v3 reference: «Шаг N из M», the step track, one card
 * per step, «‹ Назад / name / Далее ›». Group → type → name and description → features → properties →
 * autobalance → media and states → links → groups and tags → review. Steps that do not apply to the chosen
 * type are absent. Nothing is preselected: no category, type, role or family is active until the author clicks,
 * and «Далее» waits (with a hint) for the choice. «Создать на основе готовой сущности» copies an existing one.
 * `?kind=` (a parent editor asked for a kind) starts at the type step of that kind; `?only=placeable` (the map
 * editor) offers only what can stand on a map cell; `?return=` goes back with `created=<id>` after saving.
 */
import { useMemo, useRef, useState } from 'react';
import { KINDS, type Definition, type Kind } from '../../api/types';
import { v2 } from '../../api/v2';
import { navigate, useRoute } from '../../app/router';
import { describeError } from '../../app/ui';
import { useT } from '../../i18n';
import { newId } from '../ids';
import { invalidateLibrary, useLibraryIndex } from '../libraryIndex';
import { leaveSaved, useWork } from '../session';
import { Dialog, EditorTop, Field, showToast } from '../ui';
import { BalancePanel } from './balance';
import { dryRun, nameTaken, suggestName, useDryRun } from './draft';
import { featuresDone, FeaturesPart } from './features';
import { LinksPart } from './links';
import { MediaPart } from './media';
import { makeBody, type Rec } from './model';
import { NamePart, ReviewIssues, sectionsOf, SummaryCard, TagsPart, typeLine, type SectionId } from './parts';
import { PropsPart } from './props';
import { CATEGORIES, categoryOf, PLACEABLE_KINDS, typeOf, type CategoryId, type TypeDef } from './taxonomy';

type StepId = 'category' | 'type' | SectionId | 'review';
const ALL_STEPS: StepId[] = ['category', 'type', 'base', 'meta', 'props', 'balance', 'media', 'links', 'tags', 'review'];

export const isKind = (k: string | null): k is Kind => !!k && (KINDS as readonly string[]).includes(k);

export function withCreated(url: string, id: string): string {
  const u = new URL(url, location.origin);
  u.searchParams.set('created', id);
  return u.pathname + u.search;
}

/** Categories / types offered here (a parent editor may restrict them). */
function offer(kind: Kind | null, placeable: boolean) {
  const typeOk = (ty: TypeDef) => (!kind || ty.kind === kind) && (!placeable || PLACEABLE_KINDS.includes(ty.kind));
  return CATEGORIES.map((c) => ({ ...c, types: c.types.filter(typeOk) })).filter((c) => c.types.length > 0);
}

export function ContentConstructor() {
  const t = useT();
  const route = useRoute();
  const kindQ = route.query.get('kind');
  const askedKind = isKind(kindQ) ? kindQ : null;
  const placeable = route.query.get('only') === 'placeable';
  const returnTo = route.query.get('return');
  const cats = useMemo(() => offer(askedKind, placeable), [askedKind, placeable]);
  const startCat = askedKind ? (categoryOf(askedKind)?.id ?? null) : null;

  const [cat, setCat] = useState<CategoryId | null>(startCat);
  const [type, setType] = useState<TypeDef | null>(null);
  const [def, setDef] = useState<Definition | null>(null);
  const [step, setStep] = useState(startCat ? 1 : 0);
  const [furthest, setFurthest] = useState(startCat ? 1 : 0);
  const [nameErr, setNameErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [general, setGeneral] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);
  const [suggesting, setSuggesting] = useState(false);
  const [draftId] = useState(() => `draft.${Math.random().toString(36).slice(2, 8)}`);   // placeholder id of the dry run

  const d = def as unknown as Rec | null;
  const steps: StepId[] = d ? ['category', 'type', ...sectionsOf(d), 'review'] : ALL_STEPS;
  const at = Math.min(step, steps.length - 1);
  const current = steps[at];
  const last = at === steps.length - 1;
  const dry = useDryRun(def, current === 'review', draftId);

  const saveRef = useRef<() => Promise<boolean>>(async () => false);
  // after a choice of type there is a draft; leaving asks to save it (saving moves on by itself)
  useWork({ title: def?.name || t('d4.new.title'), what: type ? t(`d4.type.${type.id}`) : t('d4.new.title'), href: location.pathname + location.search, dirty: !!def },
    async () => { await saveRef.current(); return false; });

  const change = (next: Rec) => setDef(next as unknown as Definition);
  const go = (i: number) => {
    setStep(i);
    setFurthest((f) => Math.max(f, i));
    setGeneral(null);
  };
  const pickCat = (c: CategoryId) => {
    if (c === cat) return;
    setCat(c);
    setType(null);
    setDef(null);
    setFurthest(0);
  };
  const pickType = (ty: TypeDef) => {
    if (type?.id === ty.id) return;
    const body = makeBody(ty, t('ws.attack_default')) as unknown as Rec;
    // what the author already wrote about it survives a change of type
    if (d) for (const k of ['name', 'flavor', 'description', 'tags', 'sets', 'setting']) if (d[k] !== undefined) body[k] = d[k];
    setType(ty);
    setDef(body as unknown as Definition);
    setFurthest(1);
  };
  const fromTemplate = async (id: string) => {
    setPicking(false);
    try {
      const src = await v2.library.get(id) as unknown as Rec;
      const ty = typeOf(src as { kind: Kind } & Rec);
      const c = categoryOf(src.kind as Kind);
      if (!ty || !c) return;
      const body: Rec = { ...src, id: '', name: t('d4.copy_name', { name: String(src.name) }) };
      for (const k of ['version', 'origin', 'seed']) delete body[k];
      setCat(c.id);
      setType(ty);
      setDef(body as unknown as Definition);
      setStep(2);
      setFurthest(ALL_STEPS.length);
    } catch (e) {
      showToast(describeError(e), 'err');
    }
  };
  const suggest = async () => {
    if (!def) return;
    setSuggesting(true);
    try {
      const name = await suggestName(def);
      if (name) { change({ ...(d as Rec), name }); setNameErr(null); } else setNameErr(t('ws.suggest_none'));
    } catch (e) {
      setNameErr(describeError(e));
    } finally { setSuggesting(false); }
  };

  const blocker: string | null = (() => {
    if (current === 'category') return cat ? null : t('d4.new.need_category');
    if (current === 'type') return type && def ? null : t('d4.new.need_type');
    if (current === 'base') return def?.name.trim() ? null : t('d4.new.need_name');
    if (current === 'meta') return d && featuresDone(d) ? null : t('d4.new.need_features');
    return null;
  })();

  const next = async () => {
    if (blocker || !def) { if (current === 'category' && cat) go(at + 1); return; }
    if (current === 'base') {
      setBusy(true);
      try {
        const taken = await nameTaken(def.name);
        if (taken) { setNameErr(t('d4.base.taken', { name: taken })); return; }
        setNameErr(null);
      } catch { /* the server checks again on save */ } finally { setBusy(false); }
    }
    go(at + 1);
  };

  const save = async (): Promise<boolean> => {
    if (!def) return false;
    setBusy(true);
    setGeneral(null);
    try {
      const body = { ...def, id: newId(def.kind, def.name) };
      const pre = await dryRun(body);
      if (pre !== 'missing' && (pre.errors ?? pre.issues.filter((i) => i.level === 'error').length) > 0) {
        if (pre.issues.some((i) => i.code === 'name_taken')) {
          setNameErr(pre.issues.find((i) => i.code === 'name_taken')!.text || t('d4.base.taken', { name: def.name }));
          go(steps.indexOf('base'));
        }
        setGeneral(t('ws.validate_blocked', { count: pre.errors ?? 1 }));
        return false;
      }
      const saved = await v2.library.create(body);
      invalidateLibrary();
      const id = saved?.id ?? body.id;
      showToast(t('d4.saved_new', { name: def.name }));
      leaveSaved(returnTo ? withCreated(returnTo, id) : `/workshop/content/${encodeURIComponent(id)}?created=1`);
      return true;
    } catch (e) {
      setGeneral(describeError(e));
      return false;
    } finally {
      setBusy(false);
    }
  };
  saveRef.current = save;

  const offered = cats.find((c) => c.id === cat);
  return (
    <div className="page" data-testid="create-card">
      <EditorTop onBack={() => navigate(returnTo ?? '/workshop/content')} title={t('d4.new.title')} sub={typeLine(t, d, cat, type?.id)} />
      <div className="wizard">
        <div className="caption" data-testid="step-count">{t('d4.new.step_of', { n: at + 1, total: steps.length })}</div>
        <div className="steptrack" role="tablist" aria-label={t('d4.new.steps')}>
          {steps.map((s, i) => (
            <button key={s} type="button" role="tab" aria-selected={i === at} className={i === at ? 'active' : i <= furthest ? '' : 'ghost'}
              disabled={i > furthest || (!def && i > 1)} onClick={() => go(i)} data-testid={`track-${s}`}>
              <span>{i + 1}</span>{t(`d4.step.${s}`)}
            </button>
          ))}
        </div>
        <div className="wizardbody" data-testid={`step-${current}`}>
          <div><h2>{t(`d4.step.${current}`)}</h2></div>
          {current === 'category' && (
            <>
              <div className="row wrap"><button type="button" className="small" onClick={() => setPicking(true)} data-testid="from-template">{t('d4.new.from_template')}</button></div>
              <div className="optiongrid" role="radiogroup" aria-label={t('d4.step.category')}>
                {cats.map((c) => (
                  <button key={c.id} type="button" role="radio" aria-checked={cat === c.id} className={`option${cat === c.id ? ' active' : ''}`}
                    onClick={() => pickCat(c.id)} data-testid={`group-${c.id}`}>
                    <span className="symbol" aria-hidden="true">{c.icon}</span>{t(`d4.cat.${c.id}`)}
                  </button>
                ))}
              </div>
            </>
          )}
          {current === 'type' && offered && (
            <div className="optiongrid" role="radiogroup" aria-label={t('d4.step.type')}>
              {offered.types.map((ty) => (
                <button key={ty.id} type="button" role="radio" aria-checked={type?.id === ty.id} className={`option${type?.id === ty.id ? ' active' : ''}`}
                  onClick={() => pickType(ty)} data-testid={`type-${ty.id}`}>
                  <span className="symbol" aria-hidden="true">{ty.glyph}</span>
                  <span>{t(`d4.type.${ty.id}`)}</span>
                  <span className="what">{t(`d4.type.${ty.id}.what`)}</span>
                </button>
              ))}
            </div>
          )}
          {current === 'base' && d && <NamePart d={d} onChange={(x) => { change(x); setNameErr(null); }} nameError={nameErr} onSuggest={() => void suggest()} suggesting={suggesting} />}
          {current === 'meta' && d && <FeaturesPart d={d} onChange={change} />}
          {current === 'props' && d && <PropsPart d={d} onChange={change} />}
          {current === 'balance' && def && <BalancePanel def={def} proposeOpen onApply={(p) => change({ ...(d as Rec), ...p })} />}
          {current === 'media' && d && <MediaPart d={d} onChange={change} />}
          {current === 'links' && d && <LinksPart d={d} onChange={change} />}
          {current === 'tags' && d && <TagsPart d={d} onChange={change} />}
          {current === 'review' && d && (
            <>
              <SummaryCard d={d} />
              <ReviewIssues report={dry.report} busy={dry.busy} missing={dry.missing} />
              {dry.error != null && <div className="notice error">{describeError(dry.error)}</div>}
            </>
          )}
          {general && <div className="notice error" role="alert" data-testid="save-error">{general}</div>}
        </div>
        <div className="wizardfoot">
          <button type="button" disabled={at === 0 || (at === 1 && !!askedKind)} onClick={() => go(at - 1)} data-testid="step-prev">‹ {t('d4.back')}</button>
          <span className="caption" data-testid={blocker ? 'next-hint' : 'draft-name'}>{blocker ?? (def?.name || t('d4.new.untitled'))}</span>
          {last
            ? <button type="button" className="primary" disabled={busy || !def} onClick={() => void save()} data-testid="save-new">{t('d4.new.save')}</button>
            : <button type="button" className="primary" disabled={!!blocker || busy} title={blocker ?? undefined} onClick={() => void next()} data-testid="step-next">{t('d4.new.next')} ›</button>}
        </div>
      </div>
      {picking && <TemplatePicker kinds={cats.flatMap((c) => c.types.map((x) => x.kind))} onPick={(id) => void fromTemplate(id)} onClose={() => setPicking(false)} />}
    </div>
  );
}

function TemplatePicker({ kinds, onPick, onClose }: { kinds: Kind[]; onPick: (id: string) => void; onClose: () => void }) {
  const t = useT();
  const idx = useLibraryIndex();
  const [q, setQ] = useState('');
  const key = q.trim().toLocaleLowerCase();
  const list = (idx.items ?? []).filter((i) => kinds.includes(i.kind) && (!key || i.name.toLocaleLowerCase().includes(key)))
    .sort((a, b) => a.name.localeCompare(b.name)).slice(0, 60);
  return (
    <Dialog title={t('d4.new.from_template')} onClose={onClose} testId="template-picker" wide>
      <div className="stack">
        <p className="caption">{t('d4.new.template_lead')}</p>
        <Field label={t('d4.search_name')}><input type="search" value={q} autoFocus onChange={(e) => setQ(e.target.value)} data-testid="template-search" /></Field>
        {idx.loading && !idx.items && <p className="caption">{t('common.loading')}</p>}
        <div className="stack" style={{ gap: 6 }}>
          {list.map((i) => {
            const ty = typeOf(i as unknown as { kind: Kind } & Rec);
            return (
              <button key={i.id} type="button" className="row" onClick={() => onPick(i.id)} data-testid="template-item">
                <span className="glyph-sm" aria-hidden="true">{ty?.glyph ?? '◇'}</span>
                <span className="grow"><b>{i.name}</b><span className="caption"> · {ty ? t(`d4.type.${ty.id}`) : t(`kind.${i.kind}`)}</span></span>
              </button>
            );
          })}
          {idx.items && !list.length && <p className="caption">{t('d4.nothing_found')}</p>}
        </div>
      </div>
    </Dialog>
  );
}
