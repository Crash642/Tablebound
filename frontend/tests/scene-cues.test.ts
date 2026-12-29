/** B4: which effects a screen starts. The inputs are the B3.1 packets; `starts` is its reference reader (astra/d4_check.py). */
import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { Heard, sceneState } from '../src/game/scene/cues';
import type { GameView, StageCue } from '../src/game/types';

const F = JSON.parse(readFileSync(new URL('../../shared/fixtures/scene_cues.json', import.meta.url), 'utf-8'));
interface Said { key: string; play: string; cues?: StageCue[]; again?: boolean }
const view = (o: { pause?: Said | null; talk?: Said | null; scene?: string; entry?: string; id?: string; explored?: string[] }) => ({
  id: o.id ?? 'p1', scene: { id: o.scene ?? 'hill', map: 'm', grid: { cols: 3, rows: 3, cell_px: 48 }, explored: o.explored ?? [] }, table: { entry: o.entry ?? 'b-1' },
  pause: o.pause ? { kind: 'narrative', ...o.pause } : null, world: { dialogue: o.talk ?? null }, heroes: [], enemies: [], npcs: [], objects: [], exits: [],
}) as unknown as GameView;
const cue = (fx: string, more: Partial<StageCue> = {}): StageCue => ({ id: 'd4', fx, delay_ms: 0, volume: 1, ...more });
const said = (play: string, fx: string, more: Partial<StageCue> = {}): Said => ({ key: 'l.a', play, cues: [cue(fx, more)] });
const real = (x: Record<string, unknown>) => ({ ...view({}), ...x, table: { entry: 'b-1' } }) as unknown as GameView;

/** `starts` of B3.1 d4_check.py, word for word */
function starts(states: GameView[], seen = new Set<string>()): unknown[] {
  const out: unknown[] = [];
  for (const v of states) for (const [name, d] of [['pause', v.pause], ['dialogue', v.world?.dialogue]] as const) {
    if (d?.play && !seen.has(d.play)) { seen.add(d.play); for (const c of d.cues ?? []) out.push([name, c.fx, c.params ?? {}]); }
  }
  return out;
}
const short = (h: Heard, states: GameView[]) => states.flatMap((v) => h.take(v, 'public')).map((a) => [a.channel, a.fx, a.params]);
const opened = (h = new Heard()) => { h.take(view({}), 'public'); return h; };

