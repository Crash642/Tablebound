/**
 * Choosing a place on a map in a window over the form: the cells of an event (W25) and the area an action opens (W21).
 * Both use the board of the map editors, with its zoom; nothing in the form changes until «Choose» is pressed.
 */
import { createContext, useContext, useEffect, useRef, useState } from 'react';
import type { Cell, MapDef, Rect, Region } from '../../api/types';
import { v2, type MapSummary } from '../../api/v2';
import { navigate } from '../../app/router';
import { useT } from '../../i18n';
import { PLACEABLE_KINDS } from '../content/taxonomy';
import { Dialog, Pill } from '../ui';
import { areaName, areasOf, areaTag, areaWhere, firstCell, placeTrouble, rectBetween } from './areas';
import { coord, MapBoard, rectCells, sameCell, type BoardMark } from './board';

const objectMarks = (m: MapDef): BoardMark[] => (m.objects ?? []).map((o) => ({ id: o.id, ref: o.ref, cell: o.cell ?? null, pinned: o.pinned, base: true }));
const areaTags = (list: Region[]) => list.map((r) => ({ cell: firstCell(r), text: areaTag(r.id) }));

// ------------------------------------------------------------------ the place of an event (W25)
/** Press a cell or drag over several. `rest`: further rectangles of an imported event, shown and kept as they are. */
export function PlaceDialog({ map, marks, value, rest, title, onPick, onClose }: {
  map: MapDef; marks?: BoardMark[]; value: Rect | undefined; rest: Rect[]; title: string; onPick: (r: Rect) => void; onClose: () => void;
}) {
  const t = useT();
  const [r, setR] = useState<Rect | undefined>(value);
  const from = useRef<Cell | null>(null);
  const onCell = (c: Cell, brush: boolean) => {
    if (!brush || !from.current) from.current = c;
    setR(rectBetween(from.current, c));
  };
  const trouble = r ? placeTrouble(map, [r, ...rest]) : null;
  return (
    <Dialog title={title} onClose={onClose} testId="place-dialog" wide>
      <div className="stack">
        <p className="caption">{t('d4.place.lead')}</p>
        <div className="mapframe pick-board">
          <MapBoard map={map} marks={marks ?? objectMarks(map)} story={[]} selected={null} lit={r ? [r, ...rest] : rest} mode="paint-mode" onCell={onCell} testId="place-board" />
        </div>
        <div className="row between wrap pick-foot">
          <b data-testid="place-picked">{!r ? t('d4.place.none') : r.w === 1 && r.h === 1 ? t('d4.map.sp.cell', { cell: coord(r) }) : t('d4.map.sp.area', { cell: coord(r), w: r.w, h: r.h })}</b>
          <div className="row">
            <button type="button" onClick={onClose} data-testid="place-cancel">{t('common.cancel')}</button>
            <button type="button" className="primary" disabled={!r || !!trouble} onClick={() => r && onPick(r)} data-testid="place-ok">{t('d4.place.choose')}</button>
          </div>
        </div>
        {rest.length > 0 && <p className="caption">{t('d4.place.rest', { count: rest.length })}</p>}
        {trouble && <div className="notice warning" role="alert" data-testid="place-trouble">{t(`d4.place.${trouble}`)}</div>}
      </div>
    </Dialog>
  );
}

// ------------------------------------------------------------------ the area an action opens (W21)
/** Where the thing that carries the action stands: a map of the library or a scene of a campaign. */
export interface AreaPlace { key: string; title: string; map: MapDef }
/** `places`: known by the form (a trigger belongs to its scene); `def`: a card, its places are looked up when needed. */
export const AreaScope = createContext<{ places?: AreaPlace[]; def?: string }>({});

