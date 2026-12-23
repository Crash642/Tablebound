/**
 * The sections shared by the constructor (one step = one section) and the edit card (every section at once):
 * name and descriptions (lore for players separate from the author's mechanics note), groups and tags, and
 * the review (summary + the server's dry run). The order follows the approved D4 v3 reference: name and
 * description come BEFORE the mechanics and the balance (audit D4-S06).
 */
import type { ReactNode } from 'react';
import { BALANCED_KINDS, ENUMS } from '../../api/schema';
import type { Kind } from '../../api/types';
import type { LibraryValidation } from '../../api/v2';
import { useT } from '../../i18n';
import { SETTINGS } from '../campaigns/ParamsForm';
import { StrList } from '../forms/fields';
import { Field, Pill, tOr } from '../ui';
import { featuresOf } from './features';
import { idleLink, linkCount, linkRolesOf } from './links';
import { mediaCount } from './media';
import type { Rec } from './model';
import { propCount, propsOf } from './props';
import { categoryOf, typeOf } from './taxonomy';

export type SectionId = 'base' | 'meta' | 'props' | 'balance' | 'media' | 'links' | 'tags';

/** Sections that apply to this definition, in the reference order. */
export function sectionsOf(d: Rec): SectionId[] {
  const out: SectionId[] = ['base'];
  if (featuresOf(d).length) out.push('meta');
  if (propsOf(d).length) out.push('props');
  if (BALANCED_KINDS.includes(d.kind as Kind)) out.push('balance');
  out.push('media');
  if (linkRolesOf(d).length || idleLink(d)) out.push('links');
  out.push('tags');
  return out;
}

/** «Категория · Тип» for headers. */
export function typeLine(t: ReturnType<typeof useT>, d: Rec | null, cat?: string | null, typeId?: string | null): string {
  const c = cat ?? (d ? categoryOf(d.kind as Kind)?.id : null);
  const ty = typeId ?? (d ? typeOf(d as { kind: Kind } & Rec)?.id : null);
  if (!c) return t('d4.new.sub_none');
  return ty ? `${t(`d4.cat.${c}`)} · ${t(`d4.type.${ty}`)}` : t(`d4.cat.${c}`);
}

export function NamePart({ d, onChange, nameError, onSuggest, suggesting }: {
  d: Rec; onChange: (d: Rec) => void; nameError?: string | null; onSuggest: () => void; suggesting?: boolean;
}) {
  const t = useT();
  return (
    <div className="stack" data-testid="name-part">
      <Field label={t('d4.base.name')} error={nameError} testId="name-field">
        <input value={String(d.name ?? '')} maxLength={80} placeholder={t('d4.base.name_ph')} onChange={(e) => onChange({ ...d, name: e.target.value })}
          aria-invalid={!!nameError} data-testid="f-name" />
      </Field>
      <button type="button" className="small" onClick={onSuggest} disabled={suggesting} data-testid="suggest-name">{t('d4.base.suggest')}</button>
      <Field label={t('d4.base.flavor')} help={t('d4.base.flavor_help')}>
        <textarea value={String(d.flavor ?? '')} maxLength={400} onChange={(e) => onChange({ ...d, flavor: e.target.value })} data-testid="f-flavor" />
      </Field>
      <Field label={t('d4.base.note')} help={t('d4.base.note_help')}>
        <textarea value={String(d.description ?? '')} maxLength={2000} onChange={(e) => onChange({ ...d, description: e.target.value })} data-testid="f-description" />
      </Field>
    </div>
  );
}

const BOUND_KINDS = ['npc', 'enemy', 'world_object'];

