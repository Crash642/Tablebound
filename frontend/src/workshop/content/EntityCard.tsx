/**
 * 0.3.2 §5: the card of an already created entity at the top of its edit card — what a person sees first: the real
 * picture (the attached illustration or icon: an uploaded file or a media-pack id; the game's own pictogram only when
 * none is attached or the file is not there), the name, the role/type, the readable numbers in words (no technical
 * ids: references are shown by their library names, ops by their human verbs) and the player-facing description,
 * edited right here. Nothing is judged: the numbers are the draft's, the save is the card's ordinary save.
 */
import { useState } from 'react';
import { STATS, type Kind } from '../../api/types';
import { imageSrc } from '../../game/api';
import { IconSvg } from '../../game/Icon';
import { charGlyph, itemIcon } from '../../game/icons';
import { useT } from '../../i18n';
import { useLibraryIndex } from '../libraryIndex';
import { tOr } from '../ui';
import type { Rec } from './model';
import { typeLine } from './parts';

type T = ReturnType<typeof useT>;
type Line = { label: string; value: string; testId?: string };

const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const signed = (n: number) => (n > 0 ? `+${n}` : n < 0 ? `−${Math.abs(n)}` : '0');

/** The human sentence of one typed op («Наложить эффект «Отравление» · противник»), never `apply_effect`. */
export function opText(t: T, op: Rec, nameOf: (id: string) => string): string {
  const verb = tOr(t, `op.${String(op.op)}`, String(op.op).replaceAll('_', ' '));
  const what = op.effect ? `«${nameOf(String(op.effect))}»` : op.item ? `«${nameOf(String(op.item))}»` : op.amount != null ? String(op.amount) : op.canonical ? `«${String(op.canonical)}»` : '';
  const target = op.target ? tOr(t, `enum.target.${String(op.target)}`, String(op.target)) : '';
  return [verb, what].filter(Boolean).join(' ') + (target ? ` · ${target}` : '');
}

/** An op that helps its target (a heal, a buff) aimed at the user's opponent: allowed by the rules, worth a look. */
export function helpsOpponent(op: Rec, polarityOf: (id: string) => string | undefined): boolean {
  if (op.target !== 'enemy') return false;
  if (op.op === 'heal') return true;
  return op.op === 'apply_effect' && polarityOf(String(op.effect)) === 'buff';
}

function attackLine(t: T, a: Rec, nameOf: (id: string) => string): string {
  return [
    num(a.damage) != null ? t('d4.card.damage', { n: num(a.damage)! }) : '',
    num(a.range) != null ? t('d4.card.range', { n: num(a.range)! }) : '',
    num(a.accuracy) ? t('d4.card.accuracy', { n: signed(num(a.accuracy)!) }) : '',
    a.stat ? tOr(t, `stat.${String(a.stat)}`, String(a.stat)) : '',
    ...((a.on_hit as string[] | undefined) ?? []).map((e) => t('d4.card.on_hit', { name: nameOf(e) })),
  ].filter(Boolean).join(' · ');
}

const statLine = (t: T, o: Rec) => STATS.filter((s) => num(o[s]) != null).map((s) => `${tOr(t, `stat.${s}`, s)} ${num(o[s])}`).join(', ');