describe('the actions of the game, each of them once', () => {
  it('reads the packets of both channels as the reference reader does', () => {
    for (const states of [F.pause, F.dialogue].map((l) => l.map(real)) as GameView[][]) expect(short(opened(), states)).toEqual(starts(states));
    for (const tape of Object.values(F.short) as { pause: Said | null; dialogue: Said | null }[][]) {
      const states = tape.map((f) => view({ pause: f.pause, talk: f.dialogue })), got = short(opened(), states);
      expect(got).toEqual(starts(states));
      expect(new Set(got.map((x) => (x as string[])[0]))).toEqual(new Set(['pause', 'dialogue']));
    }
  });

  it('tells looks at the water and trials of the knot apart by their params', () => {
    const of = (name: 'hill' | 'mill', fx: string) => short(opened(), F.short[name].map((f: { pause: Said; dialogue: Said }) => view({ pause: f.pause, talk: f.dialogue })))
      .filter((x) => (x as string[])[1] === fx).map((x) => JSON.stringify((x as unknown[])[2]));
    for (const l of [of('hill', 'hill.look'), of('mill', 'mill.test')]) { expect(l.length).toBeGreaterThan(1); expect(new Set(l).size).toBe(l.length); }
  });

  it('starts nothing for what stood on the screen when it was opened, and everything after', () => {
    const h = new Heard();
    expect(h.take(view({ pause: said('a.1', 'hill.strike'), talk: said('a.2', 'hill.look') }), 'public')).toEqual([]);
    expect(h.take(view({ pause: said('a.1', 'hill.strike') }), 'public')).toEqual([]);
    expect(h.take(view({ pause: said('a.3', 'hill.strike') }), 'public').map((a) => a.play)).toEqual(['a.3']);
  });

  it('a double, a repaint and `again` start nothing; the same key told anew does', () => {
    const h = opened(), v = view({ pause: said('a.1', 'hill.strike') });
    expect(h.take(v, 'public')).toHaveLength(1);
    expect(h.take(v, 'public')).toEqual([]);
    expect(h.take(view({ talk: { ...said('a.9', 'hill.look'), again: true } }), 'public')).toEqual([]);
    expect(h.take(view({ talk: said('a.9', 'hill.look') }), 'public')).toEqual([]);
    expect(h.take(view({ pause: said('a.2', 'hill.strike') }), 'public')).toHaveLength(1);
  });

  it('the memory is one for both channels', () => {
    const h = opened();
    expect(h.take(view({ pause: said('a.1', 'hill.strike') }), 'public')).toHaveLength(1);
    expect(h.take(view({ talk: said('a.1', 'hill.strike') }), 'public')).toEqual([]);
  });

  it('gives the whole list of a line with its params, places and delays; a sound alone is no action', () => {
    const cues = [cue('mill.test', { params: { near: true }, delay_ms: 400 }), cue('mill.lid', { id: 'b', at: 'mill.stone', x: 1, y: 2 }), { id: 's', sound: 'x', delay_ms: 0, volume: 1 }];
    const got = opened().take(view({ talk: { key: 'l.a', play: 'a.1', cues } }), 'public');
    expect(got.map((a) => [a.id, a.fx, a.params, a.at, a.x, a.y, a.delay])).toEqual([['d4', 'mill.test', { near: true }, undefined, undefined, undefined, 400], ['b', 'mill.lid', {}, 'mill.stone', 1, 2, 0]]);
  });

  it('two screens hear on their own', () => {
    const pc = opened(), table = opened(), v = view({ pause: said('a.1', 'hill.strike') });
    expect([pc.take(v, 'public'), table.take(v, 'public'), pc.take(v, 'public')].map((l) => l.length)).toEqual([1, 1, 0]);
  });

  it('a loaded game: the line that stands is known without a start, by the entry onto the map or by the log', () => {
    const h = opened();
    expect(h.take(view({ pause: said('old.7', 'hill.strike'), entry: 'b-2' }), 'public')).toEqual([]);
    expect(h.take(view({ pause: said('old.8', 'mill.start'), scene: 'mill', entry: 'b-3' }), 'public', 1)).toEqual([]);
    expect(h.take(view({ pause: said('new.8', 'mill.start'), scene: 'mill', entry: 'b-3' }), 'public', 1)).toHaveLength(1);
  });

  it('a passage onto another map is no load: its first line is new', () => {
    expect(opened().take(view({ pause: said('a.5', 'mill.start'), scene: 'mill', entry: 'b-2' }), 'public')).toHaveLength(1);
  });

  it('another game remembers nothing of the one before', () => {
    const h = opened();
    h.take(view({ pause: said('a.1', 'hill.strike') }), 'public');
    expect(h.take(view({ id: 'p2', pause: said('b.1', 'hill.strike') }), 'public')).toEqual([]);
    expect(h.take(view({ id: 'p2', pause: said('a.1', 'hill.strike') }), 'public')).toHaveLength(1);
  });

  it('nothing starts on a closed cell, except for the Game Master', () => {
    const v = view({ pause: said('a.1', 'hill.fall', { x: 2, y: 0 }), explored: ['110', '111', '111'] });
    expect(opened().take(v, 'public')).toEqual([]);
    expect(opened().take(v, 'player')).toEqual([]);
    expect(opened().take(v, 'gm')).toHaveLength(1);
  });
});

