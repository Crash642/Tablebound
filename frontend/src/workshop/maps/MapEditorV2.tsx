/**
 * Prepared map editor (rules v2 MapDef): background image by asset id (upload/choose), optional
 * grid (cols/rows/cell px/origin), the static blocked mask, entry/exit/spawn points, regions
 * (placement / area) and base objects. No story here. View maths reuse gm/editorMath.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { Cell, Grid, MapDef, MapPoint, Placement, PointKind, Rect, Region } from '../../api/types';
import { api } from '../../api/http';
import { v2 } from '../../api/v2';
import { navigate } from '../../app/router';
import { describeError, isMissing, Labeled, NotAvailable } from '../../app/ui';
import { fitView, screenToMap, zoomAt, type View } from '../../gm/editorMath';
import { useT } from '../../i18n';
import { RefSelect } from '../forms/fields';
import { localId, newId } from '../ids';
import { useLibraryIndex } from '../libraryIndex';

const TOOLS = ['block', 'erase', 'entry', 'exit', 'spawn', 'region', 'object', 'select'] as const;
type Tool = (typeof TOOLS)[number];
const POINT_COLORS: Record<PointKind, string> = { entry: '#3fb67a', exit: '#e0a83a', spawn: '#5b9bff' };

interface AssetInfo { id: string; filename?: string; width?: number; height?: number }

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

export function MapEditorV2({ id, returnTo }: { id: string | null; returnTo: string | null }) {
  const t = useT();
  const [map, setMap] = useState<MapDef | null>(id ? null : blankMap());
  const [loadErr, setLoadErr] = useState<unknown>(null);
  const [dirty, setDirty] = useState(false);
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);
  const [tool, setTool] = useState<Tool>('block');
  const [regionPurpose, setRegionPurpose] = useState<Region['purpose']>('placement');
  const [objectRef, setObjectRef] = useState<string>('');
  const [selected, setSelected] = useState<Cell | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!id) return;
    v2.maps.get(id).then((m) => { setMap(m); setDirty(false); }, setLoadErr);
  }, [id]);

  const update = useCallback((fn: (m: MapDef) => MapDef) => {
    setMap((m) => (m ? fn(m) : m));
    setDirty(true);
  }, []);

  if (loadErr) return isMissing(loadErr) ? <NotAvailable error={loadErr} /> : <div className="notice err" role="alert">{describeError(loadErr)}</div>;
  if (!map) return <p className="muted">{t('common.loading')}</p>;

  const save = async (andReturn: boolean) => {
    setBusy(true);
    setMsg(null);
    try {
      const body = id ? map : { ...map, id: map.id || newId('map', map.name) };
      const stored = id ? await v2.maps.update(id, map, map.version) : await v2.maps.create(body);
      const saved: MapDef = stored?.map ? { ...stored.map, version: stored.version } : body;
      const savedId = stored?.id ?? body.id;
      setDirty(false);
      if (andReturn && returnTo) {
        const u = new URL(returnTo, location.origin);
        u.searchParams.set('created_map', savedId);
        navigate(u.pathname + u.search);
        return;
      }
      if (!id) navigate(`/workshop/maps/${encodeURIComponent(savedId)}${returnTo ? `?return=${encodeURIComponent(returnTo)}` : ''}`, true);
      else setMap(saved);
      setMsg({ kind: 'ok', text: t('ws.saved') });
    } catch (e) {
      setMsg({ kind: 'err', text: describeError(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="map-editor-v2" data-testid="map-editor">
      <aside className="side-panel">
        {returnTo && <div className="notice">{t('ws.map.return_hint')}</div>}
        <Labeled label={t('field.name')}>
          <input value={map.name} maxLength={80} onChange={(e) => update((m) => ({ ...m, name: e.target.value }))} data-testid="map-name" />
        </Labeled>
        <Labeled label={t('field.description')}>
          <textarea value={map.description ?? ''} maxLength={2000} onChange={(e) => update((m) => ({ ...m, description: e.target.value }))} />
        </Labeled>
        <ImagePicker value={map.image ?? null} onChange={(image, size) => update((m) => {
          const next = { ...m, image };
          if (size && m.grid && size.width && size.height) {
            const cols = Math.max(1, Math.min(200, Math.floor(size.width / m.grid.cell_px)));
            const rows = Math.max(1, Math.min(200, Math.floor(size.height / m.grid.cell_px)));
            next.grid = { ...m.grid, cols, rows };
            next.blocked = resizeMask(m.blocked, cols, rows);
          }
          return next;
        })} />
        <GridForm map={map} update={update} />
        <section>
          <h3>{t('ws.map.tools')}</h3>
          <div className="tool-grid" role="toolbar" aria-label={t('ws.map.tools')}>
            {TOOLS.map((x, i) => (
              <button key={x} className={tool === x ? 'on' : ''} disabled={!map.grid && x !== 'select'} onClick={() => setTool(x)} title={`${i + 1}`} data-testid={`tool-${x}`}>
                {t(`ws.map.tool.${x}`)}
              </button>
            ))}
          </div>
          {tool === 'region' && (
            <label className="inline"><span>{t('field.purpose')}</span>
              <select value={regionPurpose} onChange={(e) => setRegionPurpose(e.target.value as Region['purpose'])}>
                <option value="placement">{t('enum.region_purpose.placement')}</option>
                <option value="area">{t('enum.region_purpose.area')}</option>
              </select>
            </label>
          )}
          {tool === 'object' && (
            <label className="inline"><span>{t('ws.map.object_ref')}</span>
              <RefSelect kinds={['world_object']} value={objectRef} onChange={(v) => setObjectRef(v ?? '')} testId="object-ref" />
            </label>
          )}
          <p className="hint">{t(`ws.map.tool.${tool}.hint`)}</p>
          {!map.grid && <p className="hint">{t('ws.map.no_grid_hint')}</p>}
        </section>
        <MapLists map={map} update={update} selected={selected} />
      </aside>
      <div className="map-main">
        {msg && <div className={`notice ${msg.kind}`} role="status" data-testid="map-msg">{msg.text}</div>}
        <MapCanvas map={map} tool={tool} regionPurpose={regionPurpose} objectRef={objectRef} update={update} onSelect={setSelected} setTool={setTool} />
        <div className="def-foot">
          <span className="muted">{dirty ? t('ws.unsaved') : t('ws.no_changes')}</span>
          <span className="grow" />
          {id && !dirty && <a className="button" href={v2.mapExportUrl(id)} download data-testid="map-export">{t('ws.map.export')}</a>}
          {returnTo && <button onClick={() => navigate(returnTo)}>{t('ws.map.back_without_save')}</button>}
          <button className={returnTo ? '' : 'primary'} disabled={busy || !map.name.trim() || (!dirty && !!id)} onClick={() => save(false)} data-testid="map-save">{t('common.save')}</button>
          {returnTo && <button className="primary" disabled={busy || !map.name.trim()} onClick={() => save(true)} data-testid="map-save-return">{t('ws.map.save_return')}</button>}
        </div>
      </div>
    </div>
  );
}

function ImagePicker({ value, onChange }: { value: string | null; onChange: (id: string | null, size?: { width?: number; height?: number }) => void }) {
  const t = useT();
  const [assets, setAssets] = useState<AssetInfo[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const loadAssets = () => api.get<{ assets: AssetInfo[] }>('/api/assets').then((b) => setAssets(b.assets), (e) => setErr(describeError(e)));
  const upload = async (f: File) => {
    setErr(null);
    const fd = new FormData();
    fd.append('file', f);
    try {
      const r = await fetch('/api/assets', { method: 'POST', body: fd });
      const b = await r.json();
      if (!r.ok) throw new Error(b?.error?.message ?? r.statusText);
      onChange(String(b.id), { width: b.width, height: b.height });
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  return (
    <Labeled label={t('field.image')} hint={t('ws.map.image_hint')} error={err}>
      <div className="col">
        <div className="row nowrap">
          <input value={value ?? ''} placeholder={t('ws.asset_id')} pattern="^[a-z0-9][a-z0-9_.\-]{0,95}$" onChange={(e) => onChange(e.target.value.trim() || null)} data-testid="map-image" />
          {value && <button className="chip-x" aria-label={t('common.remove')} onClick={() => onChange(null)}>×</button>}
        </div>
        <div className="row">
          <button onClick={() => fileRef.current?.click()}>{t('ws.map.upload')}</button>
          <button onClick={loadAssets}>{t('ws.map.choose_asset')}</button>
          <input ref={fileRef} type="file" accept="image/*" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
        </div>
        {assets && (
          <select value="" onChange={(e) => {
            const a = assets.find((x) => x.id === e.target.value);
            if (a) onChange(a.id, { width: a.width, height: a.height });
          }} aria-label={t('ws.map.choose_asset')}>
            <option value="">{assets.length ? t('common.choose') : t('ws.map.no_assets')}</option>
            {assets.map((a) => <option key={a.id} value={a.id}>{a.filename ?? a.id}{a.width ? ` (${a.width}×${a.height})` : ''}</option>)}
          </select>
        )}
      </div>
    </Labeled>
  );
}

function GridForm({ map, update }: { map: MapDef; update: (fn: (m: MapDef) => MapDef) => void }) {
  const t = useT();
  const g = map.grid;
  const setGrid = (patch: Partial<Grid>) => update((m) => {
    const ng = { ...(m.grid as Grid), ...patch };
    return { ...m, grid: ng, blocked: resizeMask(m.blocked, ng.cols, ng.rows),
      points: (m.points ?? []).filter((p) => !p.cell || inGrid(ng, p.cell)),
      objects: (m.objects ?? []).filter((o) => !o.cell || inGrid(ng, o.cell)) };
  });
  const num = (k: keyof Grid, min: number, max: number, step = 1) => (
    <label className="inline"><span>{t(`field.grid_${k}`)}</span>
      <input className="num" type="number" min={min} max={max} step={step} value={(g?.[k] as number) ?? 0} data-testid={`grid-${k}`}
        onChange={(e) => {
          const n = Number(e.target.value);
          if (e.target.value !== '' && Number.isFinite(n) && n >= min && n <= max) setGrid({ [k]: step < 1 ? n : Math.round(n) } as Partial<Grid>);
        }} />
    </label>
  );
  return (
    <section>
      <h3>{t('ws.map.grid')}</h3>
      <label className="toggle">
        <input type="checkbox" checked={!!g} data-testid="grid-on" onChange={(e) => update((m) => e.target.checked
          ? { ...m, grid: { cols: 12, rows: 8, cell_px: 64, origin_x_px: 0, origin_y_px: 0 }, blocked: resizeMask([], 12, 8) }
          : { ...m, grid: null, blocked: [], points: (m.points ?? []).map((p) => ({ ...p, cell: null })), objects: (m.objects ?? []).map((o) => ({ ...o, cell: null })), regions: [] })} />
        {t('ws.map.grid_on')}
      </label>
      {g && (
        <div className="row">
          {num('cols', 1, 200)}{num('rows', 1, 200)}{num('cell_px', 1, 1000, 0.5)}{num('origin_x_px', -10000, 10000, 0.5)}{num('origin_y_px', -10000, 10000, 0.5)}
        </div>
      )}
      {!g && <p className="hint">{t('ws.map.no_grid_hint')}</p>}
    </section>
  );
}

function MapLists({ map, update, selected }: { map: MapDef; update: (fn: (m: MapDef) => MapDef) => void; selected: Cell | null }) {
  const t = useT();
  const idx = useLibraryIndex();
  const at = (c?: Cell | null) => (c ? `(${c.x}, ${c.y})` : t('ws.map.no_cell'));
  const hit = (c?: Cell | null) => !!(selected && c && c.x === selected.x && c.y === selected.y);
  const addPointNoGrid = (kind: PointKind) => update((m) => ({ ...m, points: [...(m.points ?? []), { id: localId(kind, (m.points ?? []).map((p) => p.id)), kind, cell: null }] }));
  return (
    <>
      <section>
        <h3>{t('ws.map.points')}</h3>
        {!map.grid && (
          <div className="row">{(['entry', 'exit', 'spawn'] as PointKind[]).map((k) => <button key={k} onClick={() => addPointNoGrid(k)}>{t(`enum.point_kind.${k}`)}</button>)}</div>
        )}
        <ul className="mini-list" data-testid="point-list">
          {(map.points ?? []).map((p) => (
            <li key={p.id} className={hit(p.cell) ? 'hit' : ''}>
              <span className="dot" style={{ background: POINT_COLORS[p.kind] }} />
              <PointIdInput p={p} onRename={(nid) => update((m) => ({ ...m, points: (m.points ?? []).map((x) => (x.id === p.id ? { ...x, id: nid } : x)) }))} />
              <span className="muted">{t(`enum.point_kind.${p.kind}`)} {at(p.cell)}</span>
              <button className="chip-x" aria-label={t('common.remove')} onClick={() => update((m) => ({ ...m, points: (m.points ?? []).filter((x) => x.id !== p.id) }))}>×</button>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h3>{t('ws.map.regions')}</h3>
        <ul className="mini-list" data-testid="region-list">
          {(map.regions ?? []).map((r) => (
            <li key={r.id}>
              <strong>{r.id}</strong> <span className="muted">{t(`enum.region_purpose.${r.purpose}`)} · {r.rects.map((x) => `${x.x},${x.y} ${x.w}×${x.h}`).join('; ')}</span>
              <button className="chip-x" aria-label={t('common.remove')} onClick={() => update((m) => ({ ...m, regions: (m.regions ?? []).filter((x) => x.id !== r.id) }))}>×</button>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h3>{t('ws.map.objects')}</h3>
        <ul className="mini-list" data-testid="object-list">
          {(map.objects ?? []).map((o) => (
            <li key={o.id} className={hit(o.cell) ? 'hit' : ''}>
              <strong>{idx.byId(o.ref)?.name ?? o.ref}</strong> <span className="muted">{o.id} {at(o.cell)}</span>
              <button className="chip-x" aria-label={t('common.remove')} onClick={() => update((m) => ({ ...m, objects: (m.objects ?? []).filter((x) => x.id !== o.id) }))}>×</button>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

function PointIdInput({ p, onRename }: { p: MapPoint; onRename: (id: string) => void }) {
  const [text, setText] = useState(p.id);
  return <input className="short" value={text} pattern="^[a-z0-9][a-z0-9_.\-]{0,63}$" onChange={(e) => setText(e.target.value)}
    onBlur={() => (/^[a-z0-9][a-z0-9_.-]{0,63}$/.test(text) ? onRename(text) : setText(p.id))} aria-label="id" />;
}

function MapCanvas({ map, tool, regionPurpose, objectRef, update, onSelect, setTool }: {
  map: MapDef; tool: Tool; regionPurpose: Region['purpose']; objectRef: string;
  update: (fn: (m: MapDef) => MapDef) => void; onSelect: (c: Cell | null) => void; setTool: (t: Tool) => void;
}) {
  const t = useT();
  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState({ w: 800, h: 500 });
  const [img, setImg] = useState<HTMLImageElement | null>(null);
  const [imgErr, setImgErr] = useState(false);
  const [view, setView] = useState<View | null>(null);
  const drag = useRef<{ kind: 'paint' | 'pan' | 'rect'; start: { x: number; y: number }; last?: Cell; view?: View; blocked?: boolean } | null>(null);
  const [rectPreview, setRectPreview] = useState<Rect | null>(null);
  const g = map.grid ?? null;

  const extent = useMemo(() => {
    const w = g ? (g.origin_x_px ?? 0) + g.cols * g.cell_px : 0;
    const h = g ? (g.origin_y_px ?? 0) + g.rows * g.cell_px : 0;
    return { w: Math.max(w, img?.naturalWidth ?? 0, 100), h: Math.max(h, img?.naturalHeight ?? 0, 100) };
  }, [g, img]);

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    setImg(null);
    setImgErr(false);
    if (!map.image) return;
    const i = new Image();
    i.onload = () => setImg(i);
    i.onerror = () => setImgErr(true);
    i.src = `/api/assets/${encodeURIComponent(map.image)}`;
  }, [map.image]);

  const fit = useCallback(() => setView(fitView(extent.w, extent.h, size.w, size.h)), [extent, size]);
  useEffect(() => {
    fit();
  }, [fit]);

  const cellAt = (sx: number, sy: number): Cell | null => {
    if (!g || !view) return null;
    const p = screenToMap(view, { x: sx, y: sy });
    const c = { x: Math.floor((p.x - (g.origin_x_px ?? 0)) / g.cell_px), y: Math.floor((p.y - (g.origin_y_px ?? 0)) / g.cell_px) };
    return inGrid(g, c) ? c : null;
  };

  // drawing
  useEffect(() => {
    const cv = canvas.current;
    if (!cv || !view) return;
    const dpr = window.devicePixelRatio || 1;
    cv.width = size.w * dpr;
    cv.height = size.h * dpr;
    const ctx = cv.getContext('2d')!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = '#0d0e11';
    ctx.fillRect(0, 0, size.w, size.h);
    ctx.save();
    ctx.translate(view.tx, view.ty);
    ctx.scale(view.z, view.z);
    if (img) ctx.drawImage(img, 0, 0);
    if (g) {
      const ox = g.origin_x_px ?? 0, oy = g.origin_y_px ?? 0, c = g.cell_px;
      ctx.fillStyle = 'rgba(229,83,75,0.45)';
      (map.blocked ?? []).forEach((row, y) => [...row].forEach((ch, x) => ch === '#' && ctx.fillRect(ox + x * c, oy + y * c, c, c)));
      for (const r of map.regions ?? []) {
        ctx.fillStyle = r.purpose === 'area' ? 'rgba(224,168,58,0.18)' : 'rgba(91,155,255,0.18)';
        ctx.strokeStyle = r.purpose === 'area' ? '#e0a83a' : '#5b9bff';
        ctx.lineWidth = 2 / view.z;
        for (const q of r.rects) {
          ctx.fillRect(ox + q.x * c, oy + q.y * c, q.w * c, q.h * c);
          ctx.strokeRect(ox + q.x * c, oy + q.y * c, q.w * c, q.h * c);
        }
      }
      if (rectPreview) {
        ctx.strokeStyle = '#fff';
        ctx.setLineDash([6 / view.z, 4 / view.z]);
        ctx.strokeRect(ox + rectPreview.x * c, oy + rectPreview.y * c, rectPreview.w * c, rectPreview.h * c);
        ctx.setLineDash([]);
      }
      ctx.strokeStyle = 'rgba(255,255,255,0.22)';
      ctx.lineWidth = 1 / view.z;
      ctx.beginPath();
      for (let x = 0; x <= g.cols; x++) { ctx.moveTo(ox + x * c, oy); ctx.lineTo(ox + x * c, oy + g.rows * c); }
      for (let y = 0; y <= g.rows; y++) { ctx.moveTo(ox, oy + y * c); ctx.lineTo(ox + g.cols * c, oy + y * c); }
      ctx.stroke();
      for (const o of map.objects ?? []) {
        if (!o.cell) continue;
        ctx.fillStyle = '#c792ea';
        ctx.fillRect(ox + o.cell.x * c + c * 0.2, oy + o.cell.y * c + c * 0.2, c * 0.6, c * 0.6);
      }
      for (const p of map.points ?? []) {
        if (!p.cell) continue;
        ctx.fillStyle = POINT_COLORS[p.kind];
        ctx.beginPath();
        ctx.arc(ox + (p.cell.x + 0.5) * c, oy + (p.cell.y + 0.5) * c, c * 0.32, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = '#000';
        ctx.font = `${Math.max(8, c * 0.3)}px system-ui`;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(p.kind[0].toUpperCase() + p.kind.slice(1, 2), ox + (p.cell.x + 0.5) * c, oy + (p.cell.y + 0.5) * c);
      }
    }
    ctx.restore();
  }, [map, img, view, size, g, rectPreview]);

  const local = (e: React.PointerEvent | React.WheelEvent) => {
    const r = canvas.current!.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  };

  const applyAt = (c: Cell, first: boolean) => {
    if (!g) return;
    if (tool === 'block' || tool === 'erase') {
      update((m) => ({ ...m, blocked: setCell(m.blocked ?? [], c.x, c.y, tool === 'block') }));
    } else if (first && (tool === 'entry' || tool === 'exit' || tool === 'spawn')) {
      update((m) => ({ ...m, points: [...(m.points ?? []), { id: localId(tool, idsOf(m)), kind: tool, cell: c }] }));
    } else if (first && tool === 'object') {
      if (!objectRef) return;
      update((m) => ({ ...m, objects: [...(m.objects ?? []), { id: localId('obj', idsOf(m)), ref: objectRef, cell: c } as Placement] }));
    } else if (first && tool === 'select') {
      onSelect(c);
    }
  };

  const onDown = (e: React.PointerEvent) => {
    const p = local(e);
    (e.target as Element).setPointerCapture(e.pointerId);
    if (e.button === 1 || e.button === 2 || e.shiftKey || !g) {
      drag.current = { kind: 'pan', start: p, view: view! };
      return;
    }
    const c = cellAt(p.x, p.y);
    if (!c) return;
    if (tool === 'region') {
      drag.current = { kind: 'rect', start: p, last: c };
      setRectPreview({ x: c.x, y: c.y, w: 1, h: 1 });
      return;
    }
    drag.current = { kind: 'paint', start: p, last: c };
    applyAt(c, true);
  };
  const onMove = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const p = local(e);
    if (d.kind === 'pan' && d.view) {
      setView({ ...d.view, tx: d.view.tx + p.x - d.start.x, ty: d.view.ty + p.y - d.start.y });
      return;
    }
    const c = cellAt(p.x, p.y);
    if (!c) return;
    if (d.kind === 'rect' && d.last) {
      const a = d.last;
      setRectPreview({ x: Math.min(a.x, c.x), y: Math.min(a.y, c.y), w: Math.abs(a.x - c.x) + 1, h: Math.abs(a.y - c.y) + 1 });
    } else if (d.kind === 'paint' && (tool === 'block' || tool === 'erase') && (!d.last || d.last.x !== c.x || d.last.y !== c.y)) {
      d.last = c;
      applyAt(c, false);
    }
  };
  const onUp = () => {
    const d = drag.current;
    drag.current = null;
    if (d?.kind === 'rect' && rectPreview) {
      const r = rectPreview;
      update((m) => ({ ...m, regions: [...(m.regions ?? []), { id: localId(regionPurpose === 'area' ? 'area' : 'place', idsOf(m)), purpose: regionPurpose, rects: [r], kinds: [], groups: [] }] }));
      setRectPreview(null);
    }
  };
  const onWheel = (e: React.WheelEvent) => {
    if (!view) return;
    setView(zoomAt(view, local(e), e.deltaY < 0 ? 1.15 : 1 / 1.15));
  };
  const onKey = (e: React.KeyboardEvent) => {
    const n = Number(e.key);
    if (n >= 1 && n <= TOOLS.length) setTool(TOOLS[n - 1]);
    else if ((e.key === '+' || e.key === '=') && view) setView(zoomAt(view, { x: size.w / 2, y: size.h / 2 }, 1.2));
    else if (e.key === '-' && view) setView(zoomAt(view, { x: size.w / 2, y: size.h / 2 }, 1 / 1.2));
    else if (e.key === '0') fit();
    else if (view && e.key.startsWith('Arrow')) {
      const dx = e.key === 'ArrowLeft' ? 40 : e.key === 'ArrowRight' ? -40 : 0;
      const dy = e.key === 'ArrowUp' ? 40 : e.key === 'ArrowDown' ? -40 : 0;
      setView({ ...view, tx: view.tx + dx, ty: view.ty + dy });
      e.preventDefault();
    }
  };

  return (
    <div className="map-canvas-wrap" ref={wrap}>
      <canvas ref={canvas} tabIndex={0} aria-label={t('ws.map.canvas')} data-testid="map-canvas" style={{ width: size.w, height: size.h }}
        onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onWheel={onWheel} onKeyDown={onKey} onContextMenu={(e) => e.preventDefault()} />
      <div className="editor-zoom">
        <button onClick={() => view && setView(zoomAt(view, { x: size.w / 2, y: size.h / 2 }, 1.2))} aria-label="+">+</button>
        <button onClick={() => view && setView(zoomAt(view, { x: size.w / 2, y: size.h / 2 }, 1 / 1.2))} aria-label="-">−</button>
        <button onClick={fit}>{t('ws.map.fit')}</button>
      </div>
      {imgErr && <div className="canvas-note warn-text">{t('ws.map.image_missing')}</div>}
      <div className="canvas-note hint">{t('ws.map.canvas_hint')}</div>
    </div>
  );
}

function idsOf(m: MapDef): string[] {
  return [...(m.points ?? []).map((p) => p.id), ...(m.regions ?? []).map((r) => r.id), ...(m.objects ?? []).map((o) => o.id)];
}