/** The maps and scenes where a card stands; what stands nowhere by itself (a conversation) is where its owner stands. */
async function placesOf(def: string): Promise<AreaPlace[]> {
  const find = async (ids: string[]): Promise<AreaPlace[]> => {
    const uses = (await Promise.all(ids.map((id) => v2.library.whereUsed(id)))).flat();
    const once = (kind: string) => [...new Set(uses.filter((u) => u.kind === kind).map((u) => u.id))];
    const maps = await Promise.all(once('maps').map(async (id) => { const map = await v2.maps.get(id); return { key: `m:${id}`, title: map.name, map }; }));
    const scenes = await Promise.all(once('campaigns').map(async (id) => {
      const { campaign: c } = await v2.campaigns.get(id);
      const on = (c.scenes ?? []).filter((s) => ids.some((x) => s.event_pool?.events?.includes(x) || (s.placements ?? []).some((p) => p.ref === x || p.contents?.includes(x))));
      return Promise.all(on.map(async (s) => ({ key: `s:${id}:${s.id}`, title: `${c.name}: ${s.name}`, map: await v2.maps.get(s.map_id, s.map_version) })));
    }));
    const direct = [...maps, ...scenes.flat()];
    if (direct.length || ids[0] !== def) return direct;
    const owners = [...new Set(uses.filter((u) => u.kind === 'definitions' && (PLACEABLE_KINDS as string[]).includes(u.detail ?? '')).map((u) => u.id))];
    return owners.length ? find(owners) : [];
  };
  return find([def]);
}

export function AreaField({ value, onChange, label }: { value: string; onChange: (v: string) => void; label: string }) {
  const t = useT();
  const scope = useContext(AreaScope);
  const [found, setFound] = useState<AreaPlace[] | null>(scope.def ? null : []);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!scope.def) return;
    let live = true;
    placesOf(scope.def).then((x) => live && setFound(x), () => live && setFound([]));
    return () => { live = false; };
  }, [scope.def]);
  const places = scope.places ?? found;
  const all = places ?? [];
  const at = (id: string) => all.flatMap((p) => { const r = (p.map.regions ?? []).find((x) => x.id === id); return r ? [{ p, r }] : []; });
  const ids = [...new Set(all.flatMap((p) => areasOf(p.map).map((r) => r.id)))];
  const here = value ? at(value) : [];
  const without = value ? all.filter((p) => !here.some((x) => x.p === p)) : [];
  const lost = !!value && all.length > 0 && here.length === 0;
  const say = (id: string) => {
    const on = at(id);
    const where = all.length > 1 ? on.map(({ p, r }) => `«${p.title}»: ${areaWhere(t, r)}`).join('; ') : on.map(({ r }) => areaWhere(t, r)).join('');
    return [areaName(t, id), where].filter(Boolean).join(' · ');
  };
  const titles = (list: AreaPlace[]) => list.map((p) => `«${p.title}»`).join(', ');
  return (
    <div className="area-field" data-testid="area-field" data-value={value}>
      <span className="muted">{label}</span>
      <div className="row">
        <select value={value} disabled={places === null} aria-label={label} onChange={(e) => onChange(e.target.value)} data-testid="area-select">
          <option value="">{t('common.choose')}</option>
          {value && !ids.includes(value) && <option value={value}>{lost ? t('d4.area.lost_option', { name: areaName(t, value) }) : say(value)}</option>}
          {ids.map((id) => <option key={id} value={id}>{say(id)}</option>)}
        </select>
        <button type="button" onClick={() => setOpen(true)} disabled={places === null} data-testid="area-open">{t(here.length ? 'd4.area.show' : 'd4.place.on_map')}</button>
      </div>
      {places !== null && !value && <Pill tone="warn" testId="area-none">{t('d4.area.none')}</Pill>}
      {lost && <div className="notice error" role="alert" data-testid="area-lost">{t('d4.area.lost', { name: areaName(t, value), id: value, maps: titles(without) })}</div>}
      {!lost && without.length > 0 && <div className="notice warning" data-testid="area-partly">{t('d4.area.partly', { maps: titles(without) })}</div>}
      {places !== null && !all.length && <span className="caption" data-testid="area-nowhere">{t('d4.area.nowhere')}</span>}
      {open && <AreaDialog places={all} value={value} onClose={() => setOpen(false)} onPick={(id) => { onChange(id); setOpen(false); }} />}
    </div>
  );
}

