/** B5: what the lines of «The Seventh Spoon» start. The bindings are the ones the shortcuts give the server. */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { D4 } from '../src/game/scene/witches/gesture';
import { mapOf, storyMap } from '../src/game/scene/witches/maps';
import { OVER, partOf, SHOWS } from '../src/game/scene/witches/shows';

interface Cue { id: string; fx: string; params?: Record<string, unknown> }
const root = resolve(__dirname, '../..');
const { cues } = JSON.parse(readFileSync(resolve(root, 'tools/scene/stage/witches_spoon/stage.json'), 'utf8')) as { cues: Record<string, Cue[]> };
const lines = Object.entries(cues), at = (ref: string) => (cues[ref] ?? []).map((c) => [c.fx, c.params ?? {}]);
const refs = (want: (c: Cue) => boolean) => lines.filter(([, l]) => l.some(want)).map(([ref]) => ref).sort();
const shows = (id: string) => refs((c) => (c.params as { show?: string } | undefined)?.show === id);

describe('every signal', () => {
  it('is known to the client: a gesture with a length or a part of a show', () => {
    const odd = lines.flatMap(([ref, l]) => l.filter((c) => !(c.fx in D4) && !partOf({ fx: c.fx, params: c.params ?? {} })).map((c) => `${ref} ${c.fx} ${JSON.stringify(c.params)}`));
    expect(odd).toEqual([]);
  });

  it('has a name of its own within a line, and a line starts at most one picture over the board', () => {
    for (const [ref, l] of lines) {
      expect(new Set(l.map((c) => c.id)).size, ref).toBe(l.length);
      const over = new Set(l.map((c) => partOf({ fx: c.fx, params: c.params ?? {} })).filter((p) => p && OVER.has(p.show.mode)).map((p) => p!.id));
      expect(over.size, ref).toBeLessThanOrEqual(1);
    }
  });

  it('tells nothing that is not open: no name of an answer, a fact or an ending to come', () => {
    const words = new Set(lines.flatMap(([, l]) => l.flatMap((c) => Object.keys(c.params ?? {}))));
    expect([...words].sort()).toEqual(['from', 'left', 'line', 'n', 'near', 'order', 'phase', 'right', 'show', 'thread', 'to', 'via', 'who']);
  });

  it('no tape and no whole film of the review is ever sent', () => {
    expect(Object.keys(SHOWS).filter((id) => /^tape|full/.test(id))).toEqual([]);
  });
});

describe('the flight', () => {
  it('is one start of the whole room, after the damper and before the roofs; the answer that led there starts nothing', () => {
    expect(at('d:sp.dlg.h.fed#fly')).toEqual([['sp.show', { show: 'HA11/0', from: 0, to: 1.25 }]]);
    expect(shows('flight')).toEqual(['d:sp.dlg.h.fed#flygo_0']);
    expect(shows('roofs')).toEqual(['d:sp.dlg.h.fed#flygo_1']);
    expect(refs(() => true).filter((r) => r.startsWith('o:sp.dlg.h.fed#fly/'))).toEqual([]);
  });
});

describe('the hill', () => {
  it('counts six blows of the watch and the seventh of whichever ending comes, and the unseen turn starts nothing', () => {
    expect(cues['t:hill/t1#0']).toBeUndefined();
    expect(cues['t:hill/t8#0']).toBeUndefined();
    for (let n = 1; n <= 6; n++) expect(at(`t:hill/t${n + 1}#0`)).toEqual([['hill.strike', { n }]]);
    expect(refs((c) => c.fx === 'hill.strike' && (c.params as { n: number }).n === 7)).toEqual(['t:hill/brokea#0', 't:hill/brokeb#0', 't:hill/done7#0']);
  });

  it('shows the large seventh blow only in the finished rite, and the way down only with its fourth line', () => {
    expect(shows('strike7a')).toEqual(['t:hill/done7#0']);
    expect(shows('strike7b')).toEqual(['t:hill/done7#3']);
    expect(at('t:hill/done7#3')[0]).toEqual(['hill.leave', { who: 'all' }]);
    expect(SHOWS.strike7a.d).toBeGreaterThanOrEqual(4.8);
    expect(SHOWS.strike7a.d).toBeLessThanOrEqual(5.3);
    expect(SHOWS.strike7b.d).toBeGreaterThanOrEqual(3);
    expect(SHOWS.strike7b.d).toBeLessThanOrEqual(4);
  });

  it('the broken rite: only the mother falls; at the end only Katrusia goes', () => {
    expect(refs((c) => c.fx === 'hill.fall')).toEqual(['t:hill/brokea#3', 't:hill/brokeb#3']);
    for (const ref of ['t:hill/brokea#3', 't:hill/brokeb#3']) expect(at(ref)).toEqual([['hill.fall', {}]]);
    expect(at('t:hill/end2#2')).toEqual([['hill.leave', { who: 'kat' }]]);
  });
});

