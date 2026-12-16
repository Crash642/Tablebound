/** «Карты и сцены»: the prepared map library and the map editor. */
import { useState } from 'react';
import { v2, type MapSummary } from '../../api/v2';
import { linkTo, useRoute } from '../../app/router';
import { LoadState, useLoad } from '../../app/ui';
import { useT } from '../../i18n';
import { ImportPanel } from '../ImportPanel';
import { MapEditorV2 } from './MapEditorV2';

export function MapsSection() {
  const route = useRoute();
  const sub = route.parts[2];
  const ret = route.query.get('return');
  if (sub === 'new') return <MapEditorV2 key="new" id={null} returnTo={ret} />;
  if (sub) return <MapEditorV2 key={sub} id={decodeURIComponent(sub)} returnTo={ret} />;
  return <MapList />;
}

function MapList() {
  const t = useT();
  const maps = useLoad((s) => v2.maps.list(s), 'maps');
  const [q, setQ] = useState('');
  const [importing, setImporting] = useState(false);
  return (
    <div className="content-list">
      <div className="filters">
        <button onClick={() => setImporting((x) => !x)} aria-expanded={importing} data-testid="import-toggle">{t('ws.import.title')}</button>
        <input type="search" value={q} placeholder={t('common.search_name')} aria-label={t('common.search_name')} onChange={(e) => setQ(e.target.value)} />
        <span className="grow" />
        <a className="button primary" href="/workshop/maps/new" onClick={linkTo('/workshop/maps/new')} data-testid="map-create">{t('ws.map.create')}</a>
      </div>
      {importing && <ImportPanel onDone={maps.reload} />}
      <LoadState value={maps} testId="maps">
        {(items) => <Items items={items.filter((m) => !q || m.name.toLocaleLowerCase().includes(q.toLocaleLowerCase()))} />}
      </LoadState>
    </div>
  );
}

function Items({ items }: { items: MapSummary[] }) {
  const t = useT();
  if (!items.length) return <p className="muted" data-testid="maps-empty">{t('ws.map.empty')}</p>;
  return (
    <ul className="item-list" data-testid="map-items">
      {items.map((m) => {
        const grid = m.grid && typeof m.grid === 'object' ? `${m.grid.cols}×${m.grid.rows}` : m.grid ? t('ws.map.has_grid') : t('ws.map.no_grid');
        return (
          <li key={m.id}>
            <a className="item-link" href={`/workshop/maps/${encodeURIComponent(m.id)}`} onClick={linkTo(`/workshop/maps/${encodeURIComponent(m.id)}`)}>
              <span className="item-name">{m.name}</span>
              <span className="muted">{grid}{m.version ? ` · v${m.version}` : ''}</span>
            </a>
          </li>
        );
      })}
    </ul>
  );
}
