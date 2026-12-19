/**
 * «Игровой контент» (D4 v3 reference): heading + «+ Создать», the large category switch in the main window
 * («Все сущности» and seven categories with counts — never in the sidebar), search, setting, type, set, tag,
 * sort, «N из M», and the table (glyph or icon + unique name + short line, type, setting, sets, «Изменить» and
 * a copy). Filtering and paging are done by the server (the catalogue can exceed a thousand entries); the state
 * lives in the URL so coming back from a card lands in the same place.
 */
import { useMemo, useState } from 'react';
import type { Kind } from '../../api/types';
import { v2, type LibraryFilter, type LibraryItem } from '../../api/v2';
import { linkTo, navigate, setQuery, useRoute } from '../../app/router';
import { describeError, LoadState, useLoad } from '../../app/ui';
import { imageSrc } from '../../game/api';
import { useT } from '../../i18n';
import { SETTINGS } from '../campaigns/ParamsForm';
import { invalidateLibrary, useLibraryIndex } from '../libraryIndex';
import { Empty, showToast, tOr } from '../ui';
import { ContentConstructor } from './Constructor';
import { EditCard } from './EditCard';
import { ALL_TYPES, CATEGORIES, kindsOf, type CategoryId, type TypeDef } from './taxonomy';

export function ContentSection() {
  const route = useRoute();
  const sub = route.parts[2];
  if (sub === 'new') return <ContentConstructor key={route.query.toString()} />;
  if (sub) return <EditCard key={sub} id={decodeURIComponent(sub)} justCreated={route.query.get('created') === '1'} />;
  return <Catalogue />;
}

const PAGE = 100;

/** Kinds whose types the server can tell apart in a filter (by kind alone or kind + subtype). */
const SERVER_TYPED = (ty: TypeDef) => ALL_TYPES.filter((x) => x.kind === ty.kind).length === 1 || ty.kind === 'world_object' || ty.kind === 'event';

/** Options of the type filter for a category: a type, or the whole kind when the server cannot split it. */
function typeOptions(cat: CategoryId | null): { value: string; kind: Kind; label: (t: ReturnType<typeof useT>) => string }[] {
  const types = cat ? CATEGORIES.find((c) => c.id === cat)!.types : ALL_TYPES;
  const out: ReturnType<typeof typeOptions> = [];
  for (const ty of types) {
    if (SERVER_TYPED(ty)) out.push({ value: ty.id, kind: ty.kind, label: (t) => t(`d4.type.${ty.id}`) });
    else if (!out.some((o) => o.value === `kind:${ty.kind}`)) out.push({ value: `kind:${ty.kind}`, kind: ty.kind, label: (t) => t(`kind.${ty.kind}`) });
  }
  return out;
}

function filterOf(typeValue: string, cat: CategoryId | null): Pick<LibraryFilter, 'kind' | 'subtype'> {
  if (typeValue.startsWith('kind:')) return { kind: typeValue.slice(5) };
  const ty = ALL_TYPES.find((x) => x.id === typeValue);
  if (ty) {
    const sub = ty.kind === 'world_object' ? String(ty.preset.subtype) : ty.kind === 'event' ? String(ty.preset.category) : '';
    return { kind: ty.kind, subtype: sub };
  }
  return { kind: cat ? kindsOf(cat).join(',') : '', subtype: '' };
}

/** The human type of a catalogue row (a summary has only kind + subtype). */
export function rowType(t: ReturnType<typeof useT>, i: LibraryItem): { label: string; glyph: string } {
  const cands = ALL_TYPES.filter((x) => x.kind === i.kind);
  const ty = cands.length === 1 ? cands[0]
    : i.kind === 'world_object' ? cands.find((x) => x.preset.subtype === i.subtype)
      : i.kind === 'event' ? cands.find((x) => x.preset.category === i.subtype) : undefined;
  if (ty) return { label: t(`d4.type.${ty.id}`), glyph: ty.glyph };
  return { label: t(`kind.${i.kind}`), glyph: cands[0]?.glyph ?? '◇' };
}

