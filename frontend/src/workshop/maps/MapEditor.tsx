/**
 * Library map editor (D4 v3 «Карты и сцены» → editor): «Разметка и размещение» (tools column, tool help, the board
 * fitted to the window, legend and status, the inspector) and «Свойства карты» (name, setting, description, tags,
 * picture, grid). A map may carry optional story points («Точки рассказа»): they are copied into a scene when the
 * map is attached to a campaign; afterwards the template and the scenes are independent.
 * A new template created from the placement step comes back selected but NOT placed.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import type { Cell, Grid, MapDef, MapStoryPoint, Placement, Region } from '../../api/types';
import { api } from '../../api/http';
import { v2 } from '../../api/v2';
import { navigate } from '../../app/router';
import { describeError, isMissing, NotAvailable } from '../../app/ui';
import { imageSrc } from '../../game/api';
import { useT } from '../../i18n';
import { localId, newId } from '../ids';
import { useLibraryIndex } from '../libraryIndex';
import { leaveSaved, useWork } from '../session';
import { SETTINGS } from '../campaigns/ParamsForm';
import { EditorTop, Field, Pill, showToast, tOr } from '../ui';
import {
  cellsToRects, coord, FillDialog, GENERATED, glyphOfItem, inRect, isBlocked, Legend, MapBoard, MapStatus, PlacementPicker,
  rectCells, sameCell, StoryPointCard, ToolHelp, ZONE_KINDS, ZONE_PREFERS, zoneOf, type ZoneKind,
} from './board';

export const MAP_TOOLS = [
  ['select', '↖'], ['block', '▨'], ['unblock', '□'], ['zone', '▧'], ['clearzone', '◇'], ['entry', '⇥'], ['exit', '⇤'],
  ['place', '＋'], ['erase', '×'], ['narration', '❧'],
] as const;
type Tool = (typeof MAP_TOOLS)[number][0] | 'move';
const PAINT: Tool[] = ['block', 'unblock', 'zone', 'clearzone', 'narration', 'move'];
const draftKey = (id: string | null) => `tb.ws.mapdraft:${id ?? 'new'}`;

export function blankMap(name = ''): MapDef {
  return { id: '', name, description: '', image: null, grid: { cols: 12, rows: 8, cell_px: 64, origin_x_px: 0, origin_y_px: 0 },
    blocked: Array.from({ length: 8 }, () => '.'.repeat(12)), points: [], regions: [], objects: [], tags: [], setting: 'fantasy', atmosphere: [] };
}

/** Keep the mask rows x cols when the grid size changes (existing cells are preserved). */
export function resizeMask(mask: string[] | undefined, cols: number, rows: number): string[] {
  const out: string[] = [];
  for (let y = 0; y < rows; y++) {
    const r = mask?.[y] ?? '';
    out.push((r.slice(0, cols) + '.'.repeat(Math.max(0, cols - r.length))).slice(0, cols));
  }
  return out;
}

export function setCell(mask: string[], x: number, y: number, blocked: boolean): string[] {
  const r = mask[y];
  if (!r || x < 0 || x >= r.length || (r[x] === '#') === blocked) return mask;
  const next = mask.slice();
  next[y] = r.slice(0, x) + (blocked ? '#' : '.') + r.slice(x + 1);
  return next;
}

const inGrid = (g: Grid, c: Cell) => c.x >= 0 && c.y >= 0 && c.x < g.cols && c.y < g.rows;
const idsOf = (m: MapDef) => [...(m.points ?? []).map((p) => p.id), ...(m.regions ?? []).map((r) => r.id), ...(m.objects ?? []).map((o) => o.id), ...(m.story_points ?? []).map((s) => s.id)];

/** Paint one cell into the generation zone of `kind` (one region per zone kind; a cell belongs to one zone). */
export function paintZone(m: MapDef, c: Cell, kind: ZoneKind): MapDef {
  const regions = (m.regions ?? []).map((r) => ({ ...r, rects: cellsToRects(rectCells(r.rects).filter((q) => !sameCell(q, c))) }));
  let target = regions.find((r) => zoneOf(r) === kind);
  if (!target) {
    target = { id: localId(`zone-${kind}`, idsOf(m)), purpose: kind === 'area' ? 'area' : 'placement', rects: [], kinds: ZONE_PREFERS[kind], groups: [] } as Region;
    regions.push(target);
  }
  target.rects = cellsToRects([...rectCells(target.rects), c]);
  return { ...m, regions: regions.filter((r) => r.rects.length > 0) };
}