/** The readable numbers of a definition, by kind, in words. */
export function readable(t: T, d: Rec, nameOf: (id: string) => string): Line[] {
  const out: Line[] = [];
  const body = (d.body ?? null) as Rec | null;
  if (d.role) out.push({ label: t('d4.card.role'), value: tOr(t, `enum.enemy_role.${String(d.role)}`, String(d.role)), testId: 'card-role' });
  if (body) {
    if (num(body.hp) != null) out.push({ label: t('d4.card.hp'), value: String(body.hp), testId: 'card-hp' });
    const st = statLine(t, (body.stats ?? {}) as Rec);
    if (st) out.push({ label: t('d4.card.stats'), value: st });
    for (const a of (body.attacks as Rec[] | undefined) ?? []) out.push({ label: String(a.name ?? t('d4.card.attack')), value: attackLine(t, a, nameOf), testId: 'card-attack' });
    const ab = (body.abilities as string[] | undefined) ?? [];
    if (ab.length) out.push({ label: t('d4.card.abilities'), value: ab.map(nameOf).join(', ') });
  }
  if (d.base_stats && typeof d.base_stats === 'object') out.push({ label: t('d4.card.stats'), value: statLine(t, d.base_stats as Rec) });
  if (d.attack && typeof d.attack === 'object') out.push({ label: String((d.attack as Rec).name ?? t('d4.card.attack')), value: attackLine(t, d.attack as Rec, nameOf), testId: 'card-attack' });
  for (const [k, key] of [['defense', 'd4.card.defense'], ['movement_mod', 'd4.card.movement'], ['heal', 'd4.card.heal']] as const) {
    const n = num(d[k]);
    if (n != null && (n !== 0 || k === 'defense')) out.push({ label: t(key), value: k === 'movement_mod' ? signed(n) : String(n) });
  }
  const mods = (d.stat_mods ?? d.modifiers ?? null) as Rec | null;
  if (mods && typeof mods === 'object') {
    const m = Object.entries(mods).filter(([, v]) => num(v)).map(([k, v]) => `${tOr(t, `stat.${k}`, tOr(t, `ab.field.${k}`, k))} ${signed(v as number)}`);
    if (m.length) out.push({ label: t('d4.card.modifiers'), value: m.join(', '), testId: 'card-mods' });
  }
  if (Array.isArray(d.resist) && d.resist.length) out.push({ label: t('d4.card.resist'), value: (d.resist as string[]).map((r) => tOr(t, `enum.canonical.${r}`, r)).join(', ') });
  const eff = (d.effect ?? null) as Rec | null;
  if (eff && typeof eff === 'object') {
    const bits = [eff.polarity ? tOr(t, `enum.polarity.${String(eff.polarity)}`, String(eff.polarity)) : '', eff.mode ? tOr(t, `enum.effect_mode.${String(eff.mode)}`, String(eff.mode)) : '',
      num(eff.duration) != null ? t('d4.card.duration', { n: num(eff.duration)! }) : ''].filter(Boolean);
    if (bits.length) out.push({ label: t('d4.card.effect'), value: bits.join(' · ') });
  }
  for (const op of (d.ops as Rec[] | undefined) ?? []) out.push({ label: t('d4.card.does'), value: opText(t, op, nameOf), testId: 'card-op' });
  return out;
}

function Picture({ d }: { d: Rec }) {
  const media = (d.media ?? {}) as { icon?: string | null; image?: string | null };
  const id = media.image || media.icon || null;
  const [broken, setBroken] = useState<string | null>(null);
  const kind = String(d.kind) as Kind;
  if (id && broken !== id) {
    return <img className="ec-pic" src={imageSrc(id)} alt="" onError={() => setBroken(id)} data-testid="entity-picture" data-src-kind={/^[0-9a-f]{64}$/.test(id) ? 'upload' : 'pack'} />;
  }
  const own = kind === 'enemy' || kind === 'npc'
    ? charGlyph({ side: kind === 'enemy' ? 'enemy' : 'npc', ref: String(d.id ?? '') })
    : itemIcon({ id: String(d.id ?? ''), kind, subtype: d.subtype as string | null, slot: d.slot as string | null, category: d.category as string | null })?.icon ?? null;
  return (
    <span className="ec-pic ec-pic-own" data-testid="entity-picture" data-src-kind={id ? 'missing' : 'own'}>
      {own ? <IconSvg name={own} size={64} cc="#efe6cf" bg="#2a2f36" /> : <b>{String(d.name ?? '?').slice(0, 1).toUpperCase()}</b>}
    </span>
  );
}

export function EntityCard({ d, onChange }: { d: Rec; onChange: (next: Rec) => void }) {
  const t = useT();
  const lib = useLibraryIndex();
  const nameOf = (id: string) => lib.byId(id)?.name ?? id;
  const polarityOf = (id: string) => (lib.byId(id) as { polarity?: string } | undefined)?.polarity;
  const lines = readable(t, d, nameOf);
  const opp = ((d.ops as Rec[] | undefined) ?? []).some((op) => helpsOpponent(op, polarityOf));
  const media = (d.media ?? {}) as { icon?: string | null; image?: string | null };
  return (
    <section className="card ec" data-testid="entity-card">
      <Picture d={d} />
      <div className="ec-main">
        <h2 className="ec-name" data-testid="entity-name">{String(d.name ?? '') || t('d4.untitled')}</h2>
        <div className="caption" data-testid="entity-type">{typeLine(t, d)}</div>
        {lines.length > 0 && (
          <dl className="ec-stats" data-testid="entity-stats">
            {lines.map((l, i) => <div key={i} data-testid={l.testId}><dt>{l.label}</dt><dd>{l.value}</dd></div>)}
          </dl>
        )}
        {opp && <div className="notice warning smalltext" data-testid="entity-helps-opponent">{t('d4.card.helps_opponent')}</div>}
        <label className="ec-desc">
          <span className="caption">{t('d4.base.flavor')}</span>
          <textarea value={String(d.flavor ?? '')} maxLength={400} rows={3} placeholder={t('d4.card.flavor_ph')}
            onChange={(e) => onChange({ ...d, flavor: e.target.value })} data-testid="entity-flavor" />
        </label>
        {!(media.image || media.icon) && <span className="caption" data-testid="entity-no-media">{t('d4.card.no_media')}</span>}
      </div>
    </section>
  );
}
