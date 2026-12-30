/**
 * The play map: one canvas renderer for every role (solo PC, GM, table display, phone). It draws only
 * what the view it is given contains — explored cells, visible objects and tokens, the legal move cells
 * of the viewer's hero — so a screen can never show more than its role received.
 *
 * Input: click/tap a cell (onCell), wheel/pinch zoom, drag pan, keyboard cursor (arrows + Enter/Space,
 * +/- zoom, 0 fit). Media: the scene image is drawn when the asset endpoint serves it; otherwise a
 * plain grid. Objects/tokens are letters and shapes per kind — placeholders, never fake art.
 */
import { AtmosphereLayer } from './Atmosphere';
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { BoardFx } from './BoardFx';
import { useT } from '../i18n';
import { mediaObjectUrl } from './api';
import { drawHero } from './heroDraw';
import { heroLook, heroSpan, looksVersion, subscribeLooks } from './heroLook';
import { charGlyph, drawIcon, heroColor, objectIcon } from './icons';
import { terrainImage } from './mapArt';
import type { Covers, Rect, SceneHost } from './scene/host';
import { aimed, crowded } from './scene/spots';
import type { CharView, GameView, ObjView, LogEntry } from './types';

/** to/from/place: physical figures (D2); damage/heal/magic: a confirmed event on that cell (D2-08) */
/** `hero`: whose figure the mark is for (a new move of that hero replaces all its older marks — U12) */
export interface Highlight { x: number; y: number; until: number; kind?: 'to' | 'from' | 'place' | 'damage' | 'heal' | 'magic' | 'aim' | 'aimfar'; hero?: string }

export interface BoardProps {
  view: GameView;
  /** cells the viewer may move to (hero_view.legal_moves) */
  legal?: [number, number][];
  selected?: { x: number; y: number } | null;
  highlight?: Highlight | null;
  /** D2: several temporary cell highlights (physical figures: start/destination, placement) */
  highlights?: Highlight[];
  /** public = the shared field (table/projector/solo PC left side): unexplored cells fully hidden, no zoom/pan,
   * no active-turn mark, no selection; otherwise the personal map (zoom, legal cells); unexplored cells are closed on both */
  publicMode?: boolean;
  /** D3: the GM's own map — hidden areas show under a translucent veil ('veil') or without fog marks at all ('none');
   * only this screen draws them, the public and hero views still draw closed fog */
  gmFog?: 'veil' | 'none';
  /** D3: the GM's «Имена» switch — every figure's name under its token (never on the shared field) */
  names?: boolean;
  /** D2: physical figures stand on the table — the shared field does not draw the heroes again */
  hideHeroes?: boolean;
  /** D2-08: a big event covers the table and the owner chose to let the grid step aside meanwhile */
  gridHidden?: boolean;
  /** D2: personal map — frame these cells (the hero and every legal destination) instead of the whole location */
  focus?: [number, number][];
  activeId?: string | null;
  meId?: string | null;
  onCell?: (x: number, y: number) => void;
  testId?: string;
  className?: string;
  /** U7: rows of the personal map kept free at its top (the combat strip lies there), px */
  gutterTop?: number;
  /** called after every redraw with the canvas (the calibrated projector warps it onto the output) */
  onDrawn?: (c: HTMLCanvasElement) => void;
  /** B4: the moving pictures of this screen. With them the map is painted as three sheets (the map, what stands on it, the
   * fog with the grid and the marks) and laid together with the layers on the page's clock; without them all as before */
  scene?: SceneHost | null;
  /** B5.2: the log of this screen: what a blow or a spell looks like is read from it (strikes.ts); none = the numbers alone */
  logs?: LogEntry[];
}

/** B4: the largest picture of a map a layer is asked for, px (a personal map is zoomed, its picture is not made anew). */
const MAX_SURFACE = 4096, PERSONAL_SURFACE = 2048;
const NO_COVERS: Covers = { map: false, figures: [] };
const noCovers = () => NO_COVERS, noSubscribe = () => () => undefined;

// U16: the personal map tells unexplored (fog: cool slate with faint dots) from a known wall (warm hatching); the
// shared field keeps its closed black fog and never marks walls
const PERSONAL_FOG = '#111a26';
const WALL_HATCH = 'rgba(214, 160, 96, 0.55)';
const WALL_TINT = 'rgba(70, 44, 20, 0.45)';

const COLORS = {
  bg: '#14161b', cell: '#2a2f3a', cellLine: '#3b4150', fog: '#07080a',
  legal: 'rgba(120, 205, 255, 0.24)', legalLine: 'rgba(170, 228, 255, 0.8)', sel: '#f5c542', hl: '#7fd3ff',
  enemy: '#d8443c', npc: '#c9a84a', dead: '#555',
};

const FX = {
  damage: { fill: 'rgba(224,82,75,0.42)', line: '#ff6a5f' },
  heal: { fill: 'rgba(80,200,120,0.38)', line: '#5ee08f' },
  magic: { fill: 'rgba(160,110,255,0.36)', line: '#b68cff' },
} as const;

function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] ?? '?') + (parts[1]?.[0] ?? '')).toUpperCase();
}

const imgCache = new Map<string, Promise<HTMLImageElement | null>>();
/** Map image: a media-pack id (`/api/v2/media/{id}`) or a content-addressed upload (64 hex, `/api/assets/{sha}`),
 * both through mediaObjectUrl (the device token on a phone). Missing → no image, grid only. */