export function clearZone(m: MapDef, c: Cell): MapDef {
  return { ...m, regions: (m.regions ?? []).map((r) => ({ ...r, rects: cellsToRects(rectCells(r.rects).filter((q) => !sameCell(q, c))) })).filter((r) => r.rects.length > 0) };
}

export function MapEditor({ id, returnTo }: { id: string | null; returnTo: string | null }) {
  const t = useT();
  const idx = useLibraryIndex();
  const [map, setMap] = useState<MapDef | null>(id ? null : blankMap());
  const [loadErr, setLoadErr] = useState<unknown>(null);
  const [dirty, setDirty] = useState(false);
  const [tab, setTab] = useState<'layout' | 'details'>('layout');
  const [tool, setTool] = useState<Tool>('select');
  const [zone, setZone] = useState<ZoneKind>('chest');
  const [asset, setAsset] = useState<string>('');
  const [selected, setSelected] = useState<Cell | null>(null);
  const [storyId, setStoryId] = useState<string | null>(null);
  const [picker, setPicker] = useState(false);
  const [fill, setFill] = useState(false);
  const [busy, setBusy] = useState(false);
  const [checks, setChecks] = useState<{ level: 'error' | 'warning'; text: string }[] | null>(null);

  // a draft left to create a new template comes back with that template chosen (not placed)
  useEffect(() => {
    const kept = sessionStorage.getItem(draftKey(id));
    const created = new URLSearchParams(location.search).get('created');
    if (kept) {
      sessionStorage.removeItem(draftKey(id));
      try {
        setMap(JSON.parse(kept) as MapDef);
        setDirty(true);
      } catch { /* a broken copy is ignored */ }
    }
    if (created) {
      setAsset(created);
      setTool('place');
      const u = new URL(location.href);
      u.searchParams.delete('created');
      history.replaceState(history.state, '', u.pathname + u.search);
    }
    if (!id || kept) return;
    v2.maps.get(id).then((m) => { setMap(m); setDirty(false); }, setLoadErr);
  }, [id]);

  const update = useCallback((fn: (m: MapDef) => MapDef) => {
    setMap((m) => (m ? fn(m) : m));
    setDirty(true);
  }, []);

  const save = async (andReturn: boolean): Promise<boolean> => {
    if (!map) return false;
    if (!map.name.trim()) {
      setTab('details');
      showToast(t('d4.map.name_required'), 'err');
      return false;
    }
    setBusy(true);
    try {
      const body = id ? map : { ...map, id: map.id || newId('map', map.name) };
      const stored = id ? await v2.maps.update(id, map, map.version) : await v2.maps.create(body);
      const saved: MapDef = stored?.map ? { ...stored.map, version: stored.version } : body;
      const savedId = stored?.id ?? body.id;
      setDirty(false);
      showToast(t('d4.map.saved'));
      if (andReturn && returnTo) {
        const u = new URL(returnTo, location.origin);
        u.searchParams.set('created_map', savedId);
        leaveSaved(u.pathname + u.search);
        return true;
      }
      if (!id) leaveSaved(`/workshop/maps/${encodeURIComponent(savedId)}${returnTo ? `?return=${encodeURIComponent(returnTo)}` : ''}`, true);
      else setMap(saved);
      return true;
    } catch (e) {
      showToast(describeError(e), 'err');
      return false;
    } finally {
      setBusy(false);
    }
  };
  const saveRef = useRef(save);
  useEffect(() => {
    saveRef.current = save;
  });
  useWork(map ? { title: map.name || t('d4.map.new'), what: t('ws.what.map'), href: location.pathname + location.search, dirty } : null,
    () => saveRef.current(false), () => setDirty(false));

  if (loadErr) return isMissing(loadErr) ? <NotAvailable error={loadErr} /> : <div className="notice error" role="alert">{describeError(loadErr)}</div>;
  if (!map) return <p className="caption">{t('common.loading')}</p>;

  const g = map.grid ?? null;
  const story = map.story_points ?? [];
  const objects = map.objects ?? [];
  const back = () => navigate(returnTo ?? '/workshop/maps');

  const createTemplate = () => {
    sessionStorage.setItem(draftKey(id), JSON.stringify(map));
    const here = location.pathname + location.search;
    leaveSaved(`/workshop/content/new?only=placeable&return=${encodeURIComponent(here)}`);
  };

  const onCell = (c: Cell, brush: boolean) => {
    if (!g || !inGrid(g, c)) return;
    const blocked = isBlocked(map, c);
    const occupied = objects.some((o) => sameCell(o.cell, c));
    const point = (map.points ?? []).some((p) => sameCell(p.cell, c));
    if (!brush) setSelected(c);
    const here = story.find((s) => s.area.some((q) => inRect(c, q)));
    if (tool !== 'move' && !brush) setStoryId(here?.id ?? null);
    switch (tool) {
      case 'select': break;
      case 'block':
        if (occupied || point) { if (!brush) showToast(t('d4.map.cell_taken'), 'err'); break; }
        update((m) => clearZone({ ...m, blocked: setCell(m.blocked ?? [], c.x, c.y, true) }, c));
        break;
      case 'unblock': update((m) => ({ ...m, blocked: setCell(m.blocked ?? [], c.x, c.y, false) })); break;
      case 'zone': if (!blocked && !point) update((m) => paintZone(m, c, zone)); break;
      case 'clearzone': update((m) => clearZone(m, c)); break;
      case 'entry': case 'exit':
        if (blocked || occupied || point) { showToast(t('d4.map.cell_invalid'), 'err'); break; }
        update((m) => ({ ...m, points: [...(m.points ?? []), { id: localId(tool, idsOf(m)), kind: tool, cell: c }] }));
        break;
      case 'place':
        if (!asset) { setPicker(true); break; }
        if (blocked || occupied || point) { if (!brush) showToast(t('d4.map.cell_invalid'), 'err'); break; }
        if (brush) break;
        update((m) => ({ ...m, objects: [...(m.objects ?? []), { id: localId('obj', idsOf(m)), ref: asset, cell: c, pinned: true } as Placement] }));
        break;
      case 'erase':
        update((m) => ({ ...m, objects: (m.objects ?? []).filter((o) => !sameCell(o.cell, c)), points: (m.points ?? []).filter((p) => !sameCell(p.cell, c)) }));
        break;
      case 'narration': {
        if (brush) break;
        if (blocked) { showToast(t('d4.map.cell_passable'), 'err'); break; }
        const nid = localId('story', idsOf(map));
        update((m) => ({ ...m, story_points: [...(m.story_points ?? []), { id: nid, name: '', text: '', area: [{ x: c.x, y: c.y, w: 1, h: 1 }], who: 'any', n: 1, repeat: false, audio: null }] }));
        setStoryId(nid);
        setTool('select');
        break;
      }
      case 'move': {
        if (brush || !storyId) break;
        if (blocked) { showToast(t('d4.map.cell_passable'), 'err'); break; }
        update((m) => ({ ...m, story_points: (m.story_points ?? []).map((s) => (s.id === storyId ? { ...s, area: [{ ...(s.area[0] ?? { w: 1, h: 1 }), x: c.x, y: c.y }] } : s)) }));
        setTool('select');
        break;
      }
    }
  };

  const check = () => {
    const out: { level: 'error' | 'warning'; text: string }[] = [];
    if (!map.name.trim()) out.push({ level: 'error', text: t('d4.map.name_required') });
    if (g) {
      if (!(map.points ?? []).some((p) => p.kind === 'entry' || p.kind === 'spawn')) out.push({ level: 'error', text: t('d4.map.st.no_entry') });
      if (!(map.points ?? []).some((p) => p.kind === 'exit')) out.push({ level: 'warning', text: t('d4.map.st.no_exit') });
    }
    story.filter((s) => !s.text.trim()).forEach((s) => out.push({ level: 'warning', text: t('d4.map.check.story_empty', { name: s.name || s.id }) }));
    objects.filter((o) => !idx.byId(o.ref) && idx.items).forEach((o) => out.push({ level: 'error', text: t('d4.map.check.missing_ref', { id: o.ref }) }));
    setChecks(out);
    if (!out.length) showToast(t('d4.map.check.ok'));
  };

  const toolLabel = (k: Tool) => t(`d4.map.tool.${k}`);
  const symbol = MAP_TOOLS.find((x) => x[0] === tool)?.[1] ?? '↔';
  const sp = story.find((s) => s.id === storyId) ?? null;
  const setStory = (sid: string, patch: Partial<MapStoryPoint>) => update((m) => ({ ...m, story_points: (m.story_points ?? []).map((s) => (s.id === sid ? { ...s, ...patch } : s)) }));
  const obj = selected ? objects.find((o) => sameCell(o.cell, selected)) : undefined;
  const objItem = obj ? idx.byId(obj.ref) : undefined;
  const assetItem = asset ? idx.byId(asset) : undefined;

  return (
    <div className="page" data-testid="map-editor">
      <EditorTop onBack={back} title={map.name || t('d4.map.new')} sub={t(returnTo ? 'd4.map.sub_for_campaign' : 'd4.map.sub')}>
        <button onClick={check} data-testid="map-check">{t('d4.map.check')}</button>
        {id && !dirty && <a className="button" href={v2.mapExportUrl(id)} download data-testid="map-export">{t('ws.map.export')}</a>}
        {returnTo
          ? <button className="primary" disabled={busy} onClick={() => void save(true)} data-testid="map-save-return">{t('ws.map.save_return')}</button>
          : <button className="primary" disabled={busy || (!dirty && !!id)} onClick={() => void save(false)} data-testid="map-save">{t('d4.map.save')}</button>}
      </EditorTop>
      <div className="editor-tabs" role="tablist">
        {(['layout', 'details'] as const).map((k) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'active' : ''} onClick={() => setTab(k)} data-testid={`map-tab-${k}`}>{t(`d4.map.tab.${k}`)}</button>
        ))}
      </div>
      {checks && checks.length > 0 && (
        <div className={`notice ${checks.some((c) => c.level === 'error') ? 'error' : 'warning'}`} role="alert" data-testid="map-checks" style={{ flex: 'none', marginBottom: 10 }}>
          <ul>{checks.map((c, i) => <li key={i}>{c.text}</li>)}</ul>
        </div>
      )}
      {tab === 'details' && <div className="fitbody scroll"><Details map={map} update={update} /></div>}
      {tab === 'layout' && (
        <div className="fitbody">
          <div className="mapgrid-layout fill">
            <div className="card stack" data-testid="map-tools">
              <h3>{t('d4.map.tools')}</h3>
              <div className="worktools" role="toolbar" aria-label={t('d4.map.tools')}>
                {MAP_TOOLS.map(([k, sym]) => (
                  <button key={k} type="button" className={tool === k ? 'active' : ''} aria-pressed={tool === k} disabled={!g && k !== 'select'}
                    onClick={() => { setTool(k); if (k === 'place' && !asset) setPicker(true); }} data-testid={`tool-${k}`}>
                    <span>{sym}</span><span>{toolLabel(k)}</span>
                  </button>
                ))}
              </div>
              <div className="line" />
              <button className="primary" disabled={!g} onClick={() => setFill(true)} data-testid="fill-open">{t('ws.map.tool.random')}</button>
              <button className="small" disabled={!g} data-testid="fill-clear" onClick={async () => {
                try {
                  const r = await v2.maps.fill(map, 1, [], { clear: true });
                  update(() => ({ ...r.map, version: map.version }));
                  showToast(t('ws.map.fill.cleared'));
                } catch (e) { showToast(describeError(e), 'err'); }
              }}>{t('ws.map.tool.clear')}</button>
              <p className="caption">{t('d4.map.kept_hint')}</p>
            </div>
            <div className="centercol">
              <ToolHelp symbol={symbol} title={toolLabel(tool)}>
                <p>{tool === 'place' && assetItem ? t('d4.map.help.place_picked', { name: assetItem.name }) : t(`d4.map.help.${tool}`)}</p>
                {tool === 'zone' && <Pill>{t('d4.map.zone_pill', { zone: t(`d4.map.zone.${zone}`) })}</Pill>}
              </ToolHelp>
              <div className="mapframe fill">
                {g
                  ? <MapBoard map={map} selected={selected} onCell={onCell}
                      mode={tool === 'place' ? 'place-mode' : PAINT.includes(tool) ? 'paint-mode' : ''}
                      marks={objects.map((o) => ({ id: o.id, ref: o.ref, cell: o.cell ?? null, pinned: o.pinned, generated: GENERATED.test(o.id) }))}
                      story={story} />
                  : (
                    <div className="boardbox">
                      {map.image ? <img src={imageSrc(map.image)} alt={t('d4.map.no_grid_alt')} style={{ maxWidth: '100%', maxHeight: '100%', borderRadius: 8 }} /> : null}
                      <p className="caption">{t('d4.map.no_grid_tools')}</p>
                    </div>
                  )}
                <Legend />
                {g && <MapStatus map={map} objects={objects.length} story={story.length} pinned={objects.filter((o) => o.pinned).length} />}
              </div>
            </div>
            <div className="card inspector stack" data-testid="map-inspector">
              <h3>{t('d4.map.inspector')}</h3>
              <p className="caption">{selected ? t('d4.map.sp.cell', { cell: coord(selected) }) : t('d4.map.inspector_hint')}</p>
              {tool === 'zone' && (
                <Field label={t('d4.map.zone_what')} help={t('d4.map.zone_help')}>
                  <select value={zone} onChange={(e) => setZone(e.target.value as ZoneKind)} data-testid="zone-kind">
                    {ZONE_KINDS.map((z) => <option key={z} value={z}>{t(`d4.map.zone.${z}`)}</option>)}
                  </select>
                </Field>
              )}
              {tool === 'place' && (
                <div className="stack">
                  <h3>{t('d4.map.place.step1')}</h3>
                  {assetItem
                    ? <div className="selected-object" data-testid="selected-object"><span className="glyph">{glyphOfItem(assetItem)}</span><div><b>{assetItem.name}</b><div className="caption">{tOr(t, `kind.${assetItem.kind}`, assetItem.kind)}</div></div></div>
                    : <div className="notice warning">{t('d4.map.place.none')}</div>}
                  <button className="primary block" onClick={() => setPicker(true)} data-testid="pick-object">{assetItem ? t('d4.map.place.change') : t('d4.map.place.pick')}</button>
                  <h3>{t('d4.map.place.step2')}</h3>
                  <p className="caption">{assetItem ? t('d4.map.place.click_many') : t('d4.map.place.click_after')}</p>
                  <div className="placement-create">
                    <p className="caption">{t('d4.map.no_template')}</p>
                    <button className="block" style={{ marginTop: 8 }} onClick={createTemplate} data-testid="object-create">+ {t('d4.map.create_template')}</button>
                  </div>
                </div>
              )}
              {obj && (
                <div className="card stack" data-testid="inspector-object">
                  <div className="row"><span className="pill">{glyphOfItem(objItem)}</span><div><strong>{objItem?.name ?? obj.ref}</strong><div className="caption">{objItem ? tOr(t, `kind.${objItem.kind}`, objItem.kind) : ''}</div></div></div>
                  {objItem?.hint && <p className="caption">{objItem.hint}</p>}
                  <Pill>{GENERATED.test(obj.id) ? t('d4.map.src.generated') : t('d4.map.src.manual')}</Pill>
                  <button className={`small${obj.pinned ? ' active' : ''}`} data-testid="object-pin"
                    onClick={() => update((m) => ({ ...m, objects: (m.objects ?? []).map((o) => (o.id === obj.id ? { ...o, pinned: !o.pinned } : o)) }))}>
                    {obj.pinned ? t('d4.map.unpin') : t('d4.map.pin')}
                  </button>
                  <button className="small danger" data-testid="object-delete" onClick={() => update((m) => ({ ...m, objects: (m.objects ?? []).filter((o) => o.id !== obj.id) }))}>{t('d4.map.remove_object')}</button>
                </div>
              )}
              {!obj && selected && g && tool === 'select' && !sp && (
                <div className="notice" data-testid="cell-state">
                  {isBlocked(map, selected) ? t('d4.map.cell_blocked') : (map.points ?? []).find((p) => sameCell(p.cell, selected))
                    ? t(`d4.map.cell_${(map.points ?? []).find((p) => sameCell(p.cell, selected))!.kind}`) : t('d4.map.cell_free')}
                </div>
              )}
              {sp && (
                <StoryPointCard title={t('d4.map.tool.narration')} maxW={g?.cols ?? 1} maxH={g?.rows ?? 1}
                  value={{ name: sp.name ?? '', text: sp.text ?? '', who: sp.who ?? 'any', n: sp.n ?? 1, repeat: !!sp.repeat, area: sp.area ?? [], audio: sp.audio ?? null }}
                  onChange={(p) => setStory(sp.id, p)} onMove={() => setTool('move')}
                  onDelete={() => { update((m) => ({ ...m, story_points: (m.story_points ?? []).filter((s) => s.id !== sp.id) })); setStoryId(null); }} />
              )}
              {story.length > 0 && (
                <div className="stack" style={{ gap: 5 }}>
                  <h3>{t('d4.map.all_story', { n: story.length })}</h3>
                  <div className="mini-list" data-testid="story-list">
                    {story.map((s) => (
                      <button key={s.id} className={storyId === s.id ? 'active' : ''} onClick={() => { setStoryId(s.id); setSelected(s.area[0] ? { x: s.area[0].x, y: s.area[0].y } : null); }}>
                        <span>❧ {s.name || t('d4.map.sp.untitled')}</span>{s.area[0] && <span className="caption">{coord(s.area[0])}</span>}
                      </button>
                    ))}
                  </div>
                </div>
              )}
              <div className="line" />
              <h3>{t('d4.map.objects_title', { n: objects.length })}</h3>
              <div className="mini-list" data-testid="object-list" style={{ maxHeight: 220, overflow: 'auto' }}>
                {objects.map((o) => {
                  const it = idx.byId(o.ref);
                  return (
                    <button key={o.id} className={sameCell(o.cell, selected) ? 'active' : ''} onClick={() => { setSelected(o.cell ?? null); setTool('select'); }}>
                      <span>{glyphOfItem(it)} {it?.name ?? o.ref}</span><span className="caption">{o.cell ? coord(o.cell) : ''}{o.pinned ? ' ◆' : ''}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      )}
      {picker && (
        <PlacementPicker setting={map.setting ?? ''} onClose={() => setPicker(false)} onCreate={createTemplate}
          onPick={(rid) => { setAsset(rid); setTool('place'); setPicker(false); }} />
      )}
      {fill && g && (
        <FillDialog regions={map.regions ?? []} onClose={() => setFill(false)} onRun={async (seed, requests, partial) => {
          try {
            const r = await v2.maps.fill(map, seed, requests, { allowPartial: partial });
            if (r.ok) {
              update(() => ({ ...r.map, version: map.version }));
              showToast(t('ws.map.fill.placed', { n: r.placed.length }));
            }
            return { ok: r.ok, problems: r.problems, placed: r.placed.length, requested: r.requested, placeable: r.placeable, reroll_seed: r.reroll_seed };
          } catch (e) {
            return { ok: false, problems: [{ code: 'error', message: describeError(e), group: '' }], placed: 0, requested: 0, placeable: 0, reroll_seed: null };
          }
        }} />
      )}
    </div>
  );
}

// ------------------------------------------------------------------ «Свойства карты»
interface AssetInfo { id: string; filename?: string; width?: number; height?: number }

function Details({ map, update }: { map: MapDef; update: (fn: (m: MapDef) => MapDef) => void }) {
  const t = useT();
  const g = map.grid;
  const [assets, setAssets] = useState<AssetInfo[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const setGrid = (patch: Partial<Grid>) => update((m) => {
    const ng = { ...(m.grid as Grid), ...patch };
    return { ...m, grid: ng, blocked: resizeMask(m.blocked, ng.cols, ng.rows),
      points: (m.points ?? []).filter((p) => !p.cell || inGrid(ng, p.cell)),
      objects: (m.objects ?? []).filter((o) => !o.cell || inGrid(ng, o.cell)),
      story_points: (m.story_points ?? []).filter((s) => s.area.every((q) => q.x + q.w <= ng.cols && q.y + q.h <= ng.rows)) };
  });
  const setImage = (image: string | null, size?: { width?: number; height?: number }) => update((m) => {
    const next = { ...m, image };
    if (size && m.grid && size.width && size.height) {
      const cols = Math.max(1, Math.min(200, Math.floor(size.width / m.grid.cell_px)));
      const rows = Math.max(1, Math.min(200, Math.floor(size.height / m.grid.cell_px)));
      next.grid = { ...m.grid, cols, rows };
      next.blocked = resizeMask(m.blocked, cols, rows);
    }
    return next;
  });
  const upload = async (f: File) => {
    setErr(null);
    const fd = new FormData();
    fd.append('file', f);
    try {
      const r = await fetch('/api/assets', { method: 'POST', body: fd });
      const b = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(b?.error?.message ?? r.statusText);
      setImage(String(b.id), { width: b.width, height: b.height });
    } catch (e) { setErr((e as Error).message); }
  };
  const num = (k: keyof Grid, min: number, max: number, step = 1) => (
    <Field label={t(`field.grid_${k}`)}>
      <input type="number" min={min} max={max} step={step} value={(g?.[k] as number) ?? 0} data-testid={`grid-${k}`}
        onChange={(e) => {
          const n = Number(e.target.value);
          if (e.target.value !== '' && Number.isFinite(n) && n >= min && n <= max) setGrid({ [k]: step < 1 ? n : Math.round(n) } as Partial<Grid>);
        }} />
    </Field>
  );
  return (
    <div className="split" data-testid="map-details">
      <div className="card stack">
        <h3>{t('d4.map.basic')}</h3>
        <div className="grid">
          <Field label={t('field.name')}>
            <input value={map.name} maxLength={80} onChange={(e) => update((m) => ({ ...m, name: e.target.value }))} data-testid="map-name" />
          </Field>
          <Field label={t('d4.setting')}>
            <select value={map.setting ?? 'fantasy'} onChange={(e) => update((m) => ({ ...m, setting: e.target.value }))} data-testid="map-setting">
              {SETTINGS.map((s) => <option key={s} value={s}>{tOr(t, `ws.setting.${s}`, s)}</option>)}
            </select>
          </Field>
          <Field label={t('field.description')} full>
            <textarea value={map.description ?? ''} maxLength={2000} onChange={(e) => update((m) => ({ ...m, description: e.target.value }))} data-testid="map-description" />
          </Field>
          <Field label={t('d4.tags')} help={t('d4.map.tags_help')}>
            <input value={(map.tags ?? []).join(', ')} onChange={(e) => update((m) => ({ ...m, tags: e.target.value.split(',').map((x) => x.trim()).filter(Boolean).slice(0, 20) }))} data-testid="map-tags" />
          </Field>
          <label className="field">
            <span>{t('d4.map.use_grid')}</span>
            <input type="checkbox" checked={!!g} data-testid="grid-on" onChange={(e) => update((m) => e.target.checked
              ? { ...m, grid: { cols: 12, rows: 8, cell_px: 64, origin_x_px: 0, origin_y_px: 0 }, blocked: resizeMask([], 12, 8) }
              : { ...m, grid: null, blocked: [], points: (m.points ?? []).map((p) => ({ ...p, cell: null })), objects: (m.objects ?? []).map((o) => ({ ...o, cell: null })), regions: [], story_points: [] })} />
          </label>
        </div>
        {g && <div className="grid3">{num('cols', 1, 200)}{num('rows', 1, 200)}{num('cell_px', 1, 1000, 0.5)}{num('origin_x_px', -10000, 10000, 0.5)}{num('origin_y_px', -10000, 10000, 0.5)}</div>}
        {!g && <p className="caption">{t('ws.map.no_grid_hint')}</p>}
        <Field label={t('d4.map.background')} error={err} help={t('d4.map.background_help')}>
          <div className="row wrap">
            <button type="button" onClick={() => fileRef.current?.click()} data-testid="map-upload">{t('ws.map.upload')}</button>
            <button type="button" onClick={() => api.get<{ assets: AssetInfo[] }>('/api/assets').then((b) => setAssets(b.assets), (e) => setErr(describeError(e)))}>{t('ws.map.choose_asset')}</button>
            {map.image && <button type="button" className="small danger" onClick={() => setImage(null)}>{t('d4.map.remove_bg')}</button>}
            <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" hidden data-testid="map-file" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
          </div>
        </Field>
        {assets && (
          <select value="" aria-label={t('ws.map.choose_asset')} data-testid="map-asset" onChange={(e) => {
            const a = assets.find((x) => x.id === e.target.value);
            if (a) setImage(a.id, { width: a.width, height: a.height });
          }}>
            <option value="">{assets.length ? t('d4.choose') : t('ws.map.no_assets')}</option>
            {assets.map((a) => <option key={a.id} value={a.id}>{a.filename ?? a.id}{a.width ? ` (${a.width}×${a.height})` : ''}</option>)}
          </select>
        )}
      </div>
      <div className="card stack">
        {map.image ? <img src={imageSrc(map.image)} alt="" className="wide-img" style={{ aspectRatio: 'auto' }} /> : <div className="wide-img thumb noimg" />}
        <div className="caption">{g ? t('d4.map.cells', { cols: g.cols, rows: g.rows }) : t('ws.map.no_grid')} · v{map.version ?? 1}</div>
      </div>
    </div>
  );
}
