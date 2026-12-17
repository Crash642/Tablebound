/**
 * «Игровой контент»: filters by kind/subtype/status/tag/set + name search, a compact list (small
 * icon when present + unique name), create / open / clone from the list. Server-side filtering.
 */
import { useMemo, useState } from 'react';
import { ENUMS } from '../../api/schema';
import { KINDS, type Kind } from '../../api/types';
import { v2, type LibraryItem, type LibraryTree } from '../../api/v2';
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

const PAGE = 100;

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
    sort: (['name', 'kind', 'recent'].includes(q.get('sort') ?? '') ? q.get('sort') : 'name') as 'name' | 'kind' | 'recent',
  };
  // D12: the page lives in the URL, so returning from a card lands on the same place of the full catalogue
  const page = Math.max(0, Number(q.get('page') ?? '0') || 0);
  const [search, setSearch] = useState(filter.q);
  const key = JSON.stringify(filter);
  const list = useLoad((s) => v2.library.page({ ...filter, limit: PAGE, offset: page * PAGE }, s), `${key}#${page}`);
  const tree = useLoad((s) => v2.library.tree(s), 'tree');
  const set = (k: string, v: string | null) => { setQuery('page', null); setQuery(k, v); };
  return (
    <div className="content-browser">
      <CatalogTree tree={tree.data ?? null} kind={filter.kind} subtype={filter.subtype} />
      <div className="content-list">
        <div className="filters" role="search">
          <input type="search" value={search} placeholder={t('common.search_name')} aria-label={t('common.search_name')} data-testid="content-search"
            onChange={(e) => setSearch(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && set('q', search)} onBlur={() => search !== filter.q && set('q', search)} />
          <select value={filter.kind} onChange={(e) => { setQuery('subtype', null); set('kind', e.target.value); }} aria-label={t('field.kind')} data-testid="filter-kind">
            <option value="">{t('ws.all_kinds')}</option>
            {KINDS.map((k) => <option key={k} value={k}>{t(`kind.${k}`)}</option>)}
          </select>
          <SubtypeFilter kind={filter.kind} value={filter.subtype} tree={tree.data ?? null} onChange={(v) => set('subtype', v)} />
          <select value={filter.status} onChange={(e) => set('status', e.target.value)} aria-label={t('field.status')}>
            <option value="">{t('ws.all_statuses')}</option>
            {ENUMS.def_status.map((st) => <option key={st} value={st}>{t(`enum.def_status.${st}`)}</option>)}
          </select>
          <input value={filter.tag} placeholder={t('field.tags')} aria-label={t('field.tags')} className="short" onChange={(e) => set('tag', e.target.value)} />
          <input value={filter.set} placeholder={t('field.sets')} aria-label={t('field.sets')} className="short" onChange={(e) => set('set', e.target.value)} />
          <select value={filter.sort} onChange={(e) => set('sort', e.target.value)} aria-label={t('ws.sort')} data-testid="content-sort">
            {(['name', 'kind', 'recent'] as const).map((o) => <option key={o} value={o}>{t(`ws.sort.${o}`)}</option>)}
          </select>
          <span className="grow" />
          <a className="button primary" href={`/workshop/content/new${filter.kind ? `?kind=${filter.kind}` : ''}`}
            onClick={linkTo(`/workshop/content/new${filter.kind ? `?kind=${filter.kind}` : ''}`)} data-testid="content-create">{t('ws.create')}</a>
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

/** D12: kinds → subtypes with counts of the whole catalogue (from the server), a click filters the list. */
function CatalogTree({ tree, kind, subtype }: { tree: LibraryTree | null; kind: string; subtype: string }) {
  const t = useT();
  if (!tree) return <nav className="catalog-tree" aria-busy="true" />;
  const pick = (k: string | null, s: string | null) => { setQuery('page', null); setQuery('subtype', s); setQuery('kind', k); };
  return (
    <nav className="catalog-tree" aria-label={t('ws.catalog_tree')} data-testid="catalog-tree">
      <button className={`tree-node ${!kind ? 'on' : ''}`} onClick={() => pick(null, null)}>{t('ws.all_kinds')} <span className="muted">{tree.total}</span></button>
      <ul>
        {tree.kinds.map((k) => (
          <li key={k.kind}>
            <button className={`tree-node ${kind === k.kind && !subtype ? 'on' : ''}`} onClick={() => pick(k.kind, null)} data-testid={`tree-${k.kind}`}>
              {t(`kind.${k.kind}`)} <span className="muted">{k.count}</span>{k.unsupported > 0 && <span className="pill warn" title={t('ws.unsupported_count')}>{k.unsupported}</span>}
            </button>
            {kind === k.kind && k.subtypes.length > 0 && (
              <ul>
                {k.subtypes.map((s) => (
                  <li key={s.subtype}>
                    <button className={`tree-node sub ${subtype === s.subtype ? 'on' : ''}`} onClick={() => pick(k.kind, s.subtype)}>
                      {tOr(t, `subtype.${s.subtype}`, s.subtype)} <span className="muted">{s.count}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
    </nav>
  );
}

function tOr(t: (k: string) => string, key: string, fallback: string): string {
  const v = t(key);
  return v === key ? fallback : v;
}

function SubtypeFilter({ kind, value, tree, onChange }: { kind: Kind | ''; value: string; tree: LibraryTree | null; onChange: (v: string) => void }) {
  const t = useT();
  const options = useMemo(() => (tree?.kinds.find((k) => k.kind === kind)?.subtypes ?? []).map((s) => s.subtype), [tree, kind]);
  if (!kind) return null;
  const all = value && !options.includes(value) ? [value, ...options] : options;
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} aria-label={t('field.subtype')} data-testid="filter-subtype">
      <option value="">{t('ws.all_subtypes')}</option>
      {all.map((s) => <option key={s} value={s}>{tOr(t, `subtype.${s}`, s)}</option>)}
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
            {i.icon ? <img className="item-icon" src={`/api/v2/media/${encodeURIComponent(i.icon)}`} alt="" onError={(e) => { e.currentTarget.style.visibility = 'hidden'; }} /> : <span className="item-icon placeholder" aria-hidden="true" />}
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