function loadAsset(id: string): Promise<HTMLImageElement | null> {
  let p = imgCache.get(id);
  if (!p) {
    const src = mediaObjectUrl(id);         // with the device token on a phone, for both kinds of id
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

/**
 * Grid strength 10–100 % (Settings → Game): two contours (dark below, light above) so it reads on light art, dark art
 * and the closed fog alike; the strength sets both the opacity and the width (screen pixels). Geometry is unchanged.
 */
export function gridStyle(contrast: number | undefined) {
  const a = Math.max(10, Math.min(100, contrast ?? 75)) / 100;
  return {
    dark: `rgba(8, 12, 14, ${(0.25 + 0.6 * a).toFixed(3)})`, light: `rgba(240, 236, 220, ${(0.12 + 0.6 * a).toFixed(3)})`,
    darkW: 1.6 + 1.6 * a, lightW: 0.6 + 0.8 * a,
  };
}

/** Width kept free on the right of a personal map for the zoom buttons (.board-zoom: 6 px + 34–44 px). */
const ZOOM_GUTTER = 54;
/** Height of the zoom buttons' column from the bottom edge (6 px + 3 × 44 px + gaps), plus a little air. */
const ZOOM_STACK = 150;
/** U7: the personal map's legend has a line of its own under the framed cells: it never lies on a cell one can go to */
const LEGEND_ROW = 28;

export function Board({ view, legal, selected, highlight, highlights, publicMode, gmFog, names, hideHeroes, gridHidden, focus, activeId, meId, onCell, testId = 'board', className, onDrawn, gutterTop = 0, scene = null, logs }: BoardProps) {
  const t = useT();
  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState({ w: 300, h: 200 });
  const [cam, setCam] = useState<{ z: number; x: number; y: number } | null>(null); // null = fit
  // night task §1.2: the fit button switches the personal map between «around my hero» and «the whole location»
  const [wholeIn, setWholeIn] = useState<string | null>(null);   // the scene it was switched on in (a new scene starts around the hero)
  const whole = wholeIn !== null && wholeIn === (view.scene?.id ?? null);
  const [cursor, setCursor] = useState<{ x: number; y: number } | null>(null);
  const spriteIds = Object.values(view.names ?? {}).map((entry) => entry.icon)
    .filter((id) => id?.startsWith('sp.art.')).sort().join('|');
  const [sprites, setSprites] = useState<Record<string, HTMLImageElement | null>>({});
  useEffect(() => {
    if (!spriteIds) return;
    let live = true;
    const ids = spriteIds.split('|');
    void Promise.all(ids.map(loadAsset)).then((images) => {
      if (live) setSprites(Object.fromEntries(ids.map((id, i) => [id, images[i]])));
    });
    return () => { live = false; };
  }, [spriteIds]);
  const [img, setImg] = useState<HTMLImageElement | null>(null);
  const grid = view.scene?.grid ?? null;
  const contrast = Math.max(10, Math.min(100, view.display?.grid_contrast ?? 75));
  const lit = useMemo(() => [...(highlights ?? []), ...(highlight ? [highlight] : [])], [highlights, highlight]);
  const cols = grid?.cols ?? 0, rows = grid?.rows ?? 0;
  const CELL = 48;
  const onDrawnRef = useRef(onDrawn);
  useEffect(() => {
    onDrawnRef.current = onDrawn;
  });

  // observe the canvas wrapper whenever it exists: a first view without a scene/grid renders no wrapper, and the
  // map that appears later must still follow its container (it stayed 300×200 before)
  const hasCanvas = !!(view.scene && grid);
  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setSize({ w: Math.max(50, el.clientWidth), h: Math.max(50, el.clientHeight) }));
    ro.observe(el);
    return () => ro.disconnect();
  }, [hasCanvas]);

  useEffect(() => {
    let live = true;
    setImg(null);
    if (view.scene?.image) void loadAsset(view.scene.image).then((i) => live && setImg(i));
    return () => {
      live = false;
    };
  }, [view.scene?.image]);

  // the personal map follows its hero; a map the player panned or zoomed stays as they left it in the same scene, unless
  // the hero's step or their new turn leaves them outside the frame (U7: then it is framed around the hero again)
  const focusKey = focus && focus.length ? focus.map(([x, y]) => `${x},${y}`).sort().join(';') : '';
  const me = view.heroes.find((h) => h.id === meId)?.pos;
  const was = useRef<{ scene?: string; at: string; turn: boolean }>({ at: '', turn: false });
  useEffect(() => {
    const before = was.current, now = { scene: view.scene?.id, at: `${meId}:${me?.x}:${me?.y}`, turn: (focus?.length ?? 0) > 1 };
    was.current = now;
    setCam((c) => {
      if (!c || before.scene !== now.scene) return null;
      if (before.at === now.at && (before.turn || !now.turn)) return c;
      if (me?.x == null || me.y == null) return null;
      const px = c.x + (me.x + 0.5) * CELL * c.z, py = c.y + (me.y + 0.5) * CELL * c.z;
      return px >= 0 && py >= gutterTop && px <= size.w && py <= size.h ? c : null;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view.scene?.id, focusKey]);

  // the rows the personal map keeps for its own labels
  const labels = !publicMode && !gmFog;
  const top = labels ? gutterTop : 0, room = size.h - top - (labels ? LEGEND_ROW : 0);
  const fit = useMemo(() => {
    if (!cols || !rows) return { z: 1, x: 0, y: 0 };
    if (focus && focus.length && !publicMode && !whole) {
      // the local area: every legal target + the hero, one cell of margin, at least 7×5 cells, never past the map
      let x0 = Math.min(...focus.map((c) => c[0])) - 1, x1 = Math.max(...focus.map((c) => c[0])) + 1;
      let y0 = Math.min(...focus.map((c) => c[1])) - 1, y1 = Math.max(...focus.map((c) => c[1])) + 1;
      const grow = (a: number, b: number, min: number, max: number): [number, number] => {
        while (b - a + 1 < min && (a > 0 || b < max - 1)) {
          if (a > 0) a--;
          if (b - a + 1 < min && b < max - 1) b++;
        }
        return [Math.max(0, a), Math.min(max - 1, b)];
      };
      [x0, x1] = grow(x0, x1, Math.min(cols, 7), cols);
      [y0, y1] = grow(y0, y1, Math.min(rows, 5), rows);
      // the right gutter keeps the zoom buttons off the cells: a target is never hidden under a control
      const W = Math.max(CELL, size.w - ZOOM_GUTTER);
      const z = Math.min((W - 8) / ((x1 - x0 + 1) * CELL), (room - 8) / ((y1 - y0 + 1) * CELL));
      // the spare side of the frame shows more of the real map instead of an empty band (still never past it)
      [x0, x1] = grow(x0, x1, Math.floor((W - 8) / (CELL * z)), cols);
      [y0, y1] = grow(y0, y1, Math.floor((room - 8) / (CELL * z)), rows);
      const w = (x1 - x0 + 1) * CELL, h = (y1 - y0 + 1) * CELL;
      return { z, x: (W - w * z) / 2 - x0 * CELL * z, y: top + (room - h * z) / 2 - y0 * CELL * z };
    }
    const z = Math.min((size.w - 16) / (cols * CELL), (room - 16) / (rows * CELL));
    const w = cols * CELL * z, h = rows * CELL * z;
    if (publicMode) return { z, x: (size.w - w) / 2, y: (size.h - h) / 2 };
    // the whole location on a personal map: the zoom buttons must not cover its cells (an exit sits in a corner).
    // A wide map leaves room below it — lift the map above the buttons; otherwise keep the right gutter free.
    if (size.h - top - h - 8 >= ZOOM_STACK) return { z, x: (size.w - w) / 2, y: Math.max(top, Math.min(top + (room - h) / 2, size.h - ZOOM_STACK - h)) };
    const W = Math.max(CELL, size.w - ZOOM_GUTTER);
    const zg = Math.min((W - 16) / (cols * CELL), (room - 16) / (rows * CELL));
    return { z: zg, x: (W - cols * CELL * zg) / 2, y: top + (room - rows * CELL * zg) / 2 };
    // focusKey stands for `focus`
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cols, rows, size, focusKey, publicMode, whole, top, room]);
  // D2: the shared field is always the whole location, fitted with its proportions — no zoom/pan during play
  const view2 = publicMode ? fit : cam ?? fit;

  const legalSet = useMemo(() => new Set((legal ?? []).map(([x, y]) => `${x},${y}`)), [legal]);
  const explored = useCallback((x: number, y: number) => {
    const e = view.scene?.explored;
    if (!e || e.length === 0) return true;
    return e[y]?.[x] === '1';
  }, [view.scene?.explored]);

  // ---- draw
  const covers = useSyncExternalStore(scene?.subscribe ?? noSubscribe, scene?.covers ?? noCovers);
  const looks = useSyncExternalStore(subscribeLooks, looksVersion);     // a hero's picture came (or did not)
  const under = useRef<unknown>(null);
  const sheets = useRef<{ list: HTMLCanvasElement[]; cols: number; map: Rect } | null>(null);
  useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    const list = scene ? sheets.current?.list ?? [0, 1, 2].map(() => document.createElement('canvas')) : [c];
    const sheet = (n: number) => {
      list[n].width = Math.round(size.w * dpr);
      list[n].height = Math.round(size.h * dpr);
      const on = list[n].getContext('2d');
      on?.setTransform(dpr, 0, 0, dpr, 0, 0);
      return on;
    };
    let g = sheet(0)!;
    if (!g) return;
    /** B4: what follows lies on the next sheet; without B4 there is only one */
    const next = (n: number) => {
      if (!scene) return;
      g.restore();
      g = sheet(n)!;
      g.save();
      g.translate(view2.x, view2.y);
      g.scale(view2.z, view2.z);
    };
    g.fillStyle = publicMode ? '#0b0f12' : COLORS.bg;
    g.fillRect(0, 0, size.w, size.h);
    if (!grid) return;
    g.save();
    g.translate(view2.x, view2.y);
    g.scale(view2.z, view2.z);
    // background
    if (covers.map || covers.wait) {
      g.fillStyle = COLORS.bg;               // a layer paints the map itself, or is about to
      g.fillRect(0, 0, cols * CELL, rows * CELL);
    } else if (img && grid.cell_px > 0) {
      const s = CELL / grid.cell_px;
      g.drawImage(img, -(grid.origin_x_px ?? 0) * s, -(grid.origin_y_px ?? 0) * s, img.width * s, img.height * s);
    } else if (view.scene?.terrain) {
      // night task §3: no author art -> the map painted from its own geometry (cached; ~96 px per cell, capped)
      const px = Math.max(32, Math.min(96, Math.floor(Math.sqrt(6e6 / (cols * rows)))));
      g.imageSmoothingEnabled = true;
      g.drawImage(terrainImage(view.scene.map, view.scene.terrain, cols, rows, px), 0, 0, cols * CELL, rows * CELL);
    } else {
      g.fillStyle = COLORS.cell;
      g.fillRect(0, 0, cols * CELL, rows * CELL);
    }
    // D2 grid: always on, two contours at the chosen contrast; geometry (cells, origin, calibration) unchanged.
    // Drawn AFTER the fog (below): the closed fog hides the map and everything on it, the grid stays readable on top.
    const gs = gridStyle(contrast);
    const line = (w: number, color: string) => {
      g.strokeStyle = color;
      g.lineWidth = w / view2.z;
      g.beginPath();
      for (let x = 0; x <= cols; x++) {
        g.moveTo(x * CELL, 0);
        g.lineTo(x * CELL, rows * CELL);
      }
      for (let y = 0; y <= rows; y++) {
        g.moveTo(0, y * CELL);
        g.lineTo(cols * CELL, y * CELL);
      }
      g.stroke();
    };
    next(1);
    // legal moves
    for (const k of legalSet) {
      const [x, y] = k.split(',').map(Number);
      g.fillStyle = COLORS.legal;
      g.fillRect(x * CELL + 1, y * CELL + 1, CELL - 2, CELL - 2);
      g.strokeStyle = COLORS.legalLine;
      g.lineWidth = 1.5;
      g.strokeRect(x * CELL + 3, y * CELL + 3, CELL - 6, CELL - 6);
    }
    // scene exits (view.exits: explored exit cells only; green = the way is open for someone, amber = closed)
    for (const e of view.exits ?? []) {
      if (e.x == null || e.y == null) continue;
      g.strokeStyle = e.condition_met ? '#5fd38d' : '#f0a04b';
      g.lineWidth = 3;
      if (crowded(covers.spots, e.x, e.y)) {          // somebody of the scene is drawn there: the sign leaves the face free
        const [l, t, r, b] = [e.x * CELL + 3, e.y * CELL + 3, (e.x + 1) * CELL - 3, (e.y + 1) * CELL - 3];
        g.beginPath();
        for (const [x, y, u, v] of [[l, t, 1, 1], [r, t, -1, 1], [l, b, 1, -1], [r, b, -1, -1]]) { g.moveTo(x + 10 * u, y); g.lineTo(x, y); g.lineTo(x, y + 10 * v); }
        g.moveTo(r - 13, b - 17);
        g.lineTo(r - 5, b - 11.5);
        g.lineTo(r - 13, b - 6);
        g.stroke();
        continue;
      }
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
    // objects: the game's own pictograms by kind and state (chest ≠ crate, an open door looks open)
    for (const o of view.objects) {
      if (o.x == null || o.y == null || covers.wait || covers.things?.includes(o.id)) continue;
      const cx = o.x * CELL + CELL / 2, cy = o.y * CELL + CELL / 2;
      const { icon, tint } = objectIcon(o);
      g.globalAlpha = o.hidden ? 0.45 : o.looted ? 0.7 : 1;
      // D26: an object that blocks its cell fills it; one you can stand on (a lever, a dead campfire) is drawn smaller
      const size = o.kind === 'loose' ? CELL * 0.5 : o.blocks === false ? CELL * 0.66 : CELL * 0.9;
      if (o.kind !== 'loose') {
        g.fillStyle = 'rgba(0,0,0,.28)';             // a contact shadow so the object sits on any ground
        g.beginPath();
        g.ellipse(cx + CELL * 0.04, cy + CELL * 0.08, size * 0.42, size * 0.3, 0, 0, Math.PI * 2);
        g.fill();
      }
      drawIcon(g, icon, cx, cy, size, { tint });
      if (o.state === 'locked') drawIcon(g, 'padlock', o.x * CELL + CELL * 0.8, o.y * CELL + CELL * 0.2, CELL * 0.36);
      g.globalAlpha = 1;
    }
    // characters (D2: physical heroes are on the table, the shared field does not draw them again).
    // Shape by side (hero circle, enemy shield, NPC rounded square), a colour per hero, a class / family glyph inside.
    const chars = [...(covers.wait ? [] : [...view.npcs, ...view.enemies]), ...(hideHeroes ? [] : view.heroes)].filter((ch) => ch.pos.scene === view.scene?.id && !covers.figures.includes(ch.id));
    const tokenPath = (side: string, cx: number, cy: number, r: number) => {
      g.beginPath();
      if (side === 'enemy') {
        g.moveTo(cx, cy - r);
        g.lineTo(cx + r * 0.92, cy - r * 0.55);
        g.lineTo(cx + r * 0.8, cy + r * 0.35);
        g.lineTo(cx, cy + r);
        g.lineTo(cx - r * 0.8, cy + r * 0.35);
        g.lineTo(cx - r * 0.92, cy - r * 0.55);
        g.closePath();
      } else if (side === 'npc') {
        g.roundRect(cx - r * 0.86, cy - r * 0.86, r * 1.72, r * 1.72, r * 0.35);
      } else {
        g.arc(cx, cy, r, 0, Math.PI * 2);
      }
    };
    for (const ch of chars) {
      if (ch.pos.x == null || ch.pos.y == null) continue;
      const cx = ch.pos.x * CELL + CELL / 2, cy = ch.pos.y * CELL + CELL / 2;
      const look = ch.side === 'hero' ? heroLook(ch, view.scene?.map) : null;
      if (look && look.state !== 'none') {
        g.save();
        g.globalAlpha = ch.hidden ? 0.5 : 1;
        drawHero(g, {
          x: cx, y: cy, cell: CELL, px: g.getTransform().a, look, span: heroSpan(view.scene?.map), index: view.heroes.findIndex((h) => h.id === ch.id),
          hp: ch.hp, max: ch.max_hp, alive: ch.alive, own: ch.id === meId && !publicMode, glyph: charGlyph(ch),
        });
        g.restore();
        if (ch.id === activeId && !publicMode) {
          g.strokeStyle = COLORS.sel;
          g.lineWidth = 3;
          g.strokeRect(ch.pos.x * CELL + 2, ch.pos.y * CELL + 2, CELL - 4, CELL - 4);
        }
        continue;
      }
      const col = !ch.alive ? COLORS.dead : ch.side === 'hero' ? heroColor(view.heroes.findIndex((h) => h.id === ch.id)) : COLORS[ch.side];
      // playtest: the fallen lie there small and faded with a skull — never mistaken for someone still standing
      const k = ch.alive ? 1 : 0.68;
      g.globalAlpha = ch.hidden ? 0.5 : ch.alive ? 1 : 0.6;
      // a constant dark outline so a token reads on any map art (not a turn marker)
      g.fillStyle = 'rgba(6, 10, 14, .8)';
      tokenPath(ch.side, cx, cy, CELL * 0.43 * k);
      g.fill();
      g.fillStyle = col;
      tokenPath(ch.side, cx, cy, CELL * 0.37 * k);
      g.fill();
      // the own hero on a personal map: a gold ring (the shared field never marks anyone)
      if (ch.id === meId && !publicMode) {
        g.strokeStyle = COLORS.sel;
        g.lineWidth = 2.5;
        tokenPath(ch.side, cx, cy, CELL * 0.47);
        g.stroke();
      }
      // hp arc
      if (ch.max_hp > 0 && ch.alive) {
        g.strokeStyle = '#fff';
        g.lineWidth = 3;
        g.beginPath();
        g.arc(cx, cy, CELL * 0.43, -Math.PI / 2, -Math.PI / 2 + (Math.PI * 2 * Math.max(0, ch.hp)) / ch.max_hp);
        g.stroke();
      }
      if (ch.id === activeId && !publicMode) {
        g.strokeStyle = COLORS.sel;
        g.lineWidth = 3;
        g.strokeRect(ch.pos.x * CELL + 2, ch.pos.y * CELL + 2, CELL - 4, CELL - 4);
      }
      const glyph = ch.alive ? charGlyph(ch) : 'skull';
      const sprite = ch.alive && sprites[view.names?.[ch.ref]?.icon ?? ''];
      if (sprite) {
        g.drawImage(sprite, cx - CELL * .42, cy - CELL * .46, CELL * .84, CELL * .84);
      } else if (glyph) {
        drawIcon(g, glyph, cx, cy + (ch.side === 'enemy' ? -CELL * 0.02 : 0), CELL * 0.42 * k, { cc: '#fff', bg: col });
      } else {
        g.fillStyle = '#fff';
        g.font = `bold ${CELL * 0.3}px sans-serif`;
        g.textAlign = 'center';
        g.textBaseline = 'middle';
        g.fillText(initials(ch.name), cx, cy + 2);
      }
      g.globalAlpha = 1;
    }
    next(2);
    // fog: one path filled once — no anti-aliasing seams that would leak the grid/art of hidden cells
    g.beginPath();
    let fogged = false;
    for (let y = 0; y < rows; y++) {
      for (let x = 0; x < cols; x++) {
        if (!explored(x, y)) {
          g.rect(x * CELL, y * CELL, CELL, CELL);
          fogged = true;
        }
      }
    }
    if (fogged && gmFog) {
      if (gmFog === 'veil') {
        g.fillStyle = COLORS.fog;
        g.globalAlpha = 0.5;
        g.fill();
        g.globalAlpha = 1;
      }
    } else if (fogged) {
      // D2: unexplored cells are fully closed on EVERY map (public field and personal map): no art shows through.
      // Night task §3: the edge falls as a soft shade onto the explored side (nothing of the hidden side is drawn).
      g.fillStyle = publicMode ? COLORS.fog : PERSONAL_FOG;
      g.fill();
      if (!publicMode) {
        // U16: faint dots = «not explored yet» (a pattern of the fog itself, nothing of the hidden map)
        g.fillStyle = 'rgba(150, 175, 210, 0.16)';
        for (let y = 0; y < rows; y++) {
          for (let x = 0; x < cols; x++) {
            if (explored(x, y)) continue;
            for (const [px, py] of [[0.3, 0.3], [0.7, 0.55], [0.4, 0.8]] as const) {
              g.beginPath();
              g.arc((x + px) * CELL, (y + py) * CELL, CELL * 0.035, 0, Math.PI * 2);
              g.fill();
            }
          }
        }
      }
      const edge = CELL * 0.22;
      for (let y = 0; y < rows; y++) {
        for (let x = 0; x < cols; x++) {
          if (!explored(x, y)) continue;
          for (const [dx, dy] of [[0, -1], [0, 1], [-1, 0], [1, 0]] as const) {
            const nx = x + dx, ny = y + dy;
            if (nx < 0 || ny < 0 || nx >= cols || ny >= rows || explored(nx, ny)) continue;
            const x0 = dx === 1 ? (x + 1) * CELL : x * CELL, y0 = dy === 1 ? (y + 1) * CELL : y * CELL;
            const gr = dx ? g.createLinearGradient(x0, 0, x0 - dx * edge, 0) : g.createLinearGradient(0, y0, 0, y0 - dy * edge);
            gr.addColorStop(0, 'rgba(7, 8, 10, .55)');
            gr.addColorStop(1, 'rgba(7, 8, 10, 0)');
            g.fillStyle = gr;
            if (dx) g.fillRect(dx === 1 ? x0 - edge : x0, y * CELL, edge, CELL);
            else g.fillRect(x * CELL, dy === 1 ? y0 - edge : y0, CELL, edge);
          }
        }
      }
    }
    // U16: a known wall on the personal map — warm tint + hatching (only explored walls are in the view)
    const walls = view.scene?.terrain?.walls;
    if (!publicMode && walls) {
      g.save();
      for (let y = 0; y < rows; y++) {
        for (let x = 0; x < cols; x++) {
          if (walls[y]?.[x] !== '#' || !explored(x, y)) continue;
          g.fillStyle = WALL_TINT;
          g.fillRect(x * CELL, y * CELL, CELL, CELL);
          g.beginPath();
          g.rect(x * CELL, y * CELL, CELL, CELL);
          g.clip();
          g.strokeStyle = WALL_HATCH;
          g.lineWidth = 2;
          g.beginPath();
          for (let k = -CELL; k < CELL; k += CELL / 4) {
            g.moveTo(x * CELL + k, y * CELL + CELL);
            g.lineTo(x * CELL + k + CELL, y * CELL);
          }
          g.stroke();
          g.restore();
          g.save();
        }
      }
      g.restore();
    }
    if (!gridHidden) {
      line(gs.darkW, gs.dark);
      line(gs.lightW, gs.light);
    }
    // D2: temporary highlights of real cells (physical figure start/destination, placement); removed by their owner's timer
    const now = Date.now();
    for (const h of lit) {
      if (h.until <= now) continue;
      if (h.kind === 'damage' || h.kind === 'heal' || h.kind === 'magic') {
        if (logs && view.scene?.map?.startsWith('sp.')) continue;       // the strike itself, its number and its word tell it: no coloured square over a painted figure
        // D2-08: what really happened on this cell (server-confirmed hit points / a new status)
        const fx = FX[h.kind];
        g.fillStyle = fx.fill;
        g.fillRect(h.x * CELL, h.y * CELL, CELL, CELL);
        g.strokeStyle = fx.line;
        g.lineWidth = 5;
        if (h.kind === 'magic') g.setLineDash([6, 5]);
        g.strokeRect(h.x * CELL + 3, h.y * CELL + 3, CELL - 6, CELL - 6);
        g.setLineDash([]);
        continue;
      }
      if (h.kind === 'aim' || h.kind === 'aimfar') {
        // B5.2: whom the ability in hand reaches: four corners of the cell, whole when it does and thin when it does not
        const far = h.kind === 'aimfar', L = h.x * CELL + 3, T = h.y * CELL + 3, S = CELL - 6, k = CELL * (far ? 0.13 : 0.24);
        g.lineCap = 'round';
        for (const [w, ink] of [[far ? 5 : 8, 'rgba(12,10,6,.72)'], [far ? 2 : 4, far ? 'rgba(222,214,196,.8)' : '#ffd98a']] as const) {
          g.lineWidth = w;
          g.strokeStyle = ink;
          g.beginPath();
          for (const [cx, cy, dx, dy] of [[L, T, 1, 1], [L + S, T, -1, 1], [L + S, T + S, -1, -1], [L, T + S, 1, -1]]) {
            g.moveTo(cx + dx * k, cy);
            g.lineTo(cx, cy);
            g.lineTo(cx, cy + dy * k);
          }
          g.stroke();
        }
        g.lineCap = 'butt';
        continue;
      }
      if (h.kind === 'from') {
        g.strokeStyle = '#f0c27a';
        g.lineWidth = 4;
        g.setLineDash([8, 6]);
        g.strokeRect(h.x * CELL + 4, h.y * CELL + 4, CELL - 8, CELL - 8);
        g.setLineDash([]);
        continue;
      }
      g.fillStyle = 'rgba(127,211,255,0.28)';
      g.fillRect(h.x * CELL, h.y * CELL, CELL, CELL);
      g.strokeStyle = COLORS.hl;
      g.lineWidth = 6;
      g.strokeRect(h.x * CELL + 3, h.y * CELL + 3, CELL - 6, CELL - 6);
    }
    if (names && !publicMode) {
      g.font = `600 ${Math.round(CELL * 0.22)}px sans-serif`;
      g.textAlign = 'center';
      g.textBaseline = 'middle';
      for (const ch of chars) {
        if (ch.pos.x == null || ch.pos.y == null) continue;
        const label = ch.name.length > 16 ? `${ch.name.slice(0, 15)}…` : ch.name;
        const cx = ch.pos.x * CELL + CELL / 2, ly = ch.pos.y * CELL + CELL * 0.98;
        const w = g.measureText(label).width + CELL * 0.18, h = CELL * 0.3;
        g.fillStyle = 'rgba(8, 10, 14, .82)';
        g.beginPath();
        g.roundRect(cx - w / 2, ly - h / 2, w, h, h / 2);
        g.fill();
        g.fillStyle = ch.side === 'enemy' ? '#ffb3ad' : ch.side === 'npc' ? '#f0d890' : '#f4efe4';
        g.fillText(label, cx, ly + 1);
      }
    }
    if (selected && !publicMode) {
      g.strokeStyle = COLORS.sel;
      g.lineWidth = 3;
      g.setLineDash([6, 4]);
      g.strokeRect(selected.x * CELL + 1.5, selected.y * CELL + 1.5, CELL - 3, CELL - 3);
      g.setLineDash([]);
    }
    if (cursor && !publicMode) {
      g.strokeStyle = '#fff';
      g.lineWidth = 2;
      g.strokeRect(cursor.x * CELL + 4, cursor.y * CELL + 4, CELL - 8, CELL - 8);
    }
    g.restore();
    if (!scene) {
      sheets.current = null;
      onDrawnRef.current?.(c);
      return;
    }
    const cell = CELL * view2.z * dpr;
    sheets.current = { list, cols, map: { x: view2.x * dpr, y: view2.y * dpr, w: cols * cell, h: rows * cell } };
    // the public field shows the whole map as it is; a personal map is panned and zoomed, its layers keep one size
    const side = Math.min(publicMode ? cell : CELL * dpr, (publicMode ? MAX_SURFACE : PERSONAL_SURFACE) / Math.max(cols, rows));
    const w = Math.max(1, Math.round(cols * side));
    scene.surface(view.scene!.id, { w, h: Math.max(1, Math.round((rows * w) / cols)), cell: w / cols, px: (dpr * w) / (cols * (publicMode ? cell : CELL * dpr)), cols, rows });
    scene.redraw();
  }, [size, view, view2, grid, cols, rows, img, sprites, legalSet, explored, publicMode, hideHeroes, gridHidden, gmFog, names, activeId, meId, lit, contrast, selected, cursor, scene, covers, looks]);

  // B4: the whole board of one frame, from the map up to the marks; the projector's correction takes this finished picture
  useEffect(() => scene?.mount(() => {
    const c = canvas.current, s = sheets.current, g = c?.getContext('2d');
    if (!c || !s || !g) return;
    const [map, things, over] = s.list;
    const same = c.width === map.width && c.height === map.height && under.current === s;
    if (c.width !== map.width || c.height !== map.height) { c.width = map.width; c.height = map.height; }
    g.setTransform(1, 0, 0, 1, 0, 0);
    // a large picture covers the map: only its next frame is laid, what is round the map has not changed
    if (same && scene.full()) {
      scene.lay('ground', g, s.map, false);
      scene.lay('air', g, s.map, false);
      scene.lay('over', g, s.map);
      if (scene.full()) { onDrawnRef.current?.(c); return; }
    }
    // B5.3: a layer that paints the map itself leaves nothing to be seen of the sheet under it: only what lies round the map is laid
    const l = Math.ceil(s.map.x) + 1, t = Math.ceil(s.map.y) + 1, r = Math.floor(s.map.x + s.map.w) - 1, b = Math.floor(s.map.y + s.map.h) - 1;
    const round = same && scene.covers().map && r > l && b > t ? [[0, 0, c.width, t], [0, b, c.width, c.height - b], [0, t, l, b - t], [r, t, c.width - r, b - t]] : [[0, 0, c.width, c.height]];
    under.current = s;
    for (const [x, y, w, h] of round) if (w > 0 && h > 0) g.drawImage(map, x, y, w, h, x, y, w, h);
    scene.lay('ground', g, s.map);
    const thin = scene.thin(), bare = scene.bare(), cw = s.map.w / s.cols;
    g.save();
    if (thin.length) {
      g.beginPath();
      g.rect(0, 0, c.width, c.height);
      for (const { x, y } of thin) g.rect(s.map.x + x * cw, s.map.y + y * cw, cw, cw);
      g.clip('evenodd');
    }
    g.globalAlpha = bare;
    g.drawImage(things, 0, 0);
    g.restore();
    for (const { x, y, a, see } of thin) {
      const l = Math.max(0, s.map.x + x * cw), t = Math.max(0, s.map.y + y * cw), w = Math.min(cw, c.width - l), h = Math.min(cw, c.height - t);
      if (w <= 0 || h <= 0) continue;
      g.save();
      g.globalAlpha = bare * a;
      if (see) {                              // what he stands before stays open: the cell without a round place of it
        g.beginPath();
        g.rect(l, t, w, h);
        g.clip();
        g.beginPath();
        g.rect(l - cw, t - cw, w + 2 * cw, h + 2 * cw);
        g.arc(s.map.x + (x + see[0]) * cw, s.map.y + (y + see[1]) * cw, see[2] * cw, 0, Math.PI * 2);
        g.clip('evenodd');
      }
      g.drawImage(things, l, t, w, h, l, t, w, h);
      g.restore();
    }
    scene.lay('air', g, s.map);
    g.drawImage(over, 0, 0);
    scene.lay('over', g, s.map);            // a story over the whole field; the page keeps its own things above it
    onDrawnRef.current?.(c);
  }), [scene]);

  // ---- input
  const toCell = (clientX: number, clientY: number) => {
    const r = canvas.current!.getBoundingClientRect();
    const { x, y } = aimed(covers.spots, (clientX - r.left - view2.x) / (CELL * view2.z), (clientY - r.top - view2.y) / (CELL * view2.z), (cx, cy) => {
      const at = cellAt(view, cx, cy);
      return at.chars.length + at.objs.length > 0 || !!view.exits?.some((e) => e.x === cx && e.y === cy);
    });
    return x >= 0 && y >= 0 && x < cols && y < rows ? { x, y } : null;
  };
  // night task §1.3: the cell is taken where the finger came DOWN, with the geometry of that moment — a layout change
  // (a panel opening, the browser toolbar folding) between touch and release can never pick the neighbouring cell
  const drag = useRef<{ id: number; sx: number; sy: number; cx: number; cy: number; moved: boolean; cell: { x: number; y: number } | null } | null>(null);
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
    drag.current = { id: e.pointerId, sx: e.clientX, sy: e.clientY, cx: view2.x, cy: view2.y, moved: false, cell: toCell(e.clientX, e.clientY) };
  };
  const onPointerMove = (e: React.PointerEvent) => {
    if (publicMode) return;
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
    if (!d || d.id !== e.pointerId || d.moved || e.type === 'pointercancel') return;
    const cell = d.cell;
    if (cell) {
      setCursor(null);
      onCell?.(cell.x, cell.y);
    }
  };
  const onWheel = (e: React.WheelEvent) => {
    if (publicMode) return;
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
    } else if (publicMode) return;
    else if (e.key === '+' || e.key === '=') zoomAt(1.2, size.w / 2, size.h / 2);
    else if (e.key === '-') zoomAt(1 / 1.2, size.w / 2, size.h / 2);
    else if (e.key === '0') setCam(null);
  };

  if (!view.scene) return <div className={`board board-empty ${className ?? ''}`} data-testid={testId}>{t('play.no_scene')}</div>;
  if (!grid) {
    return (
      <div className={`board board-nogrid ${className ?? ''}`} data-testid={testId}>
        <h3>{view.scene.name}</h3>
        {!view.outcome && <p className="muted">{t('play.no_grid')}</p>}
      </div>
    );
  }
  return (
    <div ref={wrap} className={`board ${className ?? ''}`} data-testid={testId} data-cols={cols} data-rows={rows}
      data-z={view2.z} data-ox={view2.x} data-oy={view2.y} data-grid-contrast={contrast} data-public={publicMode ? '1' : undefined}
      data-heroes-drawn={hideHeroes ? '0' : '1'} data-looks={view.heroes.map((h) => `${h.id}=${heroLook(h, view.scene?.map).state}`).join(' ')} data-aims={lit.filter((h) => h.kind === 'aim' || h.kind === 'aimfar').map((h) => `${h.hero}=${h.kind}`).join(' ') || undefined} data-whole={whole ? '1' : '0'} data-grid-hidden={gridHidden ? '1' : '0'}>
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
      <BoardFx view={view} logs={onDrawn ? undefined : logs} z={view2.z} ox={view2.x} oy={view2.y} cell={CELL} />
      {/* §8: the scene's light atmosphere; the projector's warped output (onDrawn) keeps the plain field */}
      {!onDrawn && !scene && <AtmosphereLayer kinds={view.scene.ambience ?? []} w={size.w} h={size.h} testId={`${testId}-atmo`} />}
      {!publicMode && !gmFog && (
        <ul className="board-legend" data-testid="board-legend" aria-label={t('play.legend')}>
          {legalSet.size > 0 && <li><span className="lg lg-move" aria-hidden="true" />{t('play.legend_move')}</li>}
          <li><span className="lg lg-fog" aria-hidden="true" />{t('play.legend_fog')}</li>
          <li><span className="lg lg-wall" aria-hidden="true" />{t('play.legend_wall')}</li>
        </ul>
      )}
      {!publicMode && (
        <div className="board-zoom">
          <button type="button" onClick={() => zoomAt(1.25, size.w / 2, size.h / 2)} aria-label={t('play.zoom_in')}>+</button>
          <button type="button" onClick={() => zoomAt(0.8, size.w / 2, size.h / 2)} aria-label={t('play.zoom_out')}>−</button>
          <button type="button" onClick={() => { if (cam) setCam(null); else setWholeIn(whole ? null : view.scene?.id ?? null); }} aria-pressed={whole && !cam}
            aria-label={t(cam ? 'play.zoom_fit' : whole ? 'play.zoom_hero' : 'play.zoom_whole')} title={t(cam ? 'play.zoom_fit' : whole ? 'play.zoom_hero' : 'play.zoom_whole')}
            data-testid="board-fit" data-whole={whole ? '1' : '0'}>{whole && !cam ? '◎' : '⤢'}</button>
        </div>
      )}
    </div>
  );
}
