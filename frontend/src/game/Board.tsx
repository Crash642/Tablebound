/**
 * The play map: one canvas renderer for every role (solo PC, GM, table display, phone). It draws only
 * what the view it is given contains — explored cells, visible objects and tokens, the legal move cells
 * of the viewer's hero — so a screen can never show more than its role received.
 *
 * Input: click/tap a cell (onCell), wheel/pinch zoom, drag pan, keyboard cursor (arrows + Enter/Space,
 * +/- zoom, 0 fit). Media: the scene image is drawn when the asset endpoint serves it; otherwise a
 * plain grid. Objects/tokens are letters and shapes per kind — placeholders, never fake art.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useT } from '../i18n';
import { mediaObjectUrl } from './api';
import type { CharView, GameView, ObjView } from './types';

export interface Highlight { x: number; y: number; until: number }

export interface BoardProps {
  view: GameView;
  /** cells the viewer may move to (hero_view.legal_moves) */
  legal?: [number, number][];
  selected?: { x: number; y: number } | null;
  highlight?: Highlight | null;
  /** public = unexplored cells fully hidden (table/projector); otherwise dimmed */
  publicMode?: boolean;
  activeId?: string | null;
  meId?: string | null;
  onCell?: (x: number, y: number) => void;
  testId?: string;
  className?: string;
  /** called after every redraw with the canvas (the calibrated projector warps it onto the output) */
  onDrawn?: (c: HTMLCanvasElement) => void;
}

const COLORS = {
  bg: '#14161b', cell: '#2a2f3a', cellLine: '#3b4150', fog: '#07080a', fogDim: 'rgba(7,8,10,0.78)',
  legal: 'rgba(80, 200, 120, 0.33)', legalLine: 'rgba(80, 200, 120, 0.9)', sel: '#f5c542', hl: '#7fd3ff',
  hero: '#3f8cff', me: '#2fd18b', enemy: '#e0524b', npc: '#c9a84a', obj: '#a2a9b8', loose: '#d9b36c', dead: '#555',
};

const SUBTYPE_GLYPH: Record<string, string> = {
  door: 'D', container: 'C', trap: 'T', mechanism: 'M', transition: '⇄', obstacle: '#', story_object: '!', environment: '~', key: 'K',
};

function objGlyph(o: ObjView): string {
  if (o.kind === 'loose') return '•';
  return SUBTYPE_GLYPH[o.subtype ?? ''] ?? '?';
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] ?? '?') + (parts[1]?.[0] ?? '')).toUpperCase();
}

const imgCache = new Map<string, Promise<HTMLImageElement | null>>();
/** Map image: a media-pack id (`/api/v2/media/{id}`, with the device token on a phone); a legacy
 * content-addressed upload (64 hex) still comes from `/api/assets/{sha}`. Missing → no image, grid only. */
function loadAsset(id: string): Promise<HTMLImageElement | null> {
  let p = imgCache.get(id);
  if (!p) {
    const src = /^[0-9a-f]{64}$/.test(id) ? Promise.resolve(`/api/assets/${id}`) : mediaObjectUrl(id);
    p = src.then((url) => url ? new Promise<HTMLImageElement | null>((resolve) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => resolve(null);
      img.src = url;
    }) : null);
    imgCache.set(id, p);
  }
  return p;
}

export function cellAt(view: GameView, x: number, y: number): { chars: CharView[]; objs: ObjView[] } {
  const all = [...view.heroes, ...view.enemies, ...view.npcs];
  return {
    chars: all.filter((c) => c.pos.x === x && c.pos.y === y && c.pos.scene === view.scene?.id),
    objs: view.objects.filter((o) => o.x === x && o.y === y),
  };
}

