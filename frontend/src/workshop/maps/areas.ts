/**
 * Zones of a map by name (W21). The format gives a zone an id and nothing else, and an action «Open area» keeps that id.
 * An author never has to know it: the name is made of the id («Event area 2») and of the place on the map, so the map,
 * the campaign and the package stay exactly as they were.
 */
import type { Cell, MapDef, Rect, Region } from '../../api/types';
import type { t as T } from '../../i18n';
import { rand } from '../ids';

type Tr = typeof T;
/** `zone-area2` made here, `zone-area2-k3f9` made in a map that is already stored (see `newAreaId`). */
const OWN_ID = /^zone-(chest|enemy|npc|item|area)(\d+)(?:-[a-z0-9]+)?$/;

/** The number drawn on the board; a zone named by hand in a package shows its own code. */
export const areaTag = (id: string) => OWN_ID.exec(id)?.[2] ?? id;

export function areaName(t: Tr, id: string): string {
  const m = OWN_ID.exec(id);
  return m ? `${t(`d4.map.zone.${m[1]}`)} ${m[2]}` : t('d4.area.coded', { id });
}

export const firstCell = (r: Region): Cell => {
  const q = [...r.rects].sort((a, b) => a.y - b.y || a.x - b.x)[0];
  return { x: q.x, y: q.y };
};

export function areaSize(r: Region): number {
  const seen = new Set<string>();
  for (const q of r.rects) for (let y = q.y; y < q.y + q.h; y++) for (let x = q.x; x < q.x + q.w; x++) seen.add(`${x},${y}`);
  return seen.size;
}

/** «6 cells from 3, 2»: tells apart areas of any name. */
export function areaWhere(t: Tr, r: Region): string {
  const c = firstCell(r);
  return t('d4.area.where', { count: areaSize(r), cell: `${c.x + 1}, ${c.y + 1}` });
}

/** The areas an action can open (zones for the random filling have other work). */
export const areasOf = (m: MapDef | undefined | null): Region[] => (m?.regions ?? []).filter((r) => r.purpose === 'area');

/**
 * The id of a new area. In a stored map it carries a random tail: a lever may still remember an area that was erased,
 * and a new area must never take its place in silence.
 */
export function newAreaId(m: MapDef, stored: boolean): string {
  const taken = new Set([...(m.points ?? []), ...(m.regions ?? []), ...(m.objects ?? [])].map((x) => x.id));
  let n = Math.max(0, ...(m.regions ?? []).map((r) => (OWN_ID.exec(r.id)?.[1] === 'area' ? Number(OWN_ID.exec(r.id)![2]) : 0))) + 1;
  for (; ; n++) {
    const id = `zone-area${n}${stored ? `-${rand()}` : ''}`;
    if (!taken.has(id)) return id;
  }
}

/** The rectangle between two cells, in any direction. */
export const rectBetween = (a: Cell, b: Cell): Rect =>
  ({ x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.abs(a.x - b.x) + 1, h: Math.abs(a.y - b.y) + 1 });

/** Why a place cannot work: past the edge of the map, or nothing but cells nobody can enter. */
export function placeTrouble(m: MapDef, rects: Rect[]): 'outside' | 'wall' | null {
  const g = m.grid;
  if (!g || !rects.length) return null;
  if (rects.some((r) => r.x + r.w > g.cols || r.y + r.h > g.rows)) return 'outside';
  const open = rects.some((r) => { for (let y = r.y; y < r.y + r.h; y++) for (let x = r.x; x < r.x + r.w; x++) if (m.blocked?.[y]?.[x] !== '#') return true; return false; });
  return open ? null : 'wall';
}