export function TagsPart({ d, onChange, groups }: { d: Rec; onChange: (d: Rec) => void; groups?: string[] | null }) {
  const t = useT();
  const setting = String(d.setting ?? 'fantasy');
  return (
    <div className="stack" data-testid="tags-part">
      <div className="grid">
        <Field label={t('d4.setting')}>
          <select value={setting} onChange={(e) => onChange({ ...d, setting: e.target.value })} data-testid="f-setting">
            {[...new Set([...SETTINGS, setting])].map((s) => <option key={s} value={s}>{tOr(t, `ws.setting.${s}`, s)}</option>)}
          </select>
        </Field>
        <Field label={t('d4.tags.status')} help={t(`d4.tags.status.${String(d.status ?? 'supported')}`)}>
          <select value={String(d.status ?? 'supported')} onChange={(e) => onChange({ ...d, status: e.target.value })} data-testid="f-status">
            {ENUMS.def_status.map((s) => <option key={s} value={s}>{t(`enum.def_status.${s}`)}</option>)}
          </select>
        </Field>
        <Field label={t('d4.tags.sets')} help={t('d4.tags.sets_help')}>
          <StrList value={d.sets} max={16} onChange={(v) => onChange({ ...d, sets: v })} testId="f-sets" label={t('d4.tags.sets')} />
        </Field>
        <Field label={t('d4.tags.tags')} help={t('d4.tags.tags_help')}>
          <StrList value={d.tags} max={16} onChange={(v) => onChange({ ...d, tags: v })} testId="f-tags" label={t('d4.tags.tags')} />
        </Field>
      </div>
      {BOUND_KINDS.includes(String(d.kind)) && (
        <label className="row" style={{ gap: 8 }}>
          <input type="checkbox" checked={!!d.campaign_bound} onChange={(e) => onChange({ ...d, campaign_bound: e.target.checked })} data-testid="f-campaign_bound" />
          <span>{t('d4.tags.bound')} <span className="caption">— {t('d4.tags.bound_help')}</span></span>
        </label>
      )}
      {groups !== undefined && (
        <div className="stack" style={{ gap: 6 }} data-testid="member-of">
          <span className="caption"><b>{t('d4.tags.member_of')}</b></span>
          <div className="row wrap">{groups === null ? <span className="caption">{t('common.loading')}</span>
            : groups.length ? groups.map((g) => <Pill key={g}>{g}</Pill>) : <span className="caption">{t('d4.tags.member_none')}</span>}</div>
        </div>
      )}
      <p className="caption">{t('d4.tags.lead')}</p>
    </div>
  );
}

/** Summary of the definition (the reference's review card). */
export function SummaryCard({ d, title }: { d: Rec; title?: ReactNode }) {
  const t = useT();
  const ty = typeOf(d as { kind: Kind } & Rec);
  return (
    <div className="card stack" data-testid="review-card">
      <h3>{title ?? (String(d.name ?? '') || t('d4.untitled'))}</h3>
      <div className="row wrap">
        {ty && <Pill>{t(`d4.type.${ty.id}`)}</Pill>}
        <Pill>{tOr(t, `ws.setting.${String(d.setting ?? 'fantasy')}`, String(d.setting ?? ''))}</Pill>
        {((d.sets as string[] | undefined) ?? []).map((s) => <Pill key={s}>{s}</Pill>)}
        {d.status && d.status !== 'supported' ? <Pill tone="warn">{t(`enum.def_status.${String(d.status)}`)}</Pill> : null}
      </div>
      {(d.flavor || d.description) ? <p className="muted">{String(d.flavor || d.description)}</p> : null}
      <div className="grid">
        <div>{t('d4.review.props', { n: propCount(d) })}</div>
        <div>{t('d4.review.links', { n: linkCount(d) })}</div>
        <div>{t('d4.review.media', { n: mediaCount(d) })}</div>
        <div>{t('d4.review.version', { n: Number(d.version ?? 1) })}</div>
      </div>
    </div>
  );
}

/** The server's dry run: errors block saving, warnings inform. */
export function ReviewIssues({ report, busy, missing }: { report: LibraryValidation | null; busy?: boolean; missing?: boolean }) {
  const t = useT();
  if (missing) return <div className="notice warning" data-testid="review-missing">{t('d4.review.no_dry_run')}</div>;
  if (!report) return <div className="notice" data-testid="review-pending">{busy ? t('d4.review.checking') : t('d4.review.not_checked')}</div>;
  const errors = report.issues.filter((i) => i.level === 'error');
  const warnings = report.issues.filter((i) => i.level === 'warning');
  return (
    <div className="stack" style={{ gap: 8 }} data-testid="review-issues" data-errors={errors.length}>
      {errors.length > 0
        ? <div className="notice error" role="alert" data-testid="review-errors">{errors.map((i, n) => <div key={n}>{i.text || i.message}</div>)}</div>
        : <div className="notice" data-testid="review-ok">{t('d4.review.ok')}</div>}
      {warnings.length > 0 && <div className="notice warning" data-testid="review-warnings">{warnings.map((i, n) => <div key={n}>{i.text || i.message}</div>)}</div>}
    </div>
  );
}
