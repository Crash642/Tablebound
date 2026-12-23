/**
 * Library map editor (D4 v3 «Карты и сцены» → editor): «Разметка и размещение» (tools column, tool help, the board
 * fitted to the window, legend and status, the inspector) and «Свойства карты» (name, setting, description, tags,
 * picture, grid). A map may carry optional story points («Точки рассказа»): they are copied into a scene when the
 * map is attached to a campaign; afterwards the template and the scenes are independent.
 * A new template created from the placement step comes back selected but NOT placed.
 */
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import type { Cell, Grid, MapDef, MapStoryPoint, Placement, Region } from '../../api/types';
import { api } from '../../api/http';
import { v2 } from '../../api/v2';
import { navigate, replaceAddress } from '../../app/router';
import { describeError, isMissing, NotAvailable } from '../../app/ui';
import { imageSrc } from '../../game/api';
import { useT } from '../../i18n';
import { localId, newId } from '../ids';
import {
  applyGrid, applyGridOff, gridOffImpact, isEmpty, isUndoKey, parseTags, popUndo, pushUndo, removedObjects, resizeImpact, resizeMask, undoState,
  unplacedStory, type Impact, type UndoEntry,
} from './destructive';
import { useLibraryIndex } from '../libraryIndex';
import { areaName, areasOf, areaTag, areaWhere, firstCell, newAreaId } from './areas';
import { isUpload, Rights } from '../rights';
import { leaveSaved, useWork } from '../session';
import { SETTINGS } from '../campaigns/ParamsForm';
import { ExportPreview, startDownload } from '../transfer';
import { Dialog, EditorTop, Field, Pill, showToast, tOr } from '../ui';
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

export function setCell(mask: string[], x: number, y: number, blocked: boolean): string[] {
  const r = mask[y];
  if (!r || x < 0 || x >= r.length || (r[x] === '#') === blocked) return mask;
  const next = mask.slice();
  next[y] = r.slice(0, x) + (blocked ? '#' : '.') + r.slice(x + 1);
  return next;
}

const inGrid = (g: Grid, c: Cell) => c.x >= 0 && c.y >= 0 && c.x < g.cols && c.y < g.rows;
const idsOf = (m: MapDef) => [...(m.points ?? []).map((p) => p.id), ...(m.regions ?? []).map((r) => r.id), ...(m.objects ?? []).map((o) => o.id), ...(m.story_points ?? []).map((s) => s.id)];

/** Paint one cell into the generation zone of `kind` (one region per zone kind, but any number of event areas:
 *  `areaId` says which; a cell belongs to one zone). */
