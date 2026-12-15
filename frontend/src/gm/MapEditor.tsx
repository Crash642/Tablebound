/**
 * GM map editor in MAP space: pan/zoom, fog brush & rectangles, regions, tokens with
 * snapping, ruler and map-grid calibration. The GM sees hidden areas through a tint and
 * hidden tokens as dashed ghosts; what the table shows is the separate projector preview.
 */
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { Vec2 } from '../calibration/geometry';
import { loadImage, useFogImage } from '../renderer/ProjectionCanvas';
import { drawGrid, drawToken, sceneMapToTable } from '../renderer/renderTable';
import type { Scene, Token } from '../shared/protocol';
import {
  fitView, formatMeasure, gridFromDrag, mapToScreen, maybeSnap, measure, rectFrom, screenToMap, shouldAddPoint,
  zoomAt, type View,
} from './editorMath';
import type { GmCtx } from './ui';

export type Tool = 'select' | 'reveal' | 'hide' | 'rect-reveal' | 'rect-hide' | 'region' | 'token' | 'ruler' | 'grid';

export interface ToolOptions {
  brushCells: number;
  tokenLabel: string;
  tokenColor: string;
  tokenSizeMm: number;
  tokenHidden: boolean;
}

type Drag =
  | { kind: 'pan'; start: Vec2; view: View }
  | { kind: 'token'; id: string; offset: Vec2; pos: Vec2 }
  | { kind: 'brush'; points: Vec2[]; pending: Vec2[] }
  | { kind: 'rect' | 'ruler' | 'grid'; a: Vec2; b: Vec2 };

const FLUSH_MS = 120;
const MAX_BATCH = 300;