export function Board({ view, legal, selected, highlight, publicMode, activeId, meId, onCell, testId = 'board', className, onDrawn }: BoardProps) {
  const t = useT();
  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState({ w: 300, h: 200 });
  const [cam, setCam] = useState<{ z: number; x: number; y: number } | null>(null); // null = fit
  const [cursor, setCursor] = useState<{ x: number; y: number } | null>(null);
  const [img, setImg] = useState<HTMLImageElement | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const grid = view.scene?.grid ?? null;
  const cols = grid?.cols ?? 0, rows = grid?.rows ?? 0;
  const CELL = 48;
  const onDrawnRef = useRef(onDrawn);
  useEffect(() => {
    onDrawnRef.current = onDrawn;
  });

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setSize({ w: Math.max(50, el.clientWidth), h: Math.max(50, el.clientHeight) }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    let live = true;
    setImg(null);
    if (view.scene?.image) void loadAsset(view.scene.image).then((i) => live && setImg(i));
    return () => {
      live = false;
    };
  }, [view.scene?.image]);

  useEffect(() => {
    setCam(null);
  }, [view.scene?.id]);

  // highlight fade animation
  useEffect(() => {
    if (!highlight || highlight.until <= Date.now()) return;
    const id = window.setInterval(() => {
      setNow(Date.now());
      if (Date.now() > highlight.until) window.clearInterval(id);
    }, 100);
    return () => window.clearInterval(id);
  }, [highlight]);

  const fit = useMemo(() => {
    if (!cols || !rows) return { z: 1, x: 0, y: 0 };
    const z = Math.min((size.w - 16) / (cols * CELL), (size.h - 16) / (rows * CELL));
    return { z, x: (size.w - cols * CELL * z) / 2, y: (size.h - rows * CELL * z) / 2 };
  }, [cols, rows, size]);
  const view2 = cam ?? fit;

  const legalSet = useMemo(() => new Set((legal ?? []).map(([x, y]) => `${x},${y}`)), [legal]);
  const explored = useCallback((x: number, y: number) => {
    const e = view.scene?.explored;
    if (!e || e.length === 0) return true;
    return e[y]?.[x] === '1';
  }, [view.scene?.explored]);

  // ---- draw
  useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    c.width = Math.round(size.w * dpr);
    c.height = Math.round(size.h * dpr);
    const g = c.getContext('2d');
    if (!g) return;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.fillStyle = COLORS.bg;
    g.fillRect(0, 0, size.w, size.h);
    if (!grid) return;
    g.save();
    g.translate(view2.x, view2.y);
    g.scale(view2.z, view2.z);
    // background
    if (img && grid.cell_px > 0) {
      const s = CELL / grid.cell_px;
      g.drawImage(img, -(grid.origin_x_px ?? 0) * s, -(grid.origin_y_px ?? 0) * s, img.width * s, img.height * s);
    } else {
      g.fillStyle = COLORS.cell;
      g.fillRect(0, 0, cols * CELL, rows * CELL);
    }
    g.strokeStyle = COLORS.cellLine;
    g.lineWidth = 1 / view2.z;
    for (let x = 0; x <= cols; x++) {
      g.beginPath();
      g.moveTo(x * CELL, 0);
      g.lineTo(x * CELL, rows * CELL);
      g.stroke();
    }
    for (let y = 0; y <= rows; y++) {
      g.beginPath();
      g.moveTo(0, y * CELL);
      g.lineTo(cols * CELL, y * CELL);
      g.stroke();
    }
    // legal moves
    for (const k of legalSet) {
      const [x, y] = k.split(',').map(Number);
      g.fillStyle = COLORS.legal;
      g.fillRect(x * CELL + 1, y * CELL + 1, CELL - 2, CELL - 2);
    }
    // scene exits (view.exits: explored exit cells only; green = the way is open for someone, amber = closed)
    for (const e of view.exits ?? []) {
      if (e.x == null || e.y == null) continue;
      g.strokeStyle = e.condition_met ? '#5fd38d' : '#f0a04b';
      g.lineWidth = 3;
      g.setLineDash([4, 3]);
      g.strokeRect(e.x * CELL + 3, e.y * CELL + 3, CELL - 6, CELL - 6);
      g.setLineDash([]);
      g.beginPath();
      const ax = e.x * CELL + CELL / 2, ay = e.y * CELL + CELL / 2;
      g.moveTo(ax - 9, ay - 8);
      g.lineTo(ax + 7, ay);
      g.lineTo(ax - 9, ay + 8);
      g.stroke();
    }
    // objects
    g.textAlign = 'center';
    g.textBaseline = 'middle';
    for (const o of view.objects) {
      if (o.x == null || o.y == null) continue;
      const cx = o.x * CELL + CELL / 2, cy = o.y * CELL + CELL / 2;
      g.fillStyle = o.kind === 'loose' ? COLORS.loose : COLORS.obj;
      g.globalAlpha = o.hidden ? 0.45 : 1;
      if (o.kind === 'loose') {
        g.beginPath();
        g.arc(cx, cy, CELL * 0.16, 0, Math.PI * 2);
        g.fill();
      } else {
        // D26: an object that blocks its cell fills it; one you can stand on (a lever, a dead campfire) is drawn smaller
        const pad = o.blocks === false ? CELL * 0.22 : 6;
        g.fillRect(o.x * CELL + pad, o.y * CELL + pad, CELL - 2 * pad, CELL - 2 * pad);
        if (o.blocks) {
          g.strokeStyle = '#111';
          g.lineWidth = 2;
          g.strokeRect(o.x * CELL + pad, o.y * CELL + pad, CELL - 2 * pad, CELL - 2 * pad);
        }
        g.fillStyle = '#111';
        g.font = `bold ${CELL * 0.42}px sans-serif`;
        g.fillText(objGlyph(o), cx, cy + 1);
        if (o.state && o.state !== 'default') {
          g.fillStyle = o.state === 'open' ? '#5fd38d' : '#f0a04b';
          g.fillRect(o.x * CELL + CELL - 12, o.y * CELL + 4, 8, 8);
        }
      }
      g.globalAlpha = 1;
    }
    // characters
    const chars = [...view.npcs, ...view.enemies, ...view.heroes].filter((ch) => ch.pos.scene === view.scene?.id);
    for (const ch of chars) {
      if (ch.pos.x == null || ch.pos.y == null) continue;
      const cx = ch.pos.x * CELL + CELL / 2, cy = ch.pos.y * CELL + CELL / 2;
      const col = !ch.alive ? COLORS.dead : ch.id === meId ? COLORS.me : COLORS[ch.side];
      g.globalAlpha = ch.hidden ? 0.5 : 1;
      g.fillStyle = col;
      g.beginPath();
      if (ch.side === 'enemy') {
        g.moveTo(cx, cy - CELL * 0.38);
        g.lineTo(cx + CELL * 0.36, cy + CELL * 0.3);
        g.lineTo(cx - CELL * 0.36, cy + CELL * 0.3);
        g.closePath();
      } else {
        g.arc(cx, cy, CELL * 0.36, 0, Math.PI * 2);
      }
      g.fill();
      // hp arc
      if (ch.max_hp > 0 && ch.alive) {
        g.strokeStyle = '#fff';
        g.lineWidth = 3;
        g.beginPath();
        g.arc(cx, cy, CELL * 0.43, -Math.PI / 2, -Math.PI / 2 + (Math.PI * 2 * Math.max(0, ch.hp)) / ch.max_hp);
        g.stroke();
      }
      if (ch.id === activeId) {
        g.strokeStyle = COLORS.sel;
        g.lineWidth = 3;
        g.strokeRect(ch.pos.x * CELL + 2, ch.pos.y * CELL + 2, CELL - 4, CELL - 4);
      }
      g.fillStyle = '#fff';
      g.font = `bold ${CELL * 0.3}px sans-serif`;
      g.fillText(ch.alive ? initials(ch.name) : '✝', cx, cy + 2);
      g.globalAlpha = 1;
    }
    // fog
    for (let y = 0; y < rows; y++) {
      for (let x = 0; x < cols; x++) {
        if (!explored(x, y)) {
          g.fillStyle = publicMode ? COLORS.fog : COLORS.fogDim;
          g.fillRect(x * CELL, y * CELL, CELL, CELL);
        }
      }
    }
    // highlight of the accepted destination (table display)
    if (highlight && highlight.until > now) {
      const a = Math.min(1, (highlight.until - now) / 800);
      g.strokeStyle = COLORS.hl;
      g.globalAlpha = 0.4 + 0.6 * a;
      g.lineWidth = 6;
      g.strokeRect(highlight.x * CELL + 3, highlight.y * CELL + 3, CELL - 6, CELL - 6);
      g.fillStyle = 'rgba(127,211,255,0.25)';
      g.fillRect(highlight.x * CELL, highlight.y * CELL, CELL, CELL);
      g.globalAlpha = 1;
    }
    if (selected) {
      g.strokeStyle = COLORS.sel;
      g.lineWidth = 3;
      g.setLineDash([6, 4]);
      g.strokeRect(selected.x * CELL + 1.5, selected.y * CELL + 1.5, CELL - 3, CELL - 3);
      g.setLineDash([]);
    }
    if (cursor) {
      g.strokeStyle = '#fff';
      g.lineWidth = 2;
      g.strokeRect(cursor.x * CELL + 4, cursor.y * CELL + 4, CELL - 8, CELL - 8);
    }
    g.restore();
    onDrawnRef.current?.(c);
  }, [size, view, view2, grid, cols, rows, img, legalSet, explored, publicMode, activeId, meId, highlight, now, selected, cursor]);

  // ---- input
  const toCell = (clientX: number, clientY: number) => {
    const r = canvas.current!.getBoundingClientRect();
    const x = Math.floor((clientX - r.left - view2.x) / (CELL * view2.z));
    const y = Math.floor((clientY - r.top - view2.y) / (CELL * view2.z));
    return x >= 0 && y >= 0 && x < cols && y < rows ? { x, y } : null;
  };
  const drag = useRef<{ id: number; sx: number; sy: number; cx: number; cy: number; moved: boolean } | null>(null);
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const pinch = useRef<{ d: number; z: number; cx: number; cy: number; vx: number; vy: number } | null>(null);

  const zoomAt = (factor: number, px: number, py: number) => {
    const v = cam ?? fit;
    const z = Math.min(8, Math.max(0.1, v.z * factor));
    setCam({ z, x: px - ((px - v.x) * z) / v.z, y: py - ((py - v.y) * z) / v.z });
  };

  const onPointerDown = (e: React.PointerEvent) => {
    (e.target as Element).setPointerCapture?.(e.pointerId);
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pointers.current.size === 2) {
      const [a, b] = [...pointers.current.values()];
      const r = canvas.current!.getBoundingClientRect();
      pinch.current = { d: Math.hypot(a.x - b.x, a.y - b.y), z: view2.z, cx: (a.x + b.x) / 2 - r.left, cy: (a.y + b.y) / 2 - r.top, vx: view2.x, vy: view2.y };
      drag.current = null;
      return;
    }
    drag.current = { id: e.pointerId, sx: e.clientX, sy: e.clientY, cx: view2.x, cy: view2.y, moved: false };
  };
  const onPointerMove = (e: React.PointerEvent) => {
    if (pointers.current.has(e.pointerId)) pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pinch.current && pointers.current.size === 2) {
      const [a, b] = [...pointers.current.values()];
      const p = pinch.current;
      const z = Math.min(8, Math.max(0.1, (p.z * Math.hypot(a.x - b.x, a.y - b.y)) / Math.max(1, p.d)));
      setCam({ z, x: p.cx - ((p.cx - p.vx) * z) / p.z, y: p.cy - ((p.cy - p.vy) * z) / p.z });
      return;
    }
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    const dx = e.clientX - d.sx, dy = e.clientY - d.sy;
    if (!d.moved && Math.hypot(dx, dy) < 8) return;
    d.moved = true;
    setCam({ z: view2.z, x: d.cx + dx, y: d.cy + dy });
  };
  const onPointerUp = (e: React.PointerEvent) => {
    pointers.current.delete(e.pointerId);
    if (pointers.current.size < 2) pinch.current = null;
    const d = drag.current;
    drag.current = null;
    if (!d || d.id !== e.pointerId || d.moved) return;
    const cell = toCell(e.clientX, e.clientY);
    if (cell) {
      setCursor(null);
      onCell?.(cell.x, cell.y);
    }
  };
  const onWheel = (e: React.WheelEvent) => {
    const r = canvas.current!.getBoundingClientRect();
    zoomAt(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left, e.clientY - r.top);
  };
  const onKey = (e: React.KeyboardEvent) => {
    if (!cols) return;
    const c = cursor ?? selected ?? { x: 0, y: 0 };
    const move: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    if (move[e.key]) {
      e.preventDefault();
      const [dx, dy] = move[e.key];
      setCursor({ x: Math.min(cols - 1, Math.max(0, c.x + dx)), y: Math.min(rows - 1, Math.max(0, c.y + dy)) });
    } else if ((e.key === 'Enter' || e.key === ' ') && cursor) {
      e.preventDefault();
      onCell?.(cursor.x, cursor.y);
    } else if (e.key === '+' || e.key === '=') zoomAt(1.2, size.w / 2, size.h / 2);
    else if (e.key === '-') zoomAt(1 / 1.2, size.w / 2, size.h / 2);
    else if (e.key === '0') setCam(null);
  };

  if (!view.scene) return <div className={`board board-empty ${className ?? ''}`} data-testid={testId}>{t('play.no_scene')}</div>;
  if (!grid) {
    return (
      <div className={`board board-nogrid ${className ?? ''}`} data-testid={testId}>
        <h3>{view.scene.name}</h3>
        <p className="muted">{t('play.no_grid')}</p>
      </div>
    );
  }
  return (
    <div ref={wrap} className={`board ${className ?? ''}`} data-testid={testId} data-cols={cols} data-rows={rows}
      data-z={view2.z} data-ox={view2.x} data-oy={view2.y}>
      <canvas
        ref={canvas}
        style={{ width: size.w, height: size.h, touchAction: 'none', display: 'block' }}
        tabIndex={0}
        role="application"
        aria-label={t('play.map_aria', { name: view.scene.name })}
        data-testid={`${testId}-canvas`}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onWheel={onWheel}
        onKeyDown={onKey}
      />
      {!publicMode && (
        <div className="board-zoom">
          <button type="button" onClick={() => zoomAt(1.25, size.w / 2, size.h / 2)} aria-label={t('play.zoom_in')}>+</button>
          <button type="button" onClick={() => zoomAt(0.8, size.w / 2, size.h / 2)} aria-label={t('play.zoom_out')}>−</button>
          <button type="button" onClick={() => setCam(null)} aria-label={t('play.zoom_fit')}>⤢</button>
        </div>
      )}
    </div>
  );
}

/** Pixel position of the centre of a cell inside the board element (used by e2e via data-* attrs too). */
export function cellCenter(el: HTMLElement, x: number, y: number): { x: number; y: number } {
  const z = Number(el.dataset.z), ox = Number(el.dataset.ox), oy = Number(el.dataset.oy);
  return { x: ox + (x + 0.5) * 48 * z, y: oy + (y + 0.5) * 48 * z };
}
