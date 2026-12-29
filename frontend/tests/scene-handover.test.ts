/** B5: how a hand-over of D10 is asked for: its variants, who may be seen, the stop with the sabre, the thread, a failure. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const asked: { id: string; f: Record<string, unknown> }[] = [];
let said: unknown = undefined, fail = false;
vi.mock('../src/game/scene/witches/d10', () => {
  const draw = (id: string) => (_: unknown, f: Record<string, unknown>) => { asked.push({ id, f }); if (fail) throw new Error('нет руки'); return said; };
  const show = (id: string, more = {}) => ({ draw: draw(id), size: [100, 100], anchor: [0, 0], ms: 1310, assets: ['art/a/one.webp'], variants: {}, ...more });
  return { REVISION: 'D10.9', MANIFEST: 'ab', CONTRACT: 2, DETAILS: ['knock'], FOOTING: true, fileOf: (a: string) => a, SLOTS: {
    'hill.ritual': show('ritual', { variants: { strike3: {}, long: { ms: 5000, assets: ['art/b/one.webp'], draw: draw('other') } } }),
    'court.fedor': show('court', { ms: 4200, variants: { halt: { ms: 0 } } }),
  } };
});
vi.mock('../src/game/scene/witches/bank', () => ({ openFiles: async (names: string[]) => ({ images: Object.fromEntries(names.map((n) => [n, `image of ${n}`])), close: () => undefined }), openBank: vi.fn(), urlOf: vi.fn(), namesOf: () => [] }));
const { handOver, openSlots, showOf } = await import('../src/game/scene/witches/slots');
const { stance } = await import('../src/game/scene/witches/paint/rooms');
const { atPot, threadOf } = await import('../src/game/scene/witches/paint/field');

const laid: unknown[][] = [];
const to = { save() {}, restore() {}, drawImage: (...a: unknown[]) => { laid.push(a); }, globalAlpha: 1 } as unknown as CanvasRenderingContext2D;
beforeEach(() => {
  vi.stubGlobal('document', { createElement: () => ({ getContext: () => ({ reset() {} }) }) });
  asked.length = laid.length = handOver.failed.length = 0;
  handOver.open.clear();
  said = undefined;
  fail = false;
});
afterEach(() => { vi.unstubAllGlobals(); });

describe('a show of the hand-over', () => {
  it('a variant has its own module, length and pictures, by their whole paths; the unknown one is not replaced by another', async () => {
    const s = await openSlots(['hill.ritual']);
    expect(showOf('hill.ritual', 'long')).toMatchObject({ ms: 5000, size: [100, 100] });
    s.lay(to, 'hill.ritual', { variant: 'long', age: 9000, now: 0 });
    s.lay(to, 'hill.ritual', { variant: 'strike3', age: 9000, now: 0 });
    expect(asked.map(({ id, f }) => [id, f.ageMs, f.assets])).toEqual([['other', 5000, { 'art/b/one.webp': 'image of art/b/one.webp' }], ['ritual', 1310, { 'art/a/one.webp': 'image of art/a/one.webp' }]]);
    expect(s.lay(to, 'hill.ritual', { variant: 'strike9', age: 0, now: 0 })).toBeNull();
    expect(laid).toHaveLength(2);
  });

  it('who is open is always said, also when it is nobody, and one more in the open is another picture', async () => {
    const s = await openSlots(['hill.ritual']), at = { variant: 'strike3', age: 460, now: 0 };
    s.lay(to, 'hill.ritual', { ...at, visibleIds: [] });
    s.lay(to, 'hill.ritual', { ...at, visibleIds: [] });
    s.lay(to, 'hill.ritual', { ...at, visibleIds: ['pot'] });
    expect(asked.map(({ f }) => f.visibleIds)).toEqual([[], ['pot']]);
  });

  it('the points of the drawn moment come back, also when that moment is not painted twice', async () => {
    const s = await openSlots(['hill.ritual']), at = { variant: 'strike3', age: 460, now: 0 };
    said = { threadAnchor: [900, 300], rimCenter: [840, 504] };
    expect([s.lay(to, 'hill.ritual', at), s.lay(to, 'hill.ritual', at)]).toEqual([said, said]);
    expect(asked).toHaveLength(1);
  });

  it('a module that throws gives its place back at once and for good, and the diagnostics name place, moment and reason', async () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined), s = await openSlots(['court.fedor', 'hill.ritual']);
    fail = true;
    expect(s.lay(to, 'court.fedor', { age: 700, now: 0 })).toBeNull();
    fail = false;
    expect(s.lay(to, 'court.fedor', { age: 800, now: 0 })).toBeNull();
    expect(s.lay(to, 'hill.ritual', { variant: 'strike3', age: 0, now: 0 })).not.toBeNull();
    expect(handOver.failed).toEqual([{ slot: 'court.fedor', variant: 'default', ms: 700, error: 'нет руки' }]);
    expect([laid.length, warn.mock.calls.length]).toEqual([1, 1]);
    warn.mockRestore();
  });

  it('what is closed is not named as running any more', async () => {
    const a = await openSlots(['court.fedor']), b = await openSlots(['court.fedor']);
    a.close();
    expect(handOver.open.has('court.fedor')).toBe(true);
    b.close();
    expect(handOver.open.size).toBe(0);
  });
});

describe('what the second round adds', () => {
  it('a foreground alone is asked for by its name and is another picture than the whole moment', async () => {
    const s = await openSlots(['court.fedor']), at = { age: 640, now: 0 };
    s.lay(to, 'court.fedor', at);
    s.lay(to, 'court.fedor', { ...at, detail: 'knock' });
    expect(asked.map(({ f }) => f.detail)).toEqual([undefined, 'knock']);
  });

  it('the ritual at rest is asked for by the blows that have fallen, never in the small pose, and lives on by the clock', async () => {
    const s = await openSlots(['hill.ritual']), at = { age: 0, visibleIds: ['pot'], grass: false, rest: true };
    s.lay(to, 'hill.ritual', { ...at, now: 10, spent: 3 });
    s.lay(to, 'hill.ritual', { ...at, now: 10, spent: 3 });
    s.lay(to, 'hill.ritual', { ...at, now: 43, spent: 3 });
    s.lay(to, 'hill.ritual', { ...at, now: 43, spent: 4 });
    expect(asked.map(({ f }) => [f.nowMs, f.spent, f.staticPose, f.control, f.grass])).toEqual([[10, 3, true, false, false], [43, 3, true, false, false], [43, 4, true, false, false]]);
  });

  it('a blow is asked for without the pose of rest, by the open cells of the heroes', async () => {
    const s = await openSlots(['hill.ritual']);
    s.lay(to, 'hill.ritual', { variant: 'strike3', age: 459, now: 0, spent: 2, heroCells: [[8, 3]] });
    s.lay(to, 'hill.ritual', { variant: 'strike3', age: 459, now: 5, spent: 2, heroCells: [[8, 3]] });
    s.lay(to, 'hill.ritual', { variant: 'strike3', age: 460, now: 5, spent: 3, heroCells: [] });
    expect(asked.map(({ f }) => [f.heroCells, 'staticPose' in f, f.spent])).toEqual([[[[8, 3]], false, 2], [[], false, 3]]);
  });

  it('a hero in the eight cells round the middle of the pot stands on boards, the others on the rock', () => {
    const near = [[6, 3], [7, 3], [8, 3], [6, 4], [8, 4], [6, 5], [7, 5], [8, 5]] as const, far = [[7, 4], [9, 4], [9, 3], [5, 4], [7, 1], [7, 6], [6, 9]] as const;
    expect(near.filter((c) => !atPot(c))).toEqual([]);
    expect(far.filter((c) => atPot(c))).toEqual([]);
  });
});

describe('Fedor with the sabre', () => {
  it('before D10.2 his show is held at its moment, from D10.2 on he has a pose to stand in', () => {
    expect([0, 1000, 2200, 3310, 4200].map((ms) => stance(ms, 1))).toEqual([0, 1000, 2200, 3310, 4200].map((age) => ({ age, at: [626, 728] })));
    expect(stance(2199, 2)).toEqual({ age: 2199 });
    expect(stance(2200, 2)).toEqual({ variant: 'halt', age: 0, still: true });
    expect(stance(2201, 2)).toEqual({ age: 2201 });
    expect(stance(4200, 2)).toEqual({ age: 4200, still: true });
  });
});

describe('the thread', () => {
  it('stands where it stood while the picture names no points, and goes with them when it does', () => {
    const old = threadOf({});
    expect(old).toEqual([810, 522, 878, 376, 818, 509, 829, 442]);
    threadOf({ rimCenter: [840, 504], threadAnchor: [878, 376] }).forEach((v, i) => expect(Math.abs(v - old[i])).toBeLessThan(1));
    expect(threadOf({ rimCenter: [850, 500], threadAnchor: [900, 300] }).slice(0, 4)).toEqual([820, 518, 900, 300]);
  });
});