describe('the look of the scene', () => {
  const who = (id: string, more = {}) => ({ id, ref: 'sp.npc.' + id, name: 'Имя', side: 'npc', hp: 1, max_hp: 1, alive: true, statuses: [], pos: { scene: 'hill', x: 1, y: 1 }, ...more });
  it('is cut out of the view of this screen: no words, no names, no hidden figure, nobody of another map', () => {
    const v = { ...view({ pause: said('a.1', 'hill.strike') }), npcs: [who('mom'), who('spy', { hidden: true }), who('far', { pos: { scene: 'mill', x: 1, y: 1 } })], heroes: [who('h1')],
      objects: [{ id: 'o1', ref: 'box', name: 'Ящик', x: 0, y: 0, state: 'closed', contents: ['sp.secret'] }, { id: 'o2', ref: 'trap', name: 'Ловушка', x: 0, y: 1, state: 'set', hidden: true }],
      exits: [{ transition: 'tr', point: 'end', x: 2, y: 2, condition_met: true, to_scene_name: 'Мельница' }] } as unknown as GameView;
    const s = sceneState(v, true)!;
    expect(s.npcs).toEqual([{ id: 'mom', ref: 'sp.npc.mom', x: 1, y: 1, alive: true }]);
    expect(s.objects).toEqual([{ id: 'o1', ref: 'box', x: 0, y: 0, state: 'closed' }]);
    expect(s.exits).toEqual([{ point: 'end', x: 2, y: 2, open: true }]);
    expect(s.heroes.map((h) => h.id)).toEqual(['h1']);
    expect(sceneState(v, false)!.heroes).toEqual([]);                 // real figures stand on the table
    expect(JSON.stringify(s)).not.toMatch(/Имя|Ящик|secret|spy|trap|Мельница|hill\.strike/);
  });
  it('has the field names of the B3.1 examples', () => {
    const v = { ...view({}), scene: { ...F.mill.scene, grid: { cols: 28, rows: 14, cell_px: 48 }, explored: [] } } as unknown as GameView;
    const s = sceneState(v, true)!;
    expect([s.scene.look, s.scene.stage.params, s.scene.ambience]).toEqual([F.mill.scene.look, F.mill.scene.stage.params, F.mill.scene.ambience]);
  });
  it('is nothing without a map', () => expect(sceneState({ ...view({}), scene: null } as unknown as GameView, true)).toBeNull());

  // B5.1: a word of the teller and a talk's line in one packet, each with a show of its own (the lent ribbon, the rooster, the way past the devil)
  const both = () => view({ pause: said('t.1', 'teller.show'), talk: said('d.1', 'talk.show') });
  const take = (h: Heard, v: GameView, epoch = 0) => h.take(v, 'public', epoch, true).map((a) => `${a.channel}:${a.fx}`);
  it('the talk waits under the teller and has its own show once when the word has been read', () => {
    const h = opened();
    expect(take(h, both())).toEqual(['pause:teller.show']);
    expect(take(h, both())).toEqual([]);
    expect(take(h, view({ talk: said('d.1', 'talk.show') }))).toEqual(['dialogue:talk.show']);
    expect(take(h, view({ talk: said('d.1', 'talk.show') }))).toEqual([]);
    expect(h.gone).toEqual([]);
  });
  it('a talk that went away under the teller is not shown over the next one, and is named as cancelled once', () => {
    const h = opened();
    take(h, both());
    expect(take(h, view({ talk: said('d.2', 'next.show') }))).toEqual(['dialogue:next.show']);
    expect(h.gone).toEqual(['talk.show']);
    expect(take(h, view({}))).toEqual([]);
    expect(h.gone).toEqual(['talk.show']);
  });
  it('a loaded game cancels nothing and starts nothing', () => {
    const h = opened();
    take(h, both());
    expect(take(h, view({ entry: 'b-9', talk: said('d.1', 'talk.show') }), 1)).toEqual([]);
    expect(h.gone).toEqual([]);
  });
});