function Catalogue() {
  const t = useT();
  const q = useRoute().query;
  const cat = (CATEGORIES.some((c) => c.id === q.get('cat')) ? q.get('cat') : null) as CategoryId | null;
  const opts = typeOptions(cat);
  const typeValue = opts.some((o) => o.value === q.get('type')) ? q.get('type')! : '';
  const sortQ = q.get('sort') === 'date' ? 'date' : 'name';
  const filter: LibraryFilter = {
    ...filterOf(typeValue, cat),
    setting: q.get('setting') ?? '',
    set: q.get('set') ?? '',
    tag: q.get('tag') ?? '',
    q: q.get('q') ?? '',
    sort: sortQ === 'date' ? 'recent' : 'name',
  };
  const page = Math.max(0, Number(q.get('page') ?? '0') || 0);
  const [search, setSearch] = useState(filter.q ?? '');
  const [tag, setTag] = useState(filter.tag ?? '');
  const list = useLoad((s) => v2.library.page({ ...filter, limit: PAGE, offset: page * PAGE }, s), `${JSON.stringify(filter)}#${page}`);
  const tree = useLoad((s) => v2.library.tree(s), 'content-tree');
  const idx = useLibraryIndex();
  const sets = useMemo(() => [...new Set((idx.items ?? []).flatMap((i) => i.sets ?? []))].sort(), [idx.items]);
  const set = (k: string, v: string | null) => { setQuery('page', null); setQuery(k, v); };
  const pickCat = (id: CategoryId | null) => { setQuery('page', null); setQuery('type', null); setQuery('cat', id); };
  const count = (c: CategoryId | null) => {
    if (!tree.data) return null;
    if (!c) return tree.data.total;
    const kinds = kindsOf(c);
    return tree.data.kinds.filter((k) => kinds.includes(k.kind)).reduce((n, k) => n + k.count, 0);
  };
  const createHref = '/workshop/content/new';
  const strip: { id: CategoryId | null; icon: string }[] = [{ id: null, icon: '▦' }, ...CATEGORIES.map((c) => ({ id: c.id, icon: c.icon }))];
  return (
    <div className="page" data-testid="content-catalog">
      <div className="heading">
        <div><h1>{t('ws.section.content')}</h1><p>{t('d4.lead.content')}</p></div>
        <button type="button" className="primary headline-btn" onClick={() => navigate(createHref)} data-testid="content-create">+ {t('d4.create')}</button>
      </div>
      <div className="section-label">{t('d4.content.categories')}</div>
      <div className="category-strip" role="tablist" aria-label={t('d4.content.categories')} data-testid="content-categories">
        {strip.map((c) => {
          const n = count(c.id);
          const on = c.id === cat;
          return (
            <button key={c.id ?? 'all'} type="button" role="tab" aria-selected={on} className={`catbtn${on ? ' active' : ''}`} onClick={() => pickCat(c.id)} data-testid={`cat-${c.id ?? 'all'}`}>
              <span className="symbol" aria-hidden="true">{c.icon}</span>
              <span className="grow"><b>{t(`d4.cat.${c.id ?? 'all'}`)}</b><small>{n === null ? '…' : t('d4.cat.count', { count: n })}</small></span>
            </button>
          );
        })}
      </div>
      <div className="toolbar" role="search">
        <input type="search" value={search} placeholder={t('d4.search_name')} aria-label={t('d4.search_name')} data-testid="content-search"
          onChange={(e) => setSearch(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && set('q', search)} onBlur={() => search !== filter.q && set('q', search)} />
        <select value={filter.setting} onChange={(e) => set('setting', e.target.value)} aria-label={t('d4.setting')} data-testid="filter-setting">
          <option value="">{t('ws.all_settings')}</option>
          {[...new Set([...SETTINGS, ...(filter.setting ? [filter.setting] : [])])].map((s) => <option key={s} value={s}>{tOr(t, `ws.setting.${s}`, s)}</option>)}
        </select>
        <select value={typeValue} onChange={(e) => set('type', e.target.value)} aria-label={t('d4.filter.type')} data-testid="filter-type">
          <option value="">{t('d4.filter.all_types')}</option>
          {opts.map((o) => <option key={o.value} value={o.value}>{o.label(t)}</option>)}
        </select>
        <select value={filter.set} onChange={(e) => set('set', e.target.value)} aria-label={t('d4.filter.set')} data-testid="filter-set">
          <option value="">{t('d4.filter.all_sets')}</option>
          {[...new Set([...sets, ...(filter.set ? [filter.set] : [])])].map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <input value={tag} placeholder={t('d4.tag')} aria-label={t('d4.tag')} style={{ maxWidth: 130 }} data-testid="filter-tag"
          onChange={(e) => setTag(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && set('tag', tag.trim())} onBlur={() => tag.trim() !== filter.tag && set('tag', tag.trim())} />
        <select value={sortQ} onChange={(e) => set('sort', e.target.value === 'name' ? null : e.target.value)} aria-label={t('ws.sort')} data-testid="content-sort">
          <option value="name">{t('d4.sort.name')}</option>
          <option value="date">{t('d4.sort.date')}</option>
        </select>
        <span className="caption" data-testid="result-count">{list.data && tree.data ? t('d4.n_of', { n: list.data.total, total: tree.data.total }) : ''}</span>
      </div>
      <LoadState value={list} testId="content">
        {(p) => (
          <>
            <Rows items={p.items} filtered={!!(filter.q || filter.tag || filter.set || filter.setting || typeValue || cat)} />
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
    <div className="pager" data-testid="content-pager" data-total={total}>
      <span className="grow" data-testid="content-range">{t('ws.range', { from, to, total })}</span>
      <button type="button" className="small" disabled={page <= 0} onClick={() => go(0)} aria-label={t('ws.first_page')}>«</button>
      <button type="button" className="small" disabled={page <= 0} onClick={() => go(page - 1)} data-testid="content-prev">‹</button>
      <span className="caption">{t('ws.page', { n: page + 1, of: last + 1 })}</span>
      <button type="button" className="small" disabled={page >= last} onClick={() => go(page + 1)} data-testid="content-next">›</button>
      <button type="button" className="small" disabled={page >= last} onClick={() => go(last)} aria-label={t('ws.last_page')} data-testid="content-last">»</button>
    </div>
  );
}

function Glyph({ item, glyph }: { item: LibraryItem; glyph: string }) {
  const [bad, setBad] = useState(false);
  return (
    <span className="glyph" aria-hidden="true">
      {item.icon && !bad ? <img src={imageSrc(item.icon)} alt="" onError={() => setBad(true)} /> : glyph}
    </span>
  );
}

function Rows({ items, filtered }: { items: LibraryItem[]; filtered: boolean }) {
  const t = useT();
  const [busy, setBusy] = useState<string | null>(null);
  if (!items.length) return <Empty testId="content-empty">{filtered ? t('d4.nothing_found') : t('ws.content_empty')}</Empty>;
  const href = (id: string) => `/workshop/content/${encodeURIComponent(id)}`;
  const copy = async (i: LibraryItem) => {
    setBusy(i.id);
    try {
      const c = await v2.library.clone(i.id);
      invalidateLibrary();
      showToast(t('d4.copied', { name: c.name }));
      navigate(href(c.id));
    } catch (e) {
      showToast(describeError(e), 'err');
    } finally { setBusy(null); }
  };
  return (
    <div className="tablebox">
      <table className="table" data-testid="content-items">
        <thead>
          <tr><th>{t('d4.col.name')}</th><th>{t('d4.col.type')}</th><th className="hide-small">{t('d4.setting')}</th><th className="hide-mobile">{t('d4.col.sets')}</th><th>{t('d4.col.actions')}</th></tr>
        </thead>
        <tbody>
          {items.map((i) => {
            const ty = rowType(t, i);
            return (
              <tr key={i.id} data-testid="content-row">
                <td className="namecell">
                  <div className="row">
                    <Glyph item={i} glyph={ty.glyph} />
                    <div className="grow">
                      <a className="namebtn item-name" href={href(i.id)} onClick={linkTo(href(i.id))} data-testid="item-name">{i.name}</a>
                      <div className="desc">{i.hint || t('d4.no_description')}</div>
                    </div>
                  </div>
                </td>
                <td>{ty.label}{i.status && i.status !== 'supported' ? <span className="pill warn" style={{ marginLeft: 6 }}>{t(`enum.def_status.${i.status}`)}</span> : null}</td>
                <td className="hide-small">{tOr(t, `ws.setting.${i.setting ?? 'fantasy'}`, i.setting ?? '—')}</td>
                <td className="hide-mobile">{i.kind === 'group' && i.subtype ? t(`d4.purpose.${i.subtype}`) : (i.sets ?? []).join(', ') || '—'}</td>
                <td>
                  <div className="actions">
                    <button type="button" className="small" onClick={() => navigate(href(i.id))} data-testid="row-edit">{t('d4.edit')}</button>
                    <button type="button" className="small" onClick={() => void copy(i)} disabled={busy === i.id} title={t('d4.make_copy')} aria-label={`${t('d4.make_copy')}: ${i.name}`} data-testid="row-copy">⧉</button>
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