export function MapEditor(props: {
  ctx: GmCtx; scene: Scene; tool: Tool; opts: ToolOptions;
  selected: string | null; onSelect: (id: string | null) => void;
}) {
  const { ctx, scene, tool, opts } = props;
  const wrapRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0, dpr: 1 }); // 0 until measured: the first fit must use the real size
  const [view, setView] = useState<View | null>(null);
  const [img, setImg] = useState<HTMLImageElement | null>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [hover, setHover] = useState<Vec2 | null>(null);
  const dragRef = useRef<Drag | null>(null);
  const flushTimer = useRef<number | undefined>(undefined);
  const fog = useFogImage(ctx.sessionId, scene.id, scene.fog.rev, scene.fog.enabled, scene.fog.closed_rev);
  const spaceDown = useRef(false);

  const M = sceneMapToTable(scene, ctx.state.projection);
  const mmPerMapPx = Math.hypot(M[0], M[3]);
  const trueScale = scene.placement.scale_mode === 'true';
  const radius = Math.max(4, opts.brushCells * scene.grid.map_cell_px * 0.5);

  const setD = (d: Drag | null) => {
    dragRef.current = d;
    setDrag(d);
  };

  useLayoutEffect(() => {
    const el = wrapRef.current!;
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight, dpr: window.devicePixelRatio || 1 }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // (MapTab keys this component by scene id: a new scene starts with a fresh view.)
  useEffect(() => {
    if (!scene.map_url) return;
    let live = true;
    loadImage(scene.map_url).then((el) => live && setImg(el), () => {});
    return () => {
      live = false;
    };
  }, [scene.map_url]);

  useEffect(() => {
    if (!view && size.w > 0 && size.h > 0) setView(fitView(scene.map_w_px, scene.map_h_px, size.w, size.h));
  }, [view, size, scene.map_w_px, scene.map_h_px]);

  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.code === 'Space' && !(e.target instanceof HTMLInputElement)) spaceDown.current = true;
    };
    const up = (e: KeyboardEvent) => e.code === 'Space' && (spaceDown.current = false);
    window.addEventListener('keydown', down);
    window.addEventListener('keyup', up);
    return () => {
      window.removeEventListener('keydown', down);
      window.removeEventListener('keyup', up);
    };
  }, []);

  // --- drawing ---------------------------------------------------------------------------
  useEffect(() => {
    const c = canvasRef.current;
    if (!c || !view) return;
    const g = c.getContext('2d')!;
    const { w, h, dpr } = size;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.fillStyle = '#1b1b1f';
    g.fillRect(0, 0, w, h);
    g.setTransform(dpr * view.z, 0, 0, dpr * view.z, dpr * view.tx, dpr * view.ty);
    if (img) g.drawImage(img, 0, 0, scene.map_w_px, scene.map_h_px);
    else {
      g.fillStyle = '#333';
      g.fillRect(0, 0, scene.map_w_px, scene.map_h_px);
    }
    drawGrid(g, scene, 1 / view.z);
    if (scene.fog.enabled && fog) {
      g.save();
      g.globalAlpha = 0.6; // GM sees through the fog
      g.drawImage(fog, 0, 0, scene.map_w_px, scene.map_h_px);
      g.restore();
    }
    const d = drag;
    if (d?.kind === 'brush') {
      g.save();
      g.fillStyle = tool === 'reveal' ? 'rgba(120,220,140,0.35)' : 'rgba(10,10,10,0.55)';
      for (const p of d.points) {
        g.beginPath();
        g.arc(p.x, p.y, radius, 0, Math.PI * 2);
        g.fill();
      }
      g.restore();
    }
    for (const r of Object.values(scene.regions)) {
      g.save();
      g.setLineDash([8 / view.z, 6 / view.z]);
      g.strokeStyle = '#ffcc4d';
      g.lineWidth = 2 / view.z;
      g.strokeRect(r.x_map_px, r.y_map_px, r.w_map_px, r.h_map_px);
      g.fillStyle = '#ffcc4d';
      g.font = `${13 / view.z}px sans-serif`;
      g.textBaseline = 'top';
      g.fillText(r.name, r.x_map_px + 4 / view.z, r.y_map_px + 4 / view.z);
      g.restore();
    }
    for (const t of Object.values(scene.tokens)) {
      const pos = d?.kind === 'token' && d.id === t.id ? d.pos : t.pos_map_px;
      drawToken(g, pos.x, pos.y, t.size_mm / mmPerMapPx, t.color, t.label, t.hidden);
      if (t.id === props.selected) {
        g.save();
        g.strokeStyle = '#4da3ff';
        g.lineWidth = 3 / view.z;
        g.beginPath();
        g.arc(pos.x, pos.y, t.size_mm / mmPerMapPx / 2 + 6 / view.z, 0, Math.PI * 2);
        g.stroke();
        g.restore();
      }
    }
    if (d && (d.kind === 'rect' || d.kind === 'ruler' || d.kind === 'grid')) {
      g.save();
      g.lineWidth = 2 / view.z;
      g.strokeStyle = d.kind === 'ruler' ? '#4da3ff' : d.kind === 'grid' ? '#ff6bd5' : '#ffcc4d';
      if (d.kind === 'rect') {
        const r = rectFrom(d.a, d.b);
        g.strokeRect(r.x_map_px, r.y_map_px, r.w_map_px, r.h_map_px);
      } else {
        g.beginPath();
        g.moveTo(d.a.x, d.a.y);
        g.lineTo(d.b.x, d.b.y);
        g.stroke();
      }
      g.restore();
    }
    if (hover && (tool === 'reveal' || tool === 'hide')) {
      g.save();
      g.strokeStyle = '#fff';
      g.lineWidth = 1.5 / view.z;
      g.beginPath();
      g.arc(hover.x, hover.y, radius, 0, Math.PI * 2);
      g.stroke();
      g.restore();
    }
  }, [view, size, img, fog, scene, drag, hover, tool, radius, mmPerMapPx, props.selected]);

  // --- input -------------------------------------------------------------------------------
  const local = (e: React.PointerEvent | React.WheelEvent): Vec2 => {
    const r = canvasRef.current!.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  };

  const flushBrush = () => {
    window.clearTimeout(flushTimer.current);
    flushTimer.current = undefined;
    const d = dragRef.current;
    if (d?.kind !== 'brush' || !d.pending.length) return;
    const points = d.pending.splice(0, MAX_BATCH);
    ctx.run('fog.paint', { scene_id: scene.id, mode: tool === 'reveal' ? 'reveal' : 'hide', radius_map_px: radius, points });
  };

  const tokenAt = (m: Vec2): Token | null => {
    const list = Object.values(scene.tokens).reverse();
    return list.find((t) => Math.hypot(t.pos_map_px.x - m.x, t.pos_map_px.y - m.y) <= t.size_mm / mmPerMapPx / 2) ?? null;
  };

  const onDown = (e: React.PointerEvent) => {
    if (!view) return;
    canvasRef.current!.setPointerCapture(e.pointerId);
    const s = local(e), m = screenToMap(view, s);
    if (e.button === 1 || e.button === 2 || spaceDown.current) {
      setD({ kind: 'pan', start: s, view });
      return;
    }
    switch (tool) {
      case 'select': {
        const t = tokenAt(m);
        props.onSelect(t?.id ?? null);
        setD(t ? { kind: 'token', id: t.id, offset: { x: t.pos_map_px.x - m.x, y: t.pos_map_px.y - m.y }, pos: t.pos_map_px }
          : { kind: 'pan', start: s, view });
        break;
      }
      case 'reveal':
      case 'hide':
        setD({ kind: 'brush', points: [m], pending: [m] });
        flushTimer.current = window.setTimeout(flushBrush, FLUSH_MS);
        break;
      case 'rect-reveal':
      case 'rect-hide':
      case 'region':
        setD({ kind: 'rect', a: m, b: m });
        break;
      case 'ruler':
        setD({ kind: 'ruler', a: maybeSnap(m, scene.grid), b: m });
        break;
      case 'grid':
        setD({ kind: 'grid', a: m, b: m });
        break;
      case 'token':
        ctx.run('token.create', { scene_id: scene.id, token: {
          label: opts.tokenLabel, color: opts.tokenColor, size_mm: opts.tokenSizeMm, hidden: opts.tokenHidden,
          pos_map_px: maybeSnap(m, scene.grid),
        } });
        break;
    }
  };

  const onMove = (e: React.PointerEvent) => {
    if (!view) return;
    const s = local(e), m = screenToMap(view, s);
    setHover(m);
    const d = dragRef.current;
    if (!d) return;
    if (d.kind === 'pan') setView({ ...d.view, tx: d.view.tx + s.x - d.start.x, ty: d.view.ty + s.y - d.start.y });
    else if (d.kind === 'token') setD({ ...d, pos: { x: m.x + d.offset.x, y: m.y + d.offset.y } });
    else if (d.kind === 'brush') {
      if (shouldAddPoint(d.points[d.points.length - 1], m, radius)) {
        d.points.push(m);
        d.pending.push(m);
        setD({ ...d });
        if (d.pending.length >= MAX_BATCH) flushBrush();
        else if (flushTimer.current === undefined) flushTimer.current = window.setTimeout(flushBrush, FLUSH_MS);
      }
    } else if (d.kind === 'ruler') setD({ ...d, b: maybeSnap(m, scene.grid) });
    else setD({ ...d, b: m });
  };

  const onUp = () => {
    const d = dragRef.current;
    setD(null);
    if (!d) return;
    if (d.kind === 'token') {
      const t = scene.tokens[d.id];
      const pos = maybeSnap(d.pos, scene.grid);
      if (t && (pos.x !== t.pos_map_px.x || pos.y !== t.pos_map_px.y)) {
        ctx.run('token.update', { scene_id: scene.id, token_id: d.id, patch: { pos_map_px: pos } });
      }
    } else if (d.kind === 'brush') {
      dragRef.current = d; // flush the tail of the stroke
      flushBrush();
      dragRef.current = null;
    } else if (d.kind === 'rect') {
      const r = rectFrom(d.a, d.b);
      if (r.w_map_px * view!.z < 4 || r.h_map_px * view!.z < 4) return;
      if (tool === 'region') {
        const name = window.prompt('Название области (видно только ведущему):', 'Новая область');
        if (name?.trim()) ctx.run('region.create', { scene_id: scene.id, region: { name: name.trim().slice(0, 60), ...r } });
      } else ctx.run('fog.rect', { scene_id: scene.id, mode: tool === 'rect-reveal' ? 'reveal' : 'hide', ...r });
    } else if (d.kind === 'grid') {
      const n = Number(window.prompt('Через сколько клеток вы протянули линию?', '1')?.replace(',', '.'));
      const g = gridFromDrag(d.a, d.b, n);
      if (g) ctx.run('scene.update', { scene_id: scene.id, grid: { ...scene.grid, ...g, kind: 'square' } }, `Клетка карты: ${g.map_cell_px} px`);
      else if (n) ctx.notify('err', 'Не удалось определить размер клетки: протяните линию подлиннее и укажите число клеток ≥ 1');
    }
  };

  const onWheel = (e: React.WheelEvent) => {
    if (!view) return;
    setView(zoomAt(view, local(e), Math.exp(-e.deltaY * 0.0015)));
  };

  const ruler = drag?.kind === 'ruler' || drag?.kind === 'grid' ? drag : null;
  const rulerText = drag?.kind === 'ruler' ? formatMeasure(measure(drag.a, drag.b, scene.grid, mmPerMapPx, trueScale)) : null;
  const labelAt = ruler && view ? mapToScreen(view, ruler.b) : null;

  return (
    <div className="map-editor" ref={wrapRef} data-testid="map-editor">
      <canvas
        ref={canvasRef}
        width={Math.round(size.w * size.dpr)}
        height={Math.round(size.h * size.dpr)}
        style={{ width: size.w, height: size.h, cursor: tool === 'select' ? 'default' : 'crosshair', touchAction: 'none' }}
        onPointerDown={onDown}
        onPointerMove={onMove}
        onPointerUp={onUp}
        onPointerLeave={() => setHover(null)}
        onWheel={onWheel}
        onContextMenu={(e) => e.preventDefault()}
        data-testid="editor-canvas"
      />
      {rulerText && labelAt && <div className="ruler-label" style={{ left: labelAt.x + 12, top: labelAt.y + 12 }} data-testid="ruler">{rulerText}</div>}
      <div className="editor-zoom">
        <button onClick={() => view && setView(zoomAt(view, { x: size.w / 2, y: size.h / 2 }, 1.25))}>+</button>
        <button onClick={() => view && setView(zoomAt(view, { x: size.w / 2, y: size.h / 2 }, 0.8))}>−</button>
        <button onClick={() => setView(fitView(scene.map_w_px, scene.map_h_px, size.w, size.h))} title="Показать всю карту">⤢</button>
      </div>
    </div>
  );
}
