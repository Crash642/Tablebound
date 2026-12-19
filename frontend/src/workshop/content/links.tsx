/**
 * «Связи»: direct references of a definition to other library entities, as rows «Назначение → Цель» (the
 * reference layout). Each purpose is a real reference field of the kind (an enemy's abilities and loot group, a
 * class's starting kit, an NPC's dialogues...); targets are picked by their unique human name. Groups of opening
 * and filling of containers/doors are NOT here: they are properties of the object (fill group) and of its actions
 * (open group).
 */
import { useState } from 'react';
import type { Kind } from '../../api/types';
import { useT } from '../../i18n';
import { RefSelect } from '../forms/fields';
import { useLibraryIndex } from '../libraryIndex';
import { Field } from '../ui';
import { getPath, setPath, type Rec } from './model';
import { ITEM_KINDS } from './props';

export interface LinkRole { id: string; path: string; kinds: Kind[]; purpose?: string; single?: boolean; when?: (d: Rec) => boolean }

const LINKS: Partial<Record<Kind, LinkRole[]>> = {
  class: [
    { id: 'ability', path: 'abilities', kinds: ['ability'] },
    { id: 'starting_item', path: 'starting_items', kinds: ITEM_KINDS },
  ],
  hero_template: [
    { id: 'item', path: 'items', kinds: ITEM_KINDS },
    { id: 'equipped', path: 'equipped', kinds: ['weapon', 'gear'] },
  ],
  npc: [
    { id: 'dialogue', path: 'dialogues', kinds: ['dialogue'] },
    { id: 'ability', path: 'body.abilities', kinds: ['ability'], when: (d) => !!d.body },
  ],
  enemy: [
    { id: 'ability', path: 'body.abilities', kinds: ['ability'] },
    { id: 'loot', path: 'loot_group', kinds: ['group'], purpose: 'loot', single: true },
  ],
  encounter: [{ id: 'reward', path: 'reward_group', kinds: ['group'], purpose: 'reward', single: true }],
};

export const linkRolesOf = (d: Rec) => (LINKS[d.kind as Kind] ?? []).filter((r) => !r.when || r.when(d));

interface Row { role: string; target: string }

function rowsOf(d: Rec): Row[] {
  return linkRolesOf(d).flatMap((r) => {
    const v = getPath(d, r.path);
    if (r.single) return typeof v === 'string' && v ? [{ role: r.id, target: v }] : [];
    return Array.isArray(v) ? (v as string[]).map((target) => ({ role: r.id, target })) : [];
  });
}

export const linkCount = (d: Rec) => rowsOf(d).length;

function withRow(d: Rec, r: LinkRole, target: string): Rec {
  if (r.single) return setPath(d, r.path, target);
  const cur = (getPath(d, r.path) as string[] | undefined) ?? [];
  return cur.includes(target) ? d : setPath(d, r.path, [...cur, target]);
}
function withoutRow(d: Rec, r: LinkRole, target: string): Rec {
  if (r.single) return setPath(d, r.path, null);
  return setPath(d, r.path, ((getPath(d, r.path) as string[] | undefined) ?? []).filter((x) => x !== target));
}

export function LinksPart({ d, onChange }: { d: Rec; onChange: (d: Rec) => void }) {
  const t = useT();
  const idx = useLibraryIndex();
  const roles = linkRolesOf(d);
  const [pending, setPending] = useState<string[]>([]);   // new rows: a purpose without a target yet
  if (!roles.length) return <p className="caption">{t('d4.link.none')}</p>;
  const rows = rowsOf(d);
  const role = (id: string) => roles.find((r) => r.id === id)!;
  const free = (r: LinkRole) => !r.single || !rows.some((x) => x.role === r.id);
  const firstFree = roles.find(free)?.id;
  return (
    <div className="stack" data-testid="links">
      <p className="caption">{t('d4.link.lead')}</p>
      {rows.map((row) => (
        <div key={`${row.role}:${row.target}`} className="row" style={{ alignItems: 'flex-end' }} data-testid="link-row">
          <div style={{ width: 210, flex: 'none' }}>
            <Field label={t('d4.link.role')}><input readOnly value={t(`d4.link.${row.role}`)} /></Field>
          </div>
          <div className="grow">
            <Field label={t('d4.link.target')}>
              <RefSelect kinds={role(row.role).kinds} purpose={role(row.role).purpose} value={row.target}
                onChange={(v) => onChange(v ? withRow(withoutRow(d, role(row.role), row.target), role(row.role), v) : withoutRow(d, role(row.role), row.target))} />
            </Field>
          </div>
          <button type="button" className="icon danger" onClick={() => onChange(withoutRow(d, role(row.role), row.target))}
            aria-label={`${t('common.remove')}: ${idx.byId(row.target)?.name ?? ''}`} data-testid="link-remove">×</button>
        </div>
      ))}
      {pending.map((p, i) => (
        <div key={`p${i}`} className="row" style={{ alignItems: 'flex-end' }} data-testid="link-row-new">
          <div style={{ width: 210, flex: 'none' }}>
            <Field label={t('d4.link.role')}>
              <select value={p} onChange={(e) => setPending(pending.map((x, j) => (j === i ? e.target.value : x)))} data-testid="link-role">
                {roles.filter((r) => free(r) || r.id === p).map((r) => <option key={r.id} value={r.id}>{t(`d4.link.${r.id}`)}</option>)}
              </select>
            </Field>
          </div>
          <div className="grow">
            <Field label={t('d4.link.target')}>
              <RefSelect kinds={role(p).kinds} purpose={role(p).purpose} value="" testId="link-target"
                onChange={(v) => { if (v) { onChange(withRow(d, role(p), v)); setPending(pending.filter((_, j) => j !== i)); } }} />
            </Field>
          </div>
          <button type="button" className="icon danger" onClick={() => setPending(pending.filter((_, j) => j !== i))} aria-label={t('common.remove')}>×</button>
        </div>
      ))}
      {pending.length > 0 && <p className="caption">{t(`d4.link.${pending[pending.length - 1]}.what`)}</p>}
      <button type="button" className="block" disabled={!firstFree} onClick={() => firstFree && setPending([...pending, firstFree])} data-testid="add-link">+ {t('d4.link.add')}</button>
    </div>
  );
}
