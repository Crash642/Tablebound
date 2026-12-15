import { describe, expect, it } from 'vitest';
import {
  formatMeasure, gridFromDrag, maybeSnap, measure, rectFrom, shouldAddPoint, snapToCell,
} from '../src/gm/editorMath';
import { isTumbling, layoutRoll, rollAlpha, shownFace, TUMBLE_MS, type ActiveRoll } from '../src/renderer/dice';
import { eventStatus, publicFromSession, type Grid, type RollResult, type SessionState } from '../src/shared/protocol';
import { newer } from '../src/state/session';

const grid: Grid = { kind: 'square', map_cell_px: 70, origin_map_px: { x: 10, y: 20 }, opacity: 0.5, color: '#000000', snap: true, units_per_cell: 5, unit_name: 'фт' };

describe('editor math', () => {
  it('snaps to the centre of the containing cell, honouring the grid origin', () => {
    expect(snapToCell({ x: 11, y: 21 }, grid)).toEqual({ x: 45, y: 55 });
    expect(snapToCell({ x: 9, y: 19 }, grid)).toEqual({ x: -25, y: -15 });
    expect(maybeSnap({ x: 11, y: 21 }, { ...grid, snap: false })).toEqual({ x: 11, y: 21 });
    expect(maybeSnap({ x: 11, y: 21 }, { ...grid, kind: 'none' })).toEqual({ x: 11, y: 21 });
  });

  it('ruler reports cells, game units and table centimetres; fit mode is not in scale', () => {
    const m = measure({ x: 0, y: 0 }, { x: 210, y: 0 }, grid, 25.4 / 70, true);
    expect(m.cells).toBeCloseTo(3);
    expect(m.units).toBeCloseTo(15);
    expect(m.mm).toBeCloseTo(76.2);
    expect(formatMeasure(m)).toBe('3 кл · 15 фт · 7,6 см');
    expect(formatMeasure(measure({ x: 0, y: 0 }, { x: 210, y: 0 }, grid, 1, false))).toContain('не в масштабе');
  });

  it('grid calibration from a drag across N cells', () => {
    expect(gridFromDrag({ x: 35, y: 40 }, { x: 35 + 280, y: 45 }, 4)).toEqual({ map_cell_px: 70, origin_map_px: { x: 35, y: 40 } });
    expect(gridFromDrag({ x: 0, y: 0 }, { x: 1, y: 0 }, 1)).toBeNull(); // too short
    expect(gridFromDrag({ x: 0, y: 0 }, { x: 100, y: 0 }, 0)).toBeNull();
    expect(gridFromDrag({ x: 0, y: 0 }, { x: 100, y: 0 }, NaN)).toBeNull();
  });

  it('brush thinning and rectangles', () => {
    expect(shouldAddPoint(undefined, { x: 0, y: 0 }, 30)).toBe(true);
    expect(shouldAddPoint({ x: 0, y: 0 }, { x: 5, y: 0 }, 30)).toBe(false);
    expect(shouldAddPoint({ x: 0, y: 0 }, { x: 10, y: 0 }, 30)).toBe(true);
    expect(rectFrom({ x: 50, y: 10 }, { x: 20, y: 40 })).toEqual({ x_map_px: 20, y_map_px: 10, w_map_px: 30, h_map_px: 30 });
  });
});

const roll = (over: Partial<RollResult> = {}): RollResult => ({
  id: 'r', sides: 20, count: 3, modifier: 0, values: [20, 1, 7], total: 28, source: 'digital', visibility: 'public',
  label: '', initiator: 'gm', created_at: '', ...over,
});
const active = (over: Partial<ActiveRoll> = {}): ActiveRoll => ({ roll: roll(), start: 1000, animate: true, durationMs: 8000, ...over });

