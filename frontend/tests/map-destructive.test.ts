import { describe, expect, it } from 'vitest';
import type { MapDef } from '../src/api/types';
import {
  applyGrid, applyGridOff, gridOffImpact, isEmpty, MAX_UNDO, parseTags, popUndo, pushUndo, removedObjects, resizeImpact, unplacedStory,
} from '../src/workshop/maps/destructive';

// F06 (Codex audit adc84fe): grid off → on wiped the story point «(5,5)» with its text, no confirmation; a smaller grid
// silently dropped what was outside. F10: «лес, горы» typed by hand became «лесгоры».
const map = (): MapDef => ({
  id: 'map.t', name: 'T', grid: { cols: 12, rows: 8, cell_px: 64, origin_x_px: 0, origin_y_px: 0 },
  blocked: Array.from({ length: 8 }, (_, y) => (y === 7 ? '...........#' : '............')),
  points: [{ id: 'entry', kind: 'entry', cell: { x: 0, y: 0 } }, { id: 'exit', kind: 'exit', cell: { x: 11, y: 7 } }],
  regions: [{ id: 'zone-chest', purpose: 'placement', rects: [{ x: 8, y: 0, w: 4, h: 2 }] }, { id: 'zone-far', purpose: 'area', rects: [{ x: 10, y: 6, w: 2, h: 2 }] }],
  objects: [{ id: 'obj', ref: 'world_object.container.chest', cell: { x: 2, y: 2 }, pinned: true }, { id: 'obj2', ref: 'world_object.container.chest', cell: { x: 10, y: 6 }, pinned: true }],
  story_points: [
    { id: 'story', name: 'Колодец', text: 'Из колодца тянет холодом.', area: [{ x: 5, y: 5, w: 1, h: 1 }], who: 'any', n: 1, repeat: false, audio: null },
    { id: 'story2', name: 'Угол', text: 'Пыль.', area: [{ x: 10, y: 6, w: 1, h: 1 }] },
  ],
  tags: [], setting: 'fantasy',
});

describe('F06 grid off', () => {
  it('lists every concrete thing that loses its place', () => {
    const i = gridOffImpact(map());
    expect(i.story.map((s) => s.id)).toEqual(['story', 'story2']);
    expect(i.objects.map((o) => o.id)).toEqual(['obj', 'obj2']);
    expect(i.points.map((p) => p.id)).toEqual(['entry', 'exit']);
    expect(i.regions.map((r) => [r.region.id, r.removed])).toEqual([['zone-chest', true], ['zone-far', true]]);
    expect(i.blocked).toBe(1);
    expect(isEmpty(i)).toBe(false);
  });

  it('keeps the story points with their id, name and text (unplaced), never deletes them', () => {
    const m = applyGridOff(map());
    expect(m.grid).toBeNull();
    expect(m.story_points).toEqual([
      expect.objectContaining({ id: 'story', name: 'Колодец', text: 'Из колодца тянет холодом.', area: [] }),
      expect.objectContaining({ id: 'story2', name: 'Угол', text: 'Пыль.', area: [] }),
    ]);
    expect(m.objects?.map((o) => [o.id, o.cell])).toEqual([['obj', null], ['obj2', null]]);
    // turned on again: the points are listed as unplaced (save asks to place them), the text is still there
    const on = { ...m, grid: map().grid, blocked: map().blocked.map(() => '............') };
    expect(unplacedStory(on).map((s) => s.id)).toEqual(['story', 'story2']);
    expect(unplacedStory(m)).toEqual([]);     // without a grid an empty area is legal (fires on scene entry)
  });

  it('a map without a grid has nothing to lose', () => {
    expect(isEmpty(gridOffImpact(applyGridOff(map())))).toBe(true);
  });
});

describe('F06 grid resize', () => {
  it('growing loses nothing', () => {
    expect(isEmpty(resizeImpact(map(), 20, 10))).toBe(true);
    expect(applyGrid(map(), { cols: 20, rows: 10 }).story_points).toEqual(map().story_points);
  });

  it('shrinking lists what falls outside and clips zones; a story point outside keeps its text unplaced', () => {
    const i = resizeImpact(map(), 10, 6);
    expect(i.objects.map((o) => o.id)).toEqual(['obj2']);
    expect(i.points.map((p) => p.id)).toEqual(['exit']);
    expect(i.regions.map((r) => [r.region.id, r.removed])).toEqual([['zone-chest', false], ['zone-far', true]]);
    expect(i.story.map((s) => s.id)).toEqual(['story2']);
    expect(i.blocked).toBe(1);
    const m = applyGrid(map(), { cols: 10, rows: 6 });
    expect(m.objects?.map((o) => o.id)).toEqual(['obj']);
    expect(m.regions).toEqual([{ id: 'zone-chest', purpose: 'placement', rects: [{ x: 8, y: 0, w: 2, h: 2 }] }]);
    expect(m.story_points?.find((s) => s.id === 'story2')).toEqual(expect.objectContaining({ text: 'Пыль.', area: [] }));
    expect(m.story_points?.find((s) => s.id === 'story')?.area).toEqual([{ x: 5, y: 5, w: 1, h: 1 }]);
    expect(m.blocked).toHaveLength(6);
    expect(m.blocked?.every((r) => r.length === 10)).toBe(true);
  });
});

describe('F06 undo', () => {
  it('restores exactly the map before the operation, newest first', () => {
    const a = map();
    let st = pushUndo([], 'grid off', a);
    const b = applyGridOff(a);
    st = pushUndo(st, 'grid on', b);
    const p1 = popUndo(st)!;
    expect(p1.entry.map).toBe(b);
    const p2 = popUndo(p1.rest)!;
    expect(p2.entry.label).toBe('grid off');
    expect(p2.entry.map).toEqual(map());
    expect(popUndo(p2.rest)).toBeNull();
  });

  it('keeps at most MAX_UNDO snapshots', () => {
    let st = pushUndo([], 'x0', map());
    for (let n = 1; n < MAX_UNDO + 10; n++) st = pushUndo(st, `x${n}`, map());
    expect(st).toHaveLength(MAX_UNDO);
    expect(st[st.length - 1].label).toBe(`x${MAX_UNDO + 9}`);
  });

  it('objects removed by the server-side «clear filling» are found by id', () => {
    const before = map();
    const after = { ...before, objects: [before.objects![0]] };
    expect(removedObjects(before, after).map((o) => o.id)).toEqual(['obj2']);
  });
});

describe('F10 tags', () => {
  it('two tags typed with a comma and a space stay two tags', () => {
    expect(parseTags('лес, горы')).toEqual(['лес', 'горы']);
    expect(parseTags(' лес ,, горы , ')).toEqual(['лес', 'горы']);
    expect(parseTags(Array.from({ length: 30 }, (_, i) => `t${i}`).join(','))).toHaveLength(20);
  });
});
