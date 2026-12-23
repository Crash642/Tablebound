import { describe, expect, it } from 'vitest';
import type { MapDef } from '../src/api/types';
import { areaName, areasOf, areaTag, newAreaId, placeTrouble, rectBetween } from '../src/workshop/maps/areas';
import { paintZone } from '../src/workshop/maps/MapEditor';

const map = (over: Partial<MapDef> = {}): MapDef => ({ id: 'm', name: 'm', grid: { cols: 6, rows: 4, cell_px: 64 }, blocked: ['......', '..#...', '......', '......'], points: [], regions: [], objects: [], ...over } as MapDef);
const t = ((k: string, p?: Record<string, unknown>) => (p ? `${k}:${JSON.stringify(p)}` : k)) as never;

describe('areas of a map (W21)', () => {
  it('a map holds any number of event areas; a cell belongs to one of them', () => {
    let m = paintZone(paintZone(map(), { x: 0, y: 0 }, 'area', 'zone-area1'), { x: 1, y: 0 }, 'area', 'zone-area1');
    m = paintZone(paintZone(m, { x: 4, y: 0 }, 'area', 'zone-area2'), { x: 1, y: 0 }, 'area', 'zone-area2');
    expect(areasOf(m).map((r) => [r.id, r.rects])).toEqual([['zone-area1', [{ x: 0, y: 0, w: 1, h: 1 }]], ['zone-area2', [{ x: 1, y: 0, w: 1, h: 1 }, { x: 4, y: 0, w: 1, h: 1 }]]]);
  });

  it('without a chosen area the painting goes on as before: one zone of a kind', () => {
    const m = paintZone(paintZone(map(), { x: 0, y: 0 }, 'chest'), { x: 3, y: 3 }, 'chest');
    expect(m.regions).toHaveLength(1);
    expect(areasOf(m)).toEqual([]);
  });

  it('a new area never takes the code of an erased one in a stored map', () => {
    const m = map({ regions: [{ id: 'zone-area2', purpose: 'area', rects: [{ x: 0, y: 0, w: 1, h: 1 }] }] as never });
    expect(newAreaId(m, false)).toBe('zone-area3');
    expect(newAreaId(map(), true)).toMatch(/^zone-area1-[a-z0-9]+$/);
    expect(newAreaId(map(), true)).toMatch(/^[a-z0-9_.-]{1,64}$/);
  });

  it('a name is made of the code; a code written by hand in a package is shown as it is', () => {
    expect([areaTag('zone-area2-k3f9'), areaTag('crypt')]).toEqual(['2', 'crypt']);
    expect(areaName(t, 'zone-area2-k3f9')).toBe('d4.map.zone.area 2');
    expect(areaName(t, 'crypt')).toContain('crypt');
  });
});

describe('the place of an event (W25)', () => {
  it('is the rectangle between two cells in any direction', () => {
    expect(rectBetween({ x: 4, y: 3 }, { x: 2, y: 1 })).toEqual({ x: 2, y: 1, w: 3, h: 3 });
  });
  it('is questioned past the edge and on walls only', () => {
    expect(placeTrouble(map(), [{ x: 5, y: 0, w: 2, h: 1 }])).toBe('outside');
    expect(placeTrouble(map(), [{ x: 2, y: 1, w: 1, h: 1 }])).toBe('wall');
    expect(placeTrouble(map(), [{ x: 2, y: 1, w: 2, h: 1 }])).toBeNull();
    expect(placeTrouble(map(), [])).toBeNull();
  });
});
