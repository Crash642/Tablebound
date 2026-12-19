/**
 * «Карты и сцены» (D4 v3): reusable maps as a card grid (thumbnail, grid size, name, description, objects,
 * free cells, story points, setting · version), search, setting and tag filters, sort, «Открыть редактор»
 * and a copy. The map editor itself lives in ./MapEditor.
 */
import { useMemo, useState } from 'react';
import { v2, type MapSummary } from '../../api/v2';
import { navigate, useRoute } from '../../app/router';
import { describeError, LoadState, useLoad } from '../../app/ui';
import { imageSrc } from '../../game/api';
import { useT } from '../../i18n';
import { newId } from '../ids';
import { SETTINGS } from '../campaigns/ParamsForm';
import { Empty, norm, Pill, showToast, tOr } from '../ui';
import { MapEditor } from './MapEditor';

export function MapsSection() {
  const route = useRoute();
  const sub = route.parts[2];
  const ret = route.query.get('return');
  if (sub === 'new') return <MapEditor key="new" id={null} returnTo={ret} />;
  if (sub) return <MapEditor key={sub} id={decodeURIComponent(sub)} returnTo={ret} />;
  return <MapCatalog />;
}

function MapCatalog() {
  const t = useT();
  const maps = useLoad((s) => v2.maps.list(s), 'maps');
  const [f, setF] = useState({ q: '', setting: '', grid: '', tag: '', sort: 'name' });
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  const pick = (items: MapSummary[]) => {
    const q = norm(f.q), tag = norm(f.tag);
    return items.filter((m) => (!q || norm(`${m.name} ${m.description ?? ''}`).includes(q))
      && (!tag || (m.tags ?? []).some((x) => norm(x).includes(tag)))
      && (!f.setting || m.setting === f.setting)
      && (!f.grid || (f.grid === 'grid' ? !!m.grid : !m.grid)))
      .sort((a, b) => (f.sort === 'date' ? String(b.created_at ?? '').localeCompare(String(a.created_at ?? '')) : a.name.localeCompare(b.name)));
  };
  return (
    <div className="page" data-testid="map-catalog">
      <div className="heading">
        <div><h1>{t('ws.section.maps')}</h1><p>{t('d4.lead.maps')}</p></div>
        <button className="primary headline-btn" onClick={() => navigate('/workshop/maps/new')} data-testid="map-create">+ {t('d4.create')}</button>
      </div>
      <div className="toolbar" role="search">
        <input type="search" placeholder={t('d4.search_name')} value={f.q} onChange={set('q')} aria-label={t('d4.search_name')} data-testid="map-search" />
        <select value={f.setting} onChange={set('setting')} aria-label={t('d4.setting')}>
          <option value="">{t('ws.all_settings')}</option>
          {SETTINGS.map((s) => <option key={s} value={s}>{tOr(t, `ws.setting.${s}`, s)}</option>)}
        </select>
        <select value={f.grid} onChange={set('grid')} aria-label={t('d4.map.grid_filter')}>
          <option value="">{t('d4.map.any_grid')}</option>
          <option value="grid">{t('d4.map.with_grid')}</option>
          <option value="nogrid">{t('d4.map.without_grid')}</option>
        </select>
        <input placeholder={t('d4.tag')} value={f.tag} onChange={set('tag')} style={{ maxWidth: 130 }} aria-label={t('d4.tag')} />
        <select value={f.sort} onChange={set('sort')} aria-label={t('ws.sort')}>
          <option value="name">{t('d4.sort.name')}</option>
          <option value="date">{t('d4.sort.date')}</option>
        </select>
        <LoadState value={maps}>{(items) => <span className="caption" data-testid="result-count">{t('d4.n_of', { n: pick(items).length, total: items.length })}</span>}</LoadState>
      </div>
      <LoadState value={maps} testId="maps">
        {(items) => <Tiles items={pick(items)} all={items} reload={maps.reload} />}
      </LoadState>
    </div>
  );
}

function Tiles({ items, all, reload }: { items: MapSummary[]; all: MapSummary[]; reload: () => void }) {
  const t = useT();
  const [busy, setBusy] = useState<string | null>(null);
  const names = useMemo(() => new Set(all.map((m) => norm(m.name))), [all]);
  if (!items.length) return <Empty testId="maps-empty">{all.length ? t('d4.nothing_found') : t('ws.map.empty')}</Empty>;
  const copy = async (m: MapSummary) => {
    setBusy(m.id);
    try {
      const src = await v2.maps.get(m.id);
      let name = t('d4.copy_name', { name: m.name });
      for (let i = 2; names.has(norm(name)); i++) name = t('d4.copy_name_n', { name: m.name, n: i });
      const body = { ...src, id: newId('map', name), name, version: undefined };
      const made = await v2.maps.create(body);
      showToast(t('d4.copied', { name }));
      reload();
      navigate(`/workshop/maps/${encodeURIComponent(made?.id ?? body.id)}`);
    } catch (e) {
      showToast(describeError(e), 'err');
    } finally { setBusy(null); }
  };
  return (
    <div className="catalog-grid" data-testid="map-items">
      {items.map((m) => (
        <article className="tile" key={m.id} data-testid="map-tile">
          <div className={`heroimg${m.image ? '' : ' noimg'}`} style={m.image ? { backgroundImage: `url('${imageSrc(m.image)}')` } : undefined}>
            {!m.image && <span className="glyph-big" aria-hidden="true">▧</span>}
            <Pill>{m.grid ? t('d4.map.cells', { cols: m.grid.cols, rows: m.grid.rows }) : t('ws.map.no_grid')}</Pill>
          </div>
          <div className="tilebody">
            <h2 className="item-name">{m.name}</h2>
            <p>{m.description || t('d4.no_description')}</p>
            <div className="tilemeta">
              <span>{t('d4.map.objects_n', { count: m.objects ?? 0 })}</span>
              {m.free_cells != null && <span>{t('d4.map.free_n', { count: m.free_cells })}</span>}
              {!!m.story_points && <span>{t('d4.map.story_n', { count: m.story_points })}</span>}
            </div>
            <div className="tilemeta">{tOr(t, `ws.setting.${m.setting ?? 'fantasy'}`, m.setting ?? '')} · v{m.version ?? 1}{(m.tags ?? []).length ? ` · ${(m.tags ?? []).slice(0, 3).join(', ')}` : ''}</div>
            <div className="tilefoot">
              <button className="primary" onClick={() => navigate(`/workshop/maps/${encodeURIComponent(m.id)}`)} data-testid="map-open">{t('d4.open_editor')}</button>
              <button onClick={() => void copy(m)} disabled={busy === m.id} title={t('d4.make_copy')} aria-label={`${t('d4.make_copy')}: ${m.name}`} data-testid="map-copy">⧉</button>
            </div>
          </div>
        </article>
      ))}
    </div>
  );
}
