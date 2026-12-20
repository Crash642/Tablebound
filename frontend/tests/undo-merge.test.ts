import { describe, expect, it } from 'vitest';
import type { MapDef } from '../src/api/types';
import { applyGridOff, popUndo, pushUndo, recordAfter, undoMerge, undoState } from '../src/workshop/maps/destructive';

// F19 (re-audit of 5b9ff77): «Старая карта», grid off confirmed, then the name «Новое название» and tags «лес, тайна»;
// «Отменить: Выключить сетку» brought the grid back AND rolled the name back and dropped both tags (a whole-map snapshot).
const map = (): MapDef => ({
  id: 'map.t', name: 'Старая карта', grid: { cols: 12, rows: 8, cell_px: 64, origin_x_px: 0, origin_y_px: 0 },
  blocked: Array.from({ length: 8 }, () => '............'),
  points: [{ id: 'entry', kind: 'entry', cell: { x: 0, y: 0 } }],
  regions: [],
  objects: [{ id: 'obj', ref: 'world_object.container.chest', cell: { x: 2, y: 2 }, pinned: true }],
  story_points: [{ id: 'sp', name: 'Колодец', text: 'Холод.', area: [{ x: 5, y: 5, w: 1, h: 1 }] }],
  tags: [], setting: 'fantasy',
});

describe('F19 a precise undo keeps the edits made after the operation', () => {
  it('the audit case: grid off, then name and tags, undo grid off', () => {
    const before = map();
    const after = applyGridOff(before);
    const current = { ...after, name: 'Новое название', tags: ['лес', 'тайна'] };
    const back = undoMerge(before, after, current);
    expect(back.grid).toEqual(before.grid);
    expect(back.story_points?.[0].area).toEqual([{ x: 5, y: 5, w: 1, h: 1 }]);
    expect(back.objects?.[0].cell).toEqual({ x: 2, y: 2 });
    expect(back.points?.[0].cell).toEqual({ x: 0, y: 0 });
    expect(back.blocked).toEqual(before.blocked);
    expect(back.name).toBe('Новое название');
    expect(back.tags).toEqual(['лес', 'тайна']);
  });

  it('nothing changed since: exactly the state before', () => {
    const before = map();
    const after = applyGridOff(before);
    expect(undoMerge(before, after, after)).toEqual(before);
  });

  it('a later edit of a story point text stays, its place comes back', () => {
    const before = map();
    const after = applyGridOff(before);
    const current = { ...after, story_points: [{ ...after.story_points![0], text: 'Из колодца тянет сыростью.' }] };
    const back = undoMerge(before, after, current);
    expect(back.story_points?.[0]).toEqual(expect.objectContaining({ text: 'Из колодца тянет сыростью.', area: [{ x: 5, y: 5, w: 1, h: 1 }] }));
  });

  it('a deleted element comes back at its place; one added later stays', () => {
    const before = { list: [{ id: 'a', v: 1 }, { id: 'b', v: 2 }, { id: 'c', v: 3 }], name: 'x' };
    const after = { ...before, list: [{ id: 'a', v: 1 }, { id: 'c', v: 3 }] };            // b deleted
    const current = { name: 'y', list: [{ id: 'a', v: 1 }, { id: 'c', v: 30 }, { id: 'd', v: 4 }] };
    expect(undoMerge(before, after, current)).toEqual({ name: 'y', list: [{ id: 'a', v: 1 }, { id: 'b', v: 2 }, { id: 'c', v: 30 }, { id: 'd', v: 4 }] });
  });

  it('the scene editor: the entry learns its result from the first change, undo reverts only it', () => {
    type C = { scenes: { id: string; narrative: { id: string; name: string }[] }[]; name: string };
    const c0: C = { name: 'Кампания', scenes: [{ id: 'yard', narrative: [{ id: 'p1', name: 'Колесо' }, { id: 'p2', name: 'Мельница' }] }] };
    let stack = pushUndo<C>([], 'Удалить точку «Колесо»', c0);
    const c1: C = { ...c0, scenes: [{ id: 'yard', narrative: [{ id: 'p2', name: 'Мельница' }] }] };
    stack = recordAfter(stack, c1);
    expect(stack[0].after).toBe(c1);
    expect(recordAfter(stack, c0)).toBe(stack);                    // only the first change is the result
    const c2: C = { ...c1, scenes: [{ id: 'yard', narrative: [{ id: 'p2', name: 'Мельница у реки' }] }] };
    const p = popUndo(stack)!;
    expect(undoState(p.entry, c2).scenes[0].narrative).toEqual([{ id: 'p1', name: 'Колесо' }, { id: 'p2', name: 'Мельница у реки' }]);
  });

  it('an entry without its result restores the snapshot (the earlier behaviour)', () => {
    const stack = pushUndo([], 'op', { a: 1 });
    expect(undoState(stack[0], { a: 2 })).toEqual({ a: 1 });
  });
});