export function paintZone(m: MapDef, c: Cell, kind: ZoneKind, areaId?: string): MapDef {
  const regions = (m.regions ?? []).map((r) => ({ ...r, rects: cellsToRects(rectCells(r.rects).filter((q) => !sameCell(q, c))) }));
  let target = regions.find((r) => (kind === 'area' && areaId ? r.id === areaId : zoneOf(r) === kind));
  if (!target) {
    target = { id: kind === 'area' && areaId ? areaId : localId(`zone-${kind}`, idsOf(m)), purpose: kind === 'area' ? 'area' : 'placement', rects: [], kinds: ZONE_PREFERS[kind], groups: [] } as Region;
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
  const [areaId, setAreaId] = useState<string | null>(null);      // the event area being painted; null: the first one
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
      replaceAddress(u.pathname + u.search);
    }
    if (!id || kept) return;
    v2.maps.get(id).then((m) => { setMap(m); setDirty(false); }, setLoadErr);
  }, [id]);

  const update = useCallback((fn: (m: MapDef) => MapDef) => {
    setMap((m) => (m ? fn(m) : m));
    setDirty(true);
  }, []);

  // F06: every operation that can lose author content is undoable and, when it would take something away, asks first
  // with the concrete list of what goes. F19: the stack keeps each operation's before/after; undo reverts only that
  // operation and keeps the edits made since (a later name or tags are not rolled back)
  const [undo, setUndo] = useState<UndoEntry[]>([]);
  const [ask, setAsk] = useState<Ask | null>(null);
  const [exporting, setExporting] = useState(false);
  const undoRef = useRef(undo);
  const mapRef = useRef(map);
  useEffect(() => { undoRef.current = undo; mapRef.current = map; });
  /** apply `fn` with an undo entry (the map as it is now and as `fn` leaves it) */
  const commit = useCallback((label: string, fn: (m: MapDef) => MapDef) => {
    const cur = mapRef.current;
    if (!cur) return;
    const after = fn(cur);
    const next = pushUndo(undoRef.current, label, cur, after);
    undoRef.current = next;
    mapRef.current = after;
    setUndo(next);
    setMap(after);
    setDirty(true);
    showToast(t('d4.map.undo_hint', { what: label }));
  }, [t]);
  /** like commit, but first lists what `impact` takes away (nothing to lose: applied at once) */
  const guarded = useCallback((label: string, impact: Impact, fn: (m: MapDef) => MapDef, alt?: Ask['alt']) => {
    if (isEmpty(impact)) { update(fn); return; }
    setAsk({ title: label, impact, confirm: () => commit(label, fn), alt });
  }, [update, commit]);
  const undoLast = useCallback(() => {
    const p = popUndo(undoRef.current);
    if (!p) return;
    undoRef.current = p.rest;
    setUndo(p.rest);
    const cur = mapRef.current;
    const back = cur ? undoState(p.entry, cur) : p.entry.map;
    mapRef.current = back;
    setMap(back);
    setDirty(true);
    showToast(t('d4.map.undone', { what: p.entry.label }));
  }, [t]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!isUndoKey(e) || !undoRef.current.length) return;
      e.preventDefault();
      undoLast();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [undoLast]);

  const save = async (andReturn: boolean): Promise<boolean> => {
    if (!map) return false;
    if (!map.name.trim()) {
      setTab('details');
      showToast(t('d4.map.name_required'), 'err');
      return false;
    }
    const unplaced = unplacedStory(map);
    if (unplaced.length) {
      setTab('layout');
      setChecks(unplaced.map((sp) => ({ level: 'error' as const, text: t('d4.map.check.story_unplaced', { name: sp.name || sp.id }) })));
      showToast(t('d4.map.story_unplaced_save'), 'err');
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
      case 'zone': {
        if (blocked || point) break;
        const into = areaId ?? areasOf(map)[0]?.id ?? newAreaId(map, !!id);
        if (zone === 'area' && into !== areaId) setAreaId(into);
        update((m) => paintZone(m, c, zone, into));
        break;
      }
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
        if (occupied || point) commit(t('d4.map.op.erase', { cell: coord(c) }), (m) => ({ ...m, objects: (m.objects ?? []).filter((o) => !sameCell(o.cell, c)), points: (m.points ?? []).filter((p) => !sameCell(p.cell, c)) }));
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
    unplacedStory(map).forEach((s) => out.push({ level: 'error', text: t('d4.map.check.story_unplaced', { name: s.name || s.id }) }));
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
  const areas = areasOf(map);
  const area = areaId ?? areas[0]?.id ?? '';
  const zoneHere = selected ? (map.regions ?? []).filter((r) => r.rects.some((q) => inRect(selected, q))) : [];

  return (
    <div className="page" data-testid="map-editor">
      <EditorTop onBack={back} title={map.name || t('d4.map.new')} sub={t(returnTo ? 'd4.map.sub_for_campaign' : 'd4.map.sub')}>
        <button onClick={undoLast} disabled={!undo.length} data-testid="map-undo" title={undo.length ? t('d4.map.undo_title', { what: undo[undo.length - 1].label }) : t('d4.map.undo_none')}>
          ↶ {t('d4.map.undo')}
        </button>
        <button onClick={check} data-testid="map-check">{t('d4.map.check')}</button>
        {id && !dirty && <button onClick={() => setExporting(true)} data-testid="map-export">{t('ws.map.export')}</button>}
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
      {tab === 'details' && <div className="fitbody scroll"><Details map={map} update={update} commit={commit} guarded={guarded} /></div>}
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
                  const after = { ...r.map, version: map.version };
                  const gone = removedObjects(map, after);
                  if (!gone.length) { showToast(t('ws.map.fill.cleared')); return; }
                  setAsk({ title: t('d4.map.op.fill_clear'), impact: { points: [], objects: gone, regions: [], story: [], blocked: 0 },
                    confirm: () => commit(t('d4.map.op.fill_clear'), () => after) });
                } catch (e) { showToast(describeError(e), 'err'); }
              }}>{t('ws.map.tool.clear')}</button>
              <p className="caption">{t('d4.map.kept_hint')}</p>
            </div>
            <div className="centercol">
              <ToolHelp symbol={symbol} title={toolLabel(tool)}>
                <p>{tool === 'place' && assetItem ? t('d4.map.help.place_picked', { name: assetItem.name }) : t(`d4.map.help.${tool}`)}</p>
                {tool === 'zone' && <Pill>{t('d4.map.zone_pill', { zone: zone === 'area' && area ? areaName(t, area) : t(`d4.map.zone.${zone}`) })}</Pill>}
              </ToolHelp>
              <div className="mapframe fill">
                {g
                  ? <MapBoard map={map} selected={selected} onCell={onCell} tags={areas.map((r) => ({ cell: firstCell(r), text: areaTag(r.id) }))}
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
              {tool === 'zone' && zone === 'area' && (
                <Field label={t('d4.area.which')} help={t('d4.area.which_help')}>
                  <select value={area} onChange={(e) => setAreaId(e.target.value === '+' ? newAreaId(map, !!id) : e.target.value)} data-testid="zone-area">
                    {!areas.some((r) => r.id === area) && <option value={area}>{area ? t('d4.area.unpainted', { name: areaName(t, area) }) : t('d4.area.first')}</option>}
                    {areas.map((r) => <option key={r.id} value={r.id}>{areaName(t, r.id)} · {areaWhere(t, r)}</option>)}
                    {areas.length > 0 && <option value="+">+ {t('d4.area.new')}</option>}
                  </select>
                </Field>
              )}
              {(tool === 'select' || tool === 'zone') && zoneHere.map((r) => (
                <div key={r.id} className="notice" data-testid="cell-zone">
                  <b>{areaName(t, r.id)}</b> · {areaWhere(t, r)}
                  <div className="caption">{t('d4.area.code')} <code>{r.id}</code></div>
                </div>
              ))}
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
                  <button className="small danger" data-testid="object-delete" onClick={() => commit(t('d4.map.op.object_delete', { name: objItem?.name ?? obj.ref }), (m) => ({ ...m, objects: (m.objects ?? []).filter((o) => o.id !== obj.id) }))}>{t('d4.map.remove_object')}</button>
                </div>
              )}
              {!obj && selected && g && tool === 'select' && !sp && (
                <div className="notice" data-testid="cell-state">
                  {isBlocked(map, selected) ? t('d4.map.cell_blocked') : (map.points ?? []).find((p) => sameCell(p.cell, selected))
                    ? t(`d4.map.cell_${(map.points ?? []).find((p) => sameCell(p.cell, selected))!.kind}`) : t('d4.map.cell_free')}
                </div>
              )}
              {sp && sp.area.length === 0 && (
                <div className="notice warning" data-testid="sp-unplaced-note">{g ? t('d4.map.sp.unplaced_grid') : t('d4.map.sp.unplaced_nogrid')}</div>
              )}
              {sp && (
                <StoryPointCard title={t('d4.map.tool.narration')} maxW={g?.cols ?? 1} maxH={g?.rows ?? 1}
                  value={{ name: sp.name ?? '', text: sp.text ?? '', who: sp.who ?? 'any', n: sp.n ?? 1, repeat: !!sp.repeat, area: sp.area ?? [], audio: sp.audio ?? null }}
                  onChange={(p) => setStory(sp.id, p)} onMove={() => setTool('move')}
                  onDelete={() => { commit(t('d4.map.op.story_delete', { name: sp.name || t('d4.map.sp.untitled') }), (m) => ({ ...m, story_points: (m.story_points ?? []).filter((s) => s.id !== sp.id) })); setStoryId(null); }} />
              )}
              {story.length > 0 && (
                <div className="stack" style={{ gap: 5 }}>
                  <h3>{t('d4.map.all_story', { n: story.length })}</h3>
                  <div className="mini-list" data-testid="story-list">
                    {story.map((s) => (
                      <button key={s.id} className={storyId === s.id ? 'active' : ''} data-testid={`story-item-${s.id}`} data-unplaced={s.area.length ? '0' : '1'}
                        onClick={() => { setStoryId(s.id); setSelected(s.area[0] ? { x: s.area[0].x, y: s.area[0].y } : null); if (!s.area.length && g) setTool('move'); }}>
                        <span>❧ {s.name || t('d4.map.sp.untitled')}</span>
                        {s.area[0] ? <span className="caption">{coord(s.area[0])}</span> : <span className="caption warn">{t('d4.map.sp.unplaced')}</span>}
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
      {ask && <LossDialog ask={ask} onClose={() => setAsk(null)} nameOf={(ref) => idx.byId(ref)?.name ?? ref} />}
      {exporting && id && (
        <Dialog title={t('ws.map.export')} onClose={() => setExporting(false)} testId="map-export-dialog">
          <div className="stack">
            <ExportPreview kind="map" id={id} stamp={map.version ?? 1} />
            <button className="primary" onClick={() => startDownload(v2.mapExportUrl(id))} data-testid="map-export-download">{t('ws.export_one')}</button>
          </div>
        </Dialog>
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
              commit(t('d4.map.op.fill'), () => ({ ...r.map, version: map.version }));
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

function Details({ map, update, commit, guarded }: {
  map: MapDef; update: (fn: (m: MapDef) => MapDef) => void;
  commit: (label: string, fn: (m: MapDef) => MapDef) => void;
  guarded: (label: string, impact: Impact, fn: (m: MapDef) => MapDef, alt?: Ask['alt']) => void;
}) {
  const t = useT();
  const g = map.grid;
  const [assets, setAssets] = useState<AssetInfo[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  // F06: a smaller grid lists what falls outside and asks; a story point outside keeps its text (unplaced)
  const setGrid = (patch: Partial<Grid>) => {
    const ng = { ...(map.grid as Grid), ...patch };
    guarded(t('d4.map.op.resize', { cols: ng.cols, rows: ng.rows }), resizeImpact(map, ng.cols, ng.rows), (m) => applyGrid(m, patch));
  };
  const setImage = (image: string | null, size?: { width?: number; height?: number }) => {
    if (size && map.grid && size.width && size.height) {
      const cols = Math.max(1, Math.min(200, Math.floor(size.width / map.grid.cell_px)));
      const rows = Math.max(1, Math.min(200, Math.floor(size.height / map.grid.cell_px)));
      if (cols !== map.grid.cols || rows !== map.grid.rows) {
        // the grid follows the picture; what would fall outside is listed first (or the picture is set alone)
        guarded(t('d4.map.op.image_resize', { cols, rows }), resizeImpact(map, cols, rows), (m) => ({ ...applyGrid(m, { cols, rows }), image }),
          { label: t('d4.map.loss.image_only'), run: () => commit(t('d4.map.op.image'), (m) => ({ ...m, image })) });
        return;
      }
    }
    commit(t(image ? 'd4.map.op.image' : 'd4.map.op.image_remove'), (m) => ({ ...m, image }));
  };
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
      <GridNumber value={(g?.[k] as number) ?? 0} min={min} max={max} step={step} testId={`grid-${k}`}
        // growing (or any other field) applies while typing; a size that would cut content waits for Enter / leaving
        // the field and then asks — typing «10» over «12» never passes through a 1-column grid
        lossy={(n) => (k === 'cols' || k === 'rows') && !!g && !isEmpty(resizeImpact(map, k === 'cols' ? n : g.cols, k === 'rows' ? n : g.rows))}
        onValue={(n) => setGrid({ [k]: step < 1 ? n : Math.round(n) } as Partial<Grid>)} />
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
            <TagsInput tags={map.tags ?? []} onChange={(tags) => update((m) => ({ ...m, tags }))} />
          </Field>
          <label className="field">
            <span>{t('d4.map.use_grid')}</span>
            <input type="checkbox" checked={!!g} data-testid="grid-on" onChange={(e) => (e.target.checked
              ? commit(t('d4.map.op.grid_on'), (m) => ({ ...m, grid: { cols: 12, rows: 8, cell_px: 64, origin_x_px: 0, origin_y_px: 0 }, blocked: resizeMask([], 12, 8) }))
              : guarded(t('d4.map.op.grid_off'), gridOffImpact(map), applyGridOff))} />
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
        {isUpload(map.image) && <Rights id={map.image} />}
        <div className="caption">{g ? t('d4.map.cells', { cols: g.cols, rows: g.rows }) : t('ws.map.no_grid')} · v{map.version ?? 1}</div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ F06: «what will be lost» confirmation, F10 tags
interface Ask {
  title: string;
  impact: Impact;
  confirm: () => void;
  /** a milder alternative (e.g. «only change the picture, keep the grid») */
  alt?: { label: string; run: () => void };
}

/** Lists the concrete things an operation takes away; «Применить» runs it (undoable), «Отмена» changes nothing. */
function LossDialog({ ask, onClose, nameOf }: { ask: Ask; onClose: () => void; nameOf: (ref: string) => string }) {
  const t = useT();
  const { impact: i } = ask;
  const at = (c?: Cell | null) => (c ? ` · ${coord(c)}` : '');
  const groups: { key: string; title: string; items: ReactNode[] }[] = [
    { key: 'story', title: t('d4.map.loss.story', { n: i.story.length }),
      items: i.story.map((s) => <li key={s.id} data-testid={`loss-story-${s.id}`}>❧ {s.name || t('d4.map.sp.untitled')} <span className="caption">({s.id}{s.area[0] ? at(s.area[0]) : ''})</span></li>) },
    { key: 'objects', title: t('d4.map.loss.objects', { n: i.objects.length }),
      items: i.objects.map((o) => <li key={o.id} data-testid={`loss-object-${o.id}`}>{nameOf(o.ref)} <span className="caption">({o.id}{at(o.cell)})</span></li>) },
    { key: 'points', title: t('d4.map.loss.points', { n: i.points.length }),
      items: i.points.map((p) => <li key={p.id} data-testid={`loss-point-${p.id}`}>{t(`d4.map.cell_${p.kind}`)} <span className="caption">({p.id}{at(p.cell)})</span></li>) },
    { key: 'regions', title: t('d4.map.loss.regions', { n: i.regions.length }),
      items: i.regions.map(({ region, removed }) => <li key={region.id} data-testid={`loss-region-${region.id}`}>{t(`d4.map.zone.${zoneOf(region)}`)} <span className="caption">({region.id} · {t(removed ? 'd4.map.loss.region_removed' : 'd4.map.loss.region_cut')})</span></li>) },
  ].filter((x) => x.items.length > 0);
  return (
    <Dialog title={ask.title} onClose={onClose} testId="loss-dialog">
      <p>{t('d4.map.loss.lead')}</p>
      {groups.map((x) => (
        <div key={x.key} className="stack" style={{ gap: 4 }} data-testid={`loss-${x.key}`}>
          <h3>{x.title}</h3>
          <ul>{x.items}</ul>
        </div>
      ))}
      {i.story.length > 0 && <p className="notice" data-testid="loss-story-kept">{t('d4.map.loss.story_kept')}</p>}
      {i.blocked > 0 && <p data-testid="loss-blocked">{t('d4.map.loss.blocked', { n: i.blocked })}</p>}
      <p className="caption">{t('d4.map.loss.undo')}</p>
      <div className="row wrap" style={{ justifyContent: 'flex-end' }}>
        <button onClick={onClose} data-testid="loss-cancel">{t('common.cancel')}</button>
        {ask.alt && <button onClick={() => { ask.alt!.run(); onClose(); }} data-testid="loss-alt">{ask.alt.label}</button>}
        <button className="danger" onClick={() => { ask.confirm(); onClose(); }} data-testid="loss-confirm">{t('d4.map.loss.apply')}</button>
      </div>
    </Dialog>
  );
}

/** A grid number: shown as typed; applied while typing unless `lossy`, then only on Enter / leaving the field. */
function GridNumber({ value, min, max, step, testId, lossy, onValue }: {
  value: number; min: number; max: number; step: number; testId: string; lossy: (n: number) => boolean; onValue: (n: number) => void;
}) {
  const [raw, setRaw] = useState<string | null>(null);
  const valid = (s: string) => {
    const n = Number(s);
    return s.trim() !== '' && Number.isFinite(n) && n >= min && n <= max ? n : null;
  };
  const commitRaw = () => {
    if (raw == null) return;
    const n = valid(raw);
    setRaw(null);
    if (n != null && n !== value) onValue(n);
  };
  return (
    <input type="number" min={min} max={max} step={step} value={raw ?? String(value)} data-testid={testId}
      onChange={(e) => {
        const n = valid(e.target.value);
        if (n != null && !lossy(n)) { setRaw(null); if (n !== value) onValue(n); } else setRaw(e.target.value);
      }}
      onBlur={commitRaw} onKeyDown={(e) => { if (e.key === 'Enter') commitRaw(); if (e.key === 'Escape') setRaw(null); }} />
  );
}

/** F10: tags as typed («лес, горы»): the text is kept while editing and parsed on Enter / leaving the field. */
function TagsInput({ tags, onChange }: { tags: string[]; onChange: (tags: string[]) => void }) {
  const [raw, setRaw] = useState<string | null>(null);
  const done = () => {
    if (raw == null) return;
    const next = parseTags(raw);
    setRaw(null);
    if (next.join('\u0000') !== tags.join('\u0000')) onChange(next);
  };
  return (
    <input value={raw ?? tags.join(', ')} onChange={(e) => setRaw(e.target.value)} onBlur={done}
      onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); done(); } }} data-testid="map-tags" />
  );
}
