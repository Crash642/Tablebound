/**
 * «Игровой контент»: filters by kind/subtype/status/tag/set + name search, a compact list (small
 * icon when present + unique name), create / open / clone from the list. Server-side filtering.
 */
import { useMemo, useState } from 'react';
import { ENUMS } from '../../api/schema';
import { KINDS, type Kind } from '../../api/types';
import { v2, type LibraryItem } from '../../api/v2';
import { linkTo, navigate, setQuery, useRoute } from '../../app/router';
import { LoadState, useLoad } from '../../app/ui';
import { useT } from '../../i18n';
import { CreateDefinition, EditDefinition, isKind } from './DefinitionCard';

export function ContentSection() {
  const route = useRoute();
  const sub = route.parts[2];
  if (sub === 'new') return <CreateDefinition kind={isKind(route.query.get('kind')) ? (route.query.get('kind') as Kind) : null} returnTo={route.query.get('return')} />;
  if (sub) return <EditDefinition id={decodeURIComponent(sub)} justCreated={route.query.get('created') === '1'} />;
  return <ContentList />;
}

function ContentList() {
  const t = useT();
  const q = useRoute().query;
  const filter = {
    kind: (isKind(q.get('kind')) ? q.get('kind') : '') as Kind | '',
    subtype: q.get('subtype') ?? '',
    status: q.get('status') ?? '',
    tag: q.get('tag') ?? '',
    set: q.get('set') ?? '',
    q: q.get('q') ?? '',
  };
  const [search, setSearch] = useState(filter.q);
  const list = useLoad((s) => v2.library.list({ ...filter, limit: 500 }, s), JSON.stringify(filter));
  return (
    <div className="content-list">
      <div className="filters" role="search">
        <input type="search" value={search} placeholder={t('common.search_name')} aria-label={t('common.search_name')} data-testid="content-search"
          onChange={(e) => setSearch(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && setQuery('q', search)} onBlur={() => setQuery('q', search)} />
        <select value={filter.kind} onChange={(e) => { setQuery('subtype', null); setQuery('kind', e.target.value); }} aria-label={t('field.kind')} data-testid="filter-kind">
          <option value="">{t('ws.all_kinds')}</option>
          {KINDS.map((k) => <option key={k} value={k}>{t(`kind.${k}`)}</option>)}
        </select>
        <SubtypeFilter kind={filter.kind} value={filter.subtype} items={list.data} />
        <select value={filter.status} onChange={(e) => setQuery('status', e.target.value)} aria-label={t('field.status')}>
          <option value="">{t('ws.all_statuses')}</option>
          {ENUMS.def_status.map((s) => <option key={s} value={s}>{t(`enum.def_status.${s}`)}</option>)}
        </select>
        <input value={filter.tag} placeholder={t('field.tags')} aria-label={t('field.tags')} className="short" onChange={(e) => setQuery('tag', e.target.value)} />
        <input value={filter.set} placeholder={t('field.sets')} aria-label={t('field.sets')} className="short" onChange={(e) => setQuery('set', e.target.value)} />
        <span className="grow" />
        <a className="button primary" href={`/workshop/content/new${filter.kind ? `?kind=${filter.kind}` : ''}`}
          onClick={linkTo(`/workshop/content/new${filter.kind ? `?kind=${filter.kind}` : ''}`)} data-testid="content-create">{t('ws.create')}</a>
      </div>
      <LoadState value={list} testId="content">
        {(items) => <Items items={items} />}
      </LoadState>
    </div>
  );
}

function SubtypeFilter({ kind, value, items }: { kind: Kind | ''; value: string; items: LibraryItem[] | undefined }) {
  const t = useT();
  const options = useMemo(() => [...new Set((items ?? []).map((i) => i.subtype).filter((x): x is string => !!x))].sort(), [items]);
  if (!kind) return null;
  const all = value && !options.includes(value) ? [value, ...options] : options;
  return (
    <select value={value} onChange={(e) => setQuery('subtype', e.target.value)} aria-label={t('field.subtype')} data-testid="filter-subtype">
      <option value="">{t('ws.all_subtypes')}</option>
      {all.map((s) => <option key={s} value={s}>{s}</option>)}
    </select>
  );
}

function Items({ items }: { items: LibraryItem[] }) {
  const t = useT();
  if (items.length === 0) return <p className="muted" data-testid="content-empty">{t('ws.content_empty')}</p>;
  return (
    <ul className="item-list" data-testid="content-items">
      {items.map((i) => (
        <li key={i.id}>
          <a href={`/workshop/content/${encodeURIComponent(i.id)}`} onClick={linkTo(`/workshop/content/${encodeURIComponent(i.id)}`)} className="item-link">
            {i.icon ? <img className="item-icon" src={`/api/library/assets/${encodeURIComponent(i.icon)}`} alt="" onError={(e) => { e.currentTarget.style.visibility = 'hidden'; }} /> : <span className="item-icon placeholder" aria-hidden="true" />}
            <span className="item-name">{i.name}</span>
            <span className="muted">{t(`kind.${i.kind}`)}{i.subtype ? ` · ${i.subtype}` : ''}</span>
            {i.status && i.status !== 'supported' && <span className="pill warn">{t(`enum.def_status.${i.status}`)}</span>}
          </a>
          <button className="ghost" onClick={() => navigate(`/workshop/content/${encodeURIComponent(i.id)}`)} aria-label={t('common.open')}>›</button>
        </li>
      ))}
    </ul>
  );
}