describe('dice staging (server decides, animation only shows)', () => {
  it('after the tumble the faces are exactly the server values', () => {
    const r = active();
    for (let i = 0; i < 3; i++) expect(shownFace(r, i, 1000 + TUMBLE_MS)).toBe(r.roll.values[i]);
  });

  it('decoy faces during the tumble stay within the die', () => {
    const r = active({ roll: roll({ sides: 4, values: [4, 4, 4] }) });
    for (let t = 1000; t < 1000 + TUMBLE_MS; t += 37) for (let i = 0; i < 3; i++) {
      const f = shownFace(r, i, t);
      expect(f).toBeGreaterThanOrEqual(1);
      expect(f).toBeLessThanOrEqual(4);
    }
  });

  it('reduced motion / animation off / manual dice show the result immediately', () => {
    expect(isTumbling(active({ animate: false }), 1001)).toBe(false);
    expect(isTumbling(active({ roll: roll({ source: 'manual' }) }), 1001)).toBe(false);
    expect(shownFace(active({ animate: false }), 0, 1001)).toBe(20);
  });

  it('fades out and ends after the configured duration', () => {
    const r = active();
    expect(rollAlpha(r, 1000)).toBe(1);
    expect(rollAlpha(r, 8999 - 900 / 2)).toBeLessThan(1);
    expect(rollAlpha(r, 9000)).toBe(0);
  });

  it('tray layout stays inside the table for 1..20 dice and stacks older rolls upward', () => {
    for (const [w, h] of [[900, 500], [300, 200], [60, 60]]) {
      for (let n = 1; n <= 20; n++) {
        const { dice } = layoutRoll(n, 0, w, h);
        for (const d of dice) {
          expect(d.cx - d.size / 2).toBeGreaterThanOrEqual(-1e-9);
          expect(d.cx + d.size / 2).toBeLessThanOrEqual(w + 1e-9);
          expect(d.cy + d.size / 2).toBeLessThanOrEqual(h + 1e-9);
        }
      }
    }
    expect(layoutRoll(2, 1, 900, 500).dice[0].cy).toBeLessThan(layoutRoll(2, 0, 900, 500).dice[0].cy);
  });
});

describe('client state rules', () => {
  it('an older snapshot never replaces a newer one', () => {
    const a = { revision: 5 }, b = { revision: 4 }, c = { revision: 6 };
    expect(newer(a, b)).toBe(a);
    expect(newer(a, c)).toBe(c);
    expect(newer(null, b)).toBe(b);
  });

  const state = (): SessionState => ({
    name: 'c', revision: 1, blackout: false, test_pattern: true, dice: { animate: true, duration_s: 8 },
    projection: { id: 'p', name: 'p', table_w_mm: 900, table_h_mm: 500, output_w_px: 1920, output_h_px: 1080, corners_px: [], physically_verified: false },
    scenes: { s1: {
      id: 's1', name: 'Секретное имя', asset_id: null, map_url: '/m.png', map_w_px: 100, map_h_px: 100, grid,
      placement: { scale_mode: 'true', cell_mm: 25.4, rotation: 0, center_mm: { x: 0, y: 0 }, anchor_map_px: { x: 0, y: 0 } },
      fog: { enabled: true, version: 3, rev: 5, closed_rev: 5 },
      tokens: { a: { id: 'a', label: 'Герой', pos_map_px: { x: 1, y: 1 }, size_mm: 25, color: '#ffffff', hidden: false },
                b: { id: 'b', label: 'Засада', pos_map_px: { x: 1, y: 1 }, size_mm: 25, color: '#ffffff', hidden: true } },
      regions: { r: { id: 'r', name: 'Тайник', x_map_px: 0, y_map_px: 0, w_map_px: 1, h_map_px: 1 } },
    } },
    working_scene_id: 's1', published_scene_id: 's1',
    story: { beats: [{ id: 'b1', name: 'B', next: [], on_enter: [] }], current_beat_id: 'b1', flags: {} },
    events: [], executed: {},
  });

  it('the GM preview shows exactly what the display may see (mirror of backend public_view)', () => {
    const pub = publicFromSession(state());
    const blob = JSON.stringify(pub);
    expect(blob).toContain('Герой');
    for (const secret of ['Засада', 'Тайник', 'Секретное имя']) expect(blob).not.toContain(secret);
    expect(publicFromSession({ ...state(), blackout: true }).scene).toBeNull();
    expect(publicFromSession({ ...state(), blackout: true }).test_pattern).toBe(false);
  });

  it('event status mirrors the server rules', () => {
    const s = state();
    const e = { id: 'e', name: 'E', scene_id: 's1', beat_ids: ['b1'], actions: [{ type: 'blackout.on' as const }], one_shot: true, remote: true, confirm: false };
    expect(eventStatus(s, e)).toBe('available');
    expect(eventStatus({ ...s, published_scene_id: null }, e)).toBe('unavailable');
    expect(eventStatus({ ...s, story: { ...s.story, current_beat_id: null } }, e)).toBe('unavailable');
    expect(eventStatus({ ...s, executed: { e: 'x' } }, e)).toBe('done');
  });
});