function AreaDialog({ places, value, onPick, onClose }: { places: AreaPlace[]; value: string; onPick: (id: string) => void; onClose: () => void }) {
  const t = useT();
  const [id, setId] = useState(value);
  const [others, setOthers] = useState<MapSummary[]>([]);
  const has = (p: AreaPlace) => (p.map.regions ?? []).some((r) => r.id === value);
  const [place, setPlace] = useState<AreaPlace | null>(places.find(has) ?? places[0] ?? null);
  useEffect(() => {
    let live = true;
    v2.maps.list().then((l) => live && setOthers(l.filter((m) => m.grid)), () => {});
    return () => { live = false; };
  }, []);
  const go = async (key: string) => {
    const own = places.find((p) => p.key === key);
    if (own) { setPlace(own); return; }
    const map = await v2.maps.get(key.slice(2)).catch(() => null);
    if (map) setPlace({ key, title: map.name, map });
  };
  const map = place?.map;
  const list = areasOf(map);
  const on = (map?.regions ?? []).find((r) => r.id === id);
  const onCell = (c: Cell, brush: boolean) => {
    const r = !brush && list.find((x) => rectCells(x.rects).some((q) => sameCell(q, c)));
    if (r) setId(r.id);
  };
  const free = others.filter((m) => !places.some((p) => p.key === `m:${m.id}`));
  const titled = (name: string, id: string) => (free.filter((m) => m.name === name).length > 1 ? `${name} (${id})` : name);   // maps of one name
  return (
    <Dialog title={t('d4.area.title')} onClose={onClose} testId="area-dialog" wide>
      <div className="stack">
        <label className="field">
          <span>{t('d4.area.map')}</span>
          <select value={place?.key ?? ''} onChange={(e) => void go(e.target.value)} data-testid="area-map">
            {!place && <option value="">{t('common.choose')}</option>}
            {places.length > 0 && <optgroup label={t('d4.area.own_maps')}>{places.map((p) => <option key={p.key} value={p.key}>{p.title}</option>)}</optgroup>}
            {free.length > 0 && <optgroup label={t('d4.area.other_maps')}>{free.map((m) => <option key={m.id} value={`m:${m.id}`}>{titled(m.name, m.id)}</option>)}</optgroup>}
          </select>
        </label>
        {map?.grid && list.length > 0 && (
          <>
            <p className="caption">{t('d4.area.lead')}</p>
            <div className="mapframe pick-board">
              <MapBoard key={place!.key} map={map} marks={objectMarks(map)} story={[]} selected={null} lit={on?.rects ?? []} tags={areaTags(list)} mode="" onCell={onCell} testId="area-board" />
            </div>
            <div className="mini-list" data-testid="area-list">
              {list.map((r) => (
                <button key={r.id} type="button" className={r.id === id ? 'active' : ''} aria-pressed={r.id === id} onClick={() => setId(r.id)} data-area={r.id}>
                  <span>{areaName(t, r.id)}</span><span className="caption">{areaWhere(t, r)}</span>
                </button>
              ))}
            </div>
          </>
        )}
        {map && (!map.grid || !list.length) && (
          <div className="notice warning stack" data-testid="area-empty">
            <span>{t(map.grid ? 'd4.area.empty' : 'd4.area.no_grid', { name: map.name })}</span>
            <button type="button" className="small" onClick={() => { onClose(); navigate(`/workshop/maps/${encodeURIComponent(map.id)}`); }}>{t('d4.area.open_map')}</button>
          </div>
        )}
        <div className="row pick-foot" style={{ justifyContent: 'flex-end' }}>
          <button type="button" onClick={onClose} data-testid="area-cancel">{t('common.cancel')}</button>
          <button type="button" className="primary" disabled={!on} onClick={() => on && onPick(on.id)} data-testid="area-ok">{t('d4.place.choose')}</button>
        </div>
      </div>
    </Dialog>
  );
}
