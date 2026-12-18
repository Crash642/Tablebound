/**
 * «Игровой контент» (D4): category tiles (with «Все сущности») in the main window, filters by setting,
 * type, status, tag, set and name, a table (icon, unique name, short line, type, setting, sets) with
 * «Изменить» and «Копия» on every row. Server-side filtering and paging.
 */
import { useState } from 'react';
import { ENUMS } from '../../api/schema';
import type { Kind } from '../../api/types';
import { v2, type LibraryItem } from '../../api/v2';
import { linkTo, navigate, setQuery, useRoute } from '../../app/router';
import { LoadState, useLoad } from '../../app/ui';
import { useT } from '../../i18n';
import { invalidateLibrary } from '../libraryIndex';
import { CreateDefinition, EditDefinition, isKind } from './DefinitionCard';

export function ContentSection() {
  const route = useRoute();
  const sub = route.parts[2];
  if (sub === 'new') return <CreateDefinition kind={isKind(route.query.get('kind')) ? (route.query.get('kind') as Kind) : null} returnTo={route.query.get('return')} />;
  if (sub) return <EditDefinition id={decodeURIComponent(sub)} justCreated={route.query.get('created') === '1'} />;
  return <ContentList />;
}

const PAGE = 100;

/** D4: the catalogue's categories (shown in the main window only, never in the sidebar). */
export const CATEGORIES: { id: string; icon: string; kinds: Kind[] }[] = [
  { id: 'all', icon: '▦', kinds: [] },
  { id: 'items', icon: '⚔', kinds: ['weapon', 'gear', 'consumable', 'tool', 'item'] },
  { id: 'characters', icon: '♟', kinds: ['class', 'hero_template', 'npc', 'enemy'] },
  { id: 'world', icon: '▣', kinds: ['world_object'] },
  { id: 'abilities', icon: '✦', kinds: ['ability', 'effect'] },
  { id: 'events', icon: '✧', kinds: ['event', 'encounter'] },
  { id: 'quests', icon: '◇', kinds: ['quest'] },
  { id: 'dialogue', icon: '☰', kinds: ['dialogue', 'group'] },
];
const SETTINGS = ['fantasy', 'scifi'];