describe('the mill', () => {
  it('the wheel starts with one line only', () => {
    expect(refs((c) => c.fx === 'mill.start')).toEqual(['t:mill/spin#0']);
    expect(partOf({ fx: 'mill.start', params: {} })!.show.d).toBeCloseTo(9, 0);
  });

  it('the keys go through the hands the text names, and those who serve together hand nothing over', () => {
    const hand = (ref: string) => partOf({ fx: 'mill.serve', params: cues[ref].find((c) => c.fx === 'mill.serve')!.params! })?.id ?? null;
    expect(refs((c) => c.fx === 'mill.serve')).toEqual(['t:mill/e7#3', 't:mill/e8#9', 't:mill/e9#11', 't:mill/e9#8', 't:mill/jam#6']);
    expect(['t:mill/jam#6', 't:mill/e7#3', 't:mill/e8#9', 't:mill/e9#8', 't:mill/e9#11'].map(hand)).toEqual(['keysFirst', 'keysDoor', 'keysDirect', 'keysVia', null]);
  });
});

describe('the endings', () => {
  it('are told line by line: every line of the eleven, none twice, none beyond the end', () => {
    const told = new Map<string, number[]>();
    for (const [, l] of lines) for (const c of l) if (c.fx === 'sp.dawn') { const { show, line } = c.params as { show: string; line: number }; told.set(show, [...(told.get(show) ?? []), line]); }
    expect([...told.keys()].filter((k) => k.startsWith('fin')).sort()).toEqual(['fin1', 'fin10', 'fin2', 'fin3', 'fin4', 'fin5', 'fin6a', 'fin6b', 'fin7', 'fin8', 'fin9']);
    for (const [show, seen] of told) expect([...new Set(seen)].sort((a, b) => a - b), show).toEqual(Array.from({ length: SHOWS[show].lines! }, (_, i) => i));
    expect(partOf({ fx: 'sp.dawn', params: { show: 'fin6a', line: 6 } })).toBeNull();
    expect(partOf({ fx: 'sp.show', params: { show: 'fin6a' } })).toBeNull();
  });
});

describe('single events', () => {
  it('the drop of honey, the deer and the pit have one line each', () => {
    expect(shows('honey')).toEqual(['d:sp.dlg.c1.toast#drop']);
    expect(shows('deer')).toEqual(['e:sp.event.deer#0']);
    expect(shows('pitFall')).toEqual(['w:sp.obj.pit#0']);
  });
  it('nonsense in a signal shows nothing', () => {
    for (const params of [{}, { show: 'toString' }, { show: 'flight', from: 9, to: 1 }, { show: 7 }] as Record<string, unknown>[]) expect(partOf({ fx: 'sp.show', params })).toBeNull();
    expect(partOf({ fx: 'sp.dawn', params: { show: 'fin1', line: 1.5 } })).toBeNull();
  });
});

describe('the maps', () => {
  it('are named by the edition: another campaign or another edition of a map keeps its own look', () => {
    expect(mapOf('sp.map.hill.i2.n33')).toBe('hill');
    for (const x of ['sp.map.hill', 'sp.map.hill.i3', 'm', 'toString', '']) { expect(storyMap(x)).toBe(false); expect(mapOf(x)).toBeNull(); }
  });
});
