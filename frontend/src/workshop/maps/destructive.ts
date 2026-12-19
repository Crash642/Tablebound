/**
 * F06: operations of the map editor that can lose author content — the grid turned off, the grid made smaller (by
 * hand or by a new background picture), the generated filling cleared — are computed here as pure functions: what
 * exactly they would take away (so the editor can list it and ask first) and the map after them. Nothing of an
 * author's text is ever dropped: a story point that loses its cells keeps its id, name, text and settings with an
 * empty area («не размещена»). The server accepts that; on a no-grid map an empty area means «when the party enters
 * the scene» (app/game/narrative.py), on a gridded map the editor asks to place it again before saving.
 * The editor keeps an undo stack of whole map snapshots (small) for every such operation.
 */
import type { Cell, Grid, MapDef, MapPoint, MapStoryPoint, Placement, Rect, Region } from '../../api/types';

export interface Impact {
  /** entries / exits that are removed (shrink) or lose their cell (grid off) */
  points: MapPoint[];
  /** objects that are removed (shrink) or lose their cell (grid off) */
  objects: Placement[];
  /** generation / event zones that are removed entirely, or only lose cells */
  regions: { region: Region; removed: boolean }[];
  /** story points that lose their place (their text stays) */
  story: MapStoryPoint[];
  /** blocked cells that fall outside */
  blocked: number;
}

export const emptyImpact = (): Impact => ({ points: [], objects: [], regions: [], story: [], blocked: 0 });

export const isEmpty = (i: Impact): boolean =>
  !i.points.length && !i.objects.length && !i.regions.length && !i.story.length && !i.blocked;

const inside = (cols: number, rows: number, c: Cell) => c.x >= 0 && c.y >= 0 && c.x < cols && c.y < rows;
const rectInside = (cols: number, rows: number, r: Rect) => r.x >= 0 && r.y >= 0 && r.x + r.w <= cols && r.y + r.h <= rows;

/** A rect clipped to the grid (null when nothing of it is left). */
function clip(r: Rect, cols: number, rows: number): Rect | null {
  const x2 = Math.min(r.x + r.w, cols), y2 = Math.min(r.y + r.h, rows);
  const x = Math.max(0, r.x), y = Math.max(0, r.y);
  return x2 > x && y2 > y ? { x, y, w: x2 - x, h: y2 - y } : null;
}

/** What turning the grid off takes away: every cell position, every zone, every story point's place. */
export function gridOffImpact(m: MapDef): Impact {
  if (!m.grid) return emptyImpact();
  return {
    points: (m.points ?? []).filter((p) => p.cell),
    objects: (m.objects ?? []).filter((o) => o.cell),
    regions: (m.regions ?? []).map((region) => ({ region, removed: true })),
    story: (m.story_points ?? []).filter((s) => s.area.length > 0),
    blocked: (m.blocked ?? []).reduce((n, r) => n + [...r].filter((ch) => ch === '#').length, 0),
  };
}

/** The map without a grid. Story points keep their text with an empty area; objects and points keep their ids. */
export function applyGridOff(m: MapDef): MapDef {
  return {
    ...m, grid: null, blocked: [],
    points: (m.points ?? []).map((p) => ({ ...p, cell: null })),
    objects: (m.objects ?? []).map((o) => ({ ...o, cell: null })),
    regions: [],
    story_points: (m.story_points ?? []).map((s) => ({ ...s, area: [] })),
  };
}

/** What a new grid size takes away (nothing when it only grows). */
export function resizeImpact(m: MapDef, cols: number, rows: number): Impact {
  if (!m.grid) return emptyImpact();
  const out = emptyImpact();
  out.points = (m.points ?? []).filter((p) => p.cell && !inside(cols, rows, p.cell));
  out.objects = (m.objects ?? []).filter((o) => o.cell && !inside(cols, rows, o.cell));
  for (const region of m.regions ?? []) {
    if (region.rects.every((r) => rectInside(cols, rows, r))) continue;
    out.regions.push({ region, removed: region.rects.every((r) => !clip(r, cols, rows)) });
  }
  out.story = (m.story_points ?? []).filter((s) => s.area.some((r) => !rectInside(cols, rows, r)));
  (m.blocked ?? []).forEach((row, y) => {
    for (let x = 0; x < row.length; x++) if (row[x] === '#' && !(x < cols && y < rows)) out.blocked++;
  });
  return out;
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

/** The map with another grid: what is outside goes (zones are clipped), a story point outside keeps its text unplaced. */
export function applyGrid(m: MapDef, patch: Partial<Grid>): MapDef {
  const ng = { ...(m.grid as Grid), ...patch };
  const { cols, rows } = ng;
  return {
    ...m, grid: ng, blocked: resizeMask(m.blocked, cols, rows),
    points: (m.points ?? []).filter((p) => !p.cell || inside(cols, rows, p.cell)),
    objects: (m.objects ?? []).filter((o) => !o.cell || inside(cols, rows, o.cell)),
    regions: (m.regions ?? []).map((r) => ({ ...r, rects: r.rects.map((q) => clip(q, cols, rows)).filter((q): q is Rect => !!q) }))
      .filter((r) => r.rects.length > 0),
    story_points: (m.story_points ?? []).map((s) => (s.area.every((q) => rectInside(cols, rows, q)) ? s : { ...s, area: [] })),
  };
}

/** Story points without a place on a gridded map (they would fire on scene entry instead of on their cells). */
export function unplacedStory(m: MapDef): MapStoryPoint[] {
  return m.grid ? (m.story_points ?? []).filter((s) => s.area.length === 0) : [];
}

/** Objects removed by an operation computed elsewhere (e.g. the server's «clear filling»): before minus after, by id. */
export function removedObjects(before: MapDef, after: MapDef): Placement[] {
  const kept = new Set((after.objects ?? []).map((o) => o.id));
  return (before.objects ?? []).filter((o) => !kept.has(o.id));
}

// ---------------------------------------------------------------- undo

export interface UndoEntry<T = MapDef> { label: string; map: T }
export const MAX_UNDO = 50;

/** Remember the state (a map, or a campaign in the scene editor) as it was before `label`. Newest last, at most MAX_UNDO. */
export function pushUndo<T>(stack: UndoEntry<T>[], label: string, map: T): UndoEntry<T>[] {
  return [...stack, { label, map }].slice(-MAX_UNDO);
}

/** The newest snapshot and the rest of the stack (null when there is nothing to undo). */
export function popUndo<T>(stack: UndoEntry<T>[]): { entry: UndoEntry<T>; rest: UndoEntry<T>[] } | null {
  if (!stack.length) return null;
  return { entry: stack[stack.length - 1], rest: stack.slice(0, -1) };
}

/** Ctrl+Z / ⌘Z outside text fields (inside them it stays the browser's own text undo). */
export function isUndoKey(e: KeyboardEvent): boolean {
  if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || e.key.toLowerCase() !== 'z') return false;
  const el = e.target as HTMLElement | null;
  return !(el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || el.isContentEditable));
}

/** Comma-separated tags as typed: trimmed, empty ones dropped, at most 20 (F10: parsed once, not on every key). */
export function parseTags(raw: string): string[] {
  return raw.split(',').map((x) => x.trim()).filter(Boolean).slice(0, 20);
}