function ContentList() {
  const t = useT();
  const q = useRoute().query;
  const cat = CATEGORIES.find((c) => c.id === q.get('cat')) ?? CATEGORIES[0];
  const kindQ = q.get('kind') ?? '';
  const kind = (isKind(kindQ) && (cat.kinds.length === 0 || cat.kinds.includes(kindQ as Kind)) ? kindQ : '') as Kind | '';
  const filter = {
    kind: kind || cat.kinds.join(','),
    subtype: kind ? q.get('subtype') ?? '' : '',
    status: q.get('status') ?? '',
    tag: q.get('tag') ?? '',
    set: q.get('set') ?? '',
    setting: q.get('setting') ?? '',
    q: q.get('q') ?? '',
    sort: (['name', 'kind', 'recent'].includes(q.get('sort') ?? '') ? q.get('sort') : 'name') as 'name' | 'kind' | 'recent',
  };
  // D12: the page lives in the URL, so returning from a card lands on the same place of the full catalogue
  const page = Math.max(0, Number(q.get('page') ?? '0') || 0);
  const [search, setSearch] = useState(filter.q);
  const key = JSON.stringify(filter);
  const list = useLoad((s) => v2.library.page({ ...filter, limit: PAGE, offset: page * PAGE }, s), `${key}#${page}`);
  const tree = useLoad((s) => v2.library.tree(s), 'tree');
  const set = (k: string, v: string | null) => { setQuery('page', null); setQuery(k, v); };
  const pickCat = (id: string) => { setQuery('page', null); setQuery('subtype', null); setQuery('kind', null); setQuery('cat', id === 'all' ? null : id); };
  const count = (kinds: Kind[]) => tree.data ? (kinds.length ? tree.data.kinds.filter((k) => kinds.includes(k.kind)).reduce((n, k) => n + k.count, 0) : tree.data.total) : null;
  const typeValue = kind ? `${kind}${filter.subtype ? `/${filter.subtype}` : ''}` : '';
  const typeOptions = (tree.data?.kinds ?? []).filter((k) => cat.kinds.length === 0 || cat.kinds.includes(k.kind));
  const createHref = `/workshop/content/new${kind || cat.kinds.length === 1 ? `?kind=${kind || cat.kinds[0]}` : ''}`;
  return (
    <div className="ws-content" data-testid="content-catalog">
      <div className="ws-head">
        <div className="grow">
          <h2>{t('ws.section.content')}</h2>
          <p>{t('ws.content_lead')}</p>
        </div>
        <a className="button primary ws-create" href={createHref} onClick={linkTo(createHref)} data-testid="content-create">+ {t('ws.create')}</a>
      </div>
      <div className="ws-cats-label">{t('ws.categories')}</div>
      <div className="ws-cats" role="tablist" aria-label={t('ws.categories')} data-testid="content-categories">
        {CATEGORIES.map((c) => {
          const n = count(c.kinds);
          return (
            <button key={c.id} role="tab" aria-selected={c.id === cat.id} className={`ws-cat${c.id === cat.id ? ' on' : ''}`} onClick={() => pickCat(c.id)} data-testid={`cat-${c.id}`}>
              <span className="ws-cat-icon" aria-hidden="true">{c.icon}</span>
              <span><b>{t(`ws.cat.${c.id}`)}</b><small>{n === null ? '…' : t('ws.count_entities', { n })}</small></span>
            </button>
          );
        })}
      </div>
      <div className="ws-filters" role="search">
        <input type="search" value={search} placeholder={t('common.search_name')} aria-label={t('common.search_name')} data-testid="content-search"
          onChange={(e) => setSearch(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && set('q', search)} onBlur={() => search !== filter.q && set('q', search)} />
        <select value={filter.setting} onChange={(e) => set('setting', e.target.value)} aria-label={t('ws.setting')} data-testid="filter-setting">
          <option value="">{t('ws.all_settings')}</option>
          {[...new Set([...SETTINGS, ...(filter.setting ? [filter.setting] : [])])].map((s) => <option key={s} value={s}>{tOr(t, `ws.setting.${s}`, s)}</option>)}
        </select>
        <select value={typeValue} aria-label={t('field.kind')} data-testid="filter-kind"
          onChange={(e) => { const [k, st] = e.target.value.split('/'); setQuery('page', null); setQuery('subtype', st ?? null); setQuery('kind', k || null); }}>
          <option value="">{t('ws.all_kinds')}</option>
          {typeOptions.map((k) => [
            <option key={k.kind} value={k.kind}>{t(`kind.${k.kind}`)}</option>,
            ...k.subtypes.map((s) => <option key={`${k.kind}/${s.subtype}`} value={`${k.kind}/${s.subtype}`}>{'\u00a0\u00a0'}{tOr(t, `subtype.${s.subtype}`, s.subtype)}</option>),
          ])}
        </select>
        <select value={filter.status} onChange={(e) => set('status', e.target.value)} aria-label={t('field.status')}>
          <option value="">{t('ws.all_statuses')}</option>
          {ENUMS.def_status.map((st) => <option key={st} value={st}>{t(`enum.def_status.${st}`)}</option>)}
        </select>
        <input value={filter.tag} placeholder={t('field.tags')} aria-label={t('field.tags')} className="short" onChange={(e) => set('tag', e.target.value)} />
        <input value={filter.set} placeholder={t('field.sets')} aria-label={t('field.sets')} className="short" onChange={(e) => set('set', e.target.value)} />
        <select value={filter.sort} onChange={(e) => set('sort', e.target.value)} aria-label={t('ws.sort')} data-testid="content-sort">
          {(['name', 'kind', 'recent'] as const).map((o) => <option key={o} value={o}>{t(`ws.sort.${o}`)}</option>)}
        </select>
      </div>
      <LoadState value={list} testId="content">
        {(p) => (
          <>
            <Pager total={p.total} page={page} />
            <Items items={p.items} />
            {p.total > PAGE && <Pager total={p.total} page={page} />}
          </>
        )}
      </LoadState>
    </div>
  );
}

function Pager({ total, page }: { total: number; page: number }) {
  const t = useT();
  const last = Math.max(0, Math.ceil(total / PAGE) - 1);
  const from = total ? page * PAGE + 1 : 0;
  const to = Math.min(total, (page + 1) * PAGE);
  const go = (p: number) => setQuery('page', p ? String(p) : null);
  return (
    <div className="row pager" data-testid="content-pager" data-total={total}>
      <span className="muted grow" data-testid="content-range">{t('ws.range', { from, to, total })}</span>
      <button disabled={page <= 0} onClick={() => go(0)} aria-label={t('ws.first_page')}>«</button>
      <button disabled={page <= 0} onClick={() => go(page - 1)} data-testid="content-prev">‹</button>
      <span className="muted">{t('ws.page', { n: page + 1, of: last + 1 })}</span>
      <button disabled={page >= last} onClick={() => go(page + 1)} data-testid="content-next">›</button>
      <button disabled={page >= last} onClick={() => go(last)} aria-label={t('ws.last_page')} data-testid="content-last">»</button>
    </div>
  );
}

function tOr(t: (k: string) => string, key: string, fallback: string): string {
  const v = t(key);
  return v === key ? fallback : v;
}

const GLYPH: Partial<Record<Kind, string>> = { weapon: '⚔', gear: '⛨', consumable: '✚', tool: '⚒', item: '◆', npc: '♟', enemy: '☠', class: '♜',
  hero_template: '♞', world_object: '▣', ability: '✦', effect: '✺', event: '✧', encounter: '⚑', quest: '◇', dialogue: '☰', group: '⧉' };

function Items({ items }: { items: LibraryItem[] }) {
  const t = useT();
  const [busy, setBusy] = useState<string | null>(null);
  if (items.length === 0) return <p className="muted" data-testid="content-empty">{t('ws.content_empty')}</p>;
  const open = (id: string) => navigate(`/workshop/content/${encodeURIComponent(id)}`);
  const copy = async (id: string) => {
    setBusy(id);
    try {
      const c = await v2.library.clone(id);
      invalidateLibrary();
      open(c.id);
    } finally { setBusy(null); }
  };
  return (
    <table className="ws-table" data-testid="content-items">
      <thead>
        <tr><th>{t('field.name')}</th><th>{t('ws.col_type')}</th><th>{t('ws.setting')}</th><th>{t('ws.col_sets')}</th><th className="ws-right">{t('ws.col_actions')}</th></tr>
      </thead>
      <tbody>
        {items.map((i) => (
          <tr key={i.id} data-testid="content-row">
            <td>
              <a href={`/workshop/content/${encodeURIComponent(i.id)}`} onClick={linkTo(`/workshop/content/${encodeURIComponent(i.id)}`)} className="ws-name item-link">
                {i.icon ? <img className="ws-thumb" src={`/api/v2/media/${encodeURIComponent(i.icon)}`} alt="" onError={(e) => { e.currentTarget.style.visibility = 'hidden'; }} />
                  : <span className="ws-thumb" aria-hidden="true">{GLYPH[i.kind] ?? '•'}</span>}
                <span><b className="item-name">{i.name}</b>{i.hint && <small>{i.hint}</small>}</span>
              </a>
            </td>
            <td>{i.subtype ? tOr(t, `subtype.${i.subtype}`, t(`kind.${i.kind}`)) : t(`kind.${i.kind}`)}
              {i.status && i.status !== 'supported' && <> <span className="pill warn">{t(`enum.def_status.${i.status}`)}</span></>}</td>
            <td>{i.setting ? tOr(t, `ws.setting.${i.setting}`, i.setting) : '—'}</td>
            <td className="muted">{[...(i.sets ?? []), ...(i.tags ?? [])].slice(0, 3).join(', ') || '—'}</td>
            <td>
              <div className="ws-row-actions">
                <button onClick={() => open(i.id)} data-testid="row-edit">{t('ws.edit')}</button>
                <button onClick={() => void copy(i.id)} disabled={busy === i.id} title={t('ws.copy')} aria-label={`${t('ws.copy')}: ${i.name}`} data-testid="row-copy">⧉</button>
              </div>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
