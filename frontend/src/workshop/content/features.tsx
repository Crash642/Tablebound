/**
 * «Особенности»: the choices that define what a definition IS in play — an enemy's role and family, an NPC's
 * role, a weapon's category, a gear slot, a target, a group's purpose... Each choice is a card with a human name
 * and what it means mechanically; nothing is selected until the author clicks. The constructor shows big cards,
 * the edit card the same choices as compact selects with the explanation of the chosen value.
 * An enemy family («Скелет», «Гоблин» or the author's own name) is a name for filters, groups and name
 * suggestions — it never creates a new engine behaviour: the role, characteristics and attacks do.
 */
import { useState } from 'react';
import { translate, useT, getLanguage } from '../../i18n';
import { slug } from '../ids';
import { useLibraryIndex } from '../libraryIndex';
import { Field, tOr } from '../ui';
import { getPath, setPath, type Rec } from './model';
import type { Kind } from '../../api/types';

type T = (k: string, p?: Record<string, string | number>) => string;

export interface Feature {
  /** label `d4.feat.<id>`, explanation `d4.feat.<id>.help` */
  id: string;
  path: string;
  /** option values; `bool` features store true / false under the first / second value */
  values: string[];
  bool?: [string, string];
  /** option label / explanation keys: `<prefix>.<value>` and `<prefix>.<value>.what` */
  prefix: string;
  /** cards also show the name in the other language (enemy families) */
  bilingual?: boolean;
  /** the author may type an own name (enemy family) — stored as a `^[a-z_]{1,32}$` slug */
  custom?: boolean;
  glyph?: Record<string, string>;
  when?: (d: Rec) => boolean;
}

const ENEMY_ROLES = ['minion', 'brute', 'skirmisher', 'archer', 'caster', 'support', 'elite', 'boss'];
/** Families offered as cards (the contract accepts any `^[a-z_]{1,32}$`; these are the library's own). */
export const ENEMY_FAMILIES = ['skeleton', 'undead', 'goblin', 'orc', 'bandit', 'beast', 'spider', 'cultist', 'mage', 'construct',
  'elemental', 'demon', 'slime', 'mimic', 'serpent_kin', 'humanoid'];

export const FEATURES: Partial<Record<Kind, Feature[]>> = {
  enemy: [
    { id: 'erole', path: 'role', values: ENEMY_ROLES, prefix: 'd4.erole',
      glyph: { minion: '☠', brute: '⛰', skirmisher: '⇄', archer: '➶', caster: '✦', support: '✚', elite: '♛', boss: '♚' } },
    { id: 'esub', path: 'subtype', values: ENEMY_FAMILIES, prefix: 'd4.esub', bilingual: true, custom: true },
  ],
  npc: [{ id: 'nrole', path: 'role', values: ['villager', 'guard', 'traveler', 'quest_giver', 'sage', 'companion', 'story'], prefix: 'd4.nrole' }],
  weapon: [{ id: 'wcat', path: 'category', values: ['melee', 'ranged', 'magic'], prefix: 'd4.wcat', glyph: { melee: '⚔', ranged: '➶', magic: '✦' } }],
  gear: [{ id: 'slot', path: 'slot', values: ['armor', 'shield', 'accessory'], prefix: 'd4.slot', glyph: { armor: '⛨', shield: '⛉', accessory: '◎' } }],
  consumable: [{ id: 'target', path: 'target', values: ['self', 'ally', 'enemy', 'any_character', 'area', 'party'], prefix: 'd4.target' }],
  ability: [
    { id: 'passive', path: 'passive', values: ['active', 'passive'], bool: ['passive', 'active'], prefix: 'd4.passive' },
    { id: 'target', path: 'target', values: ['self', 'ally', 'enemy', 'any_character', 'area', 'object', 'party'], prefix: 'd4.target' },
  ],
  hero_template: [{ id: 'class', path: 'class_id', values: [], prefix: '' }],
  world_object: [{ id: 'portable', path: 'portable', values: ['yes', 'no'], bool: ['yes', 'no'], prefix: 'd4.portable',
    when: (d) => d.subtype === 'key' || d.subtype === 'story_object' }],
  effect: [
    { id: 'polarity', path: 'effect.polarity', values: ['buff', 'debuff', 'neutral'], prefix: 'd4.polarity', glyph: { buff: '▲', debuff: '▼', neutral: '◆' } },
    { id: 'control', path: 'effect.control', values: ['stun', 'root', 'silence'], prefix: 'd4.control', when: (d) => getPath(d, 'effect.mode') === 'control' },
  ],
  event: [{ id: 'scope', path: 'scope', values: ['local', 'global', 'any'], prefix: 'd4.scope' }],
  encounter: [{ id: 'difficulty', path: 'difficulty', values: ['easy', 'normal', 'hard', 'very_hard', 'heroic'], prefix: 'd4.diff' }],
  quest: [
    { id: 'activation', path: 'activation', values: ['initial', 'trigger'], prefix: 'd4.activation' },
    { id: 'qoptional', path: 'optional', values: ['required', 'optional'], bool: ['optional', 'required'], prefix: 'd4.qoptional' },
  ],
  dialogue: [{ id: 'universal', path: 'universal', values: ['yes', 'no'], bool: ['yes', 'no'], prefix: 'd4.universal' }],
  group: [{ id: 'purpose', path: 'purpose', values: ['open', 'fill', 'loot', 'reward', 'tool', 'encounter', 'event_pool', 'dialogue_pool', 'quest_target'], prefix: 'd4.purpose' }],
};

export function featuresOf(d: Rec): Feature[] {
  return (FEATURES[d.kind as Kind] ?? []).filter((f) => !f.when || f.when(d));
}

/** The chosen value as an option string, or null while nothing is chosen. */
export function featureValue(f: Feature, d: Rec): string | null {
  const v = getPath(d, f.path);
  if (f.bool) return v === true ? f.bool[0] : v === false ? f.bool[1] : null;
  return typeof v === 'string' && v ? v : null;
}

export function setFeature(f: Feature, d: Rec, v: string): Rec {
  return setPath(d, f.path, f.bool ? v === f.bool[0] : v);
}

export const featuresDone = (d: Rec) => featuresOf(d).every((f) => featureValue(f, d) !== null);

/** A typed family name → a valid subtype slug (`Болотник` → `bolotnik`). */
export function familySlug(text: string): string {
  return slug(text, 32).replace(/[^a-z_]/g, '').replace(/^_+|_+$/g, '').slice(0, 32);
}

export function optionLabel(t: T, f: Feature, v: string, className?: (id: string) => string | undefined): string {
  if (f.id === 'class') return className?.(v) ?? v;
  return tOr(t, `${f.prefix}.${v}`, v.replaceAll('_', ' '));
}

function otherLanguage(key: string, fallback: string): string {
  const other = getLanguage() === 'ru' ? 'en' : 'ru';
  const v = translate(other, key);
  return v === key ? fallback : v;
}

/** One feature: cards (constructor) or a select with the explanation (edit card). */
export function FeatureChoice({ f, d, onChange, compact }: { f: Feature; d: Rec; onChange: (d: Rec) => void; compact?: boolean }) {
  const t = useT();
  const idx = useLibraryIndex();
  const cur = featureValue(f, d);
  const classes = f.id === 'class' ? idx.ofKinds(['class']) : [];
  const values = f.id === 'class' ? classes.map((c) => c.id) : f.custom && cur && !f.values.includes(cur) ? [...f.values, cur] : f.values;
  const className = (id: string) => classes.find((c) => c.id === id)?.name;
  const what = (v: string) => (f.id === 'class' ? classes.find((c) => c.id === v)?.hint : tOr(t, `${f.prefix}.${v}.what`, ''));
  const [own, setOwn] = useState('');
  const ownSlug = familySlug(own);

  if (compact) {
    return (
      <Field label={t(`d4.feat.${f.id}`)} help={cur ? what(cur) || undefined : t(`d4.feat.${f.id}.help`)} testId={`feat-${f.id}`}>
        <select value={cur ?? ''} onChange={(e) => e.target.value && onChange(setFeature(f, d, e.target.value))} data-testid={`feat-${f.id}-select`}>
          {!cur && <option value="">{t('d4.choose')}</option>}
          {values.map((v) => <option key={v} value={v}>{optionLabel(t, f, v, className)}</option>)}
        </select>
      </Field>
    );
  }
  return (
    <section className="stack" data-testid={`feat-${f.id}`}>
      <div>
        <h3>{t(`d4.feat.${f.id}`)}</h3>
        <p className="caption" style={{ marginTop: 4 }}>{t(`d4.feat.${f.id}.help`)}</p>
      </div>
      {f.id === 'class' && idx.loading && !idx.items && <p className="caption">{t('common.loading')}</p>}
      <div className={`optiongrid${f.bilingual ? ' small' : ''}`} role="radiogroup" aria-label={t(`d4.feat.${f.id}`)}>
        {values.map((v) => {
          const on = cur === v;
          const w = f.bilingual ? '' : what(v);
          return (
            <button key={v} type="button" role="radio" aria-checked={on} className={`option${on ? ' active' : ''}`}
              onClick={() => onChange(setFeature(f, d, v))} data-testid={`opt-${f.id}-${v}`}>
              {f.glyph?.[v] && <span className="symbol" aria-hidden="true">{f.glyph[v]}</span>}
              <span>{optionLabel(t, f, v, className)}</span>
              {f.bilingual && <span className="en">{otherLanguage(`${f.prefix}.${v}`, v)}</span>}
              {w && <span className="what">{w}</span>}
            </button>
          );
        })}
      </div>
      {f.custom && (
        <div className="explainbox stack" style={{ gap: 8 }}>
          <div className="row wrap" style={{ alignItems: 'flex-end' }}>
            <div className="grow">
              <Field label={t('d4.feat.esub.own')}>
                <input value={own} maxLength={40} placeholder={t('d4.feat.esub.own_ph')} onChange={(e) => setOwn(e.target.value)} data-testid="esub-own" />
              </Field>
            </div>
            <button type="button" disabled={!ownSlug} onClick={() => { onChange(setFeature(f, d, ownSlug)); setOwn(''); }} data-testid="esub-own-use">{t('d4.feat.esub.use')}</button>
          </div>
          <span className="caption">{own && !ownSlug ? t('d4.feat.esub.own_bad') : t('d4.feat.esub.own_help')}</span>
          {cur && !f.values.includes(cur) && <span className="caption" data-testid="esub-own-saved">{t('d4.feat.esub.saved_as', { slug: cur })}</span>}
        </div>
      )}
    </section>
  );
}

/** All features of a definition. */
export function FeaturesPart({ d, onChange, compact }: { d: Rec; onChange: (d: Rec) => void; compact?: boolean }) {
  const t = useT();
  const list = featuresOf(d);
  if (!list.length) return <p className="caption">{t('d4.feat.none')}</p>;
  if (compact) return <div className="grid">{list.map((f) => <FeatureChoice key={f.id} f={f} d={d} onChange={onChange} compact />)}</div>;
  return (
    <div className="stack" style={{ gap: 20 }}>
      {d.kind === 'enemy' && <div className="explainbox" data-testid="role-vs-family">{t('d4.feat.enemy_explain')}</div>}
      {list.map((f) => <FeatureChoice key={f.id} f={f} d={d} onChange={onChange} />)}
    </div>
  );
}
