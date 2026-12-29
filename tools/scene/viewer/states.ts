/** The open looks the pictures are shown on in the viewer: written by hand after the script, so that every show has the people
 * and the things it is about. In the game the look comes from the server; nothing of this file is in the client. */
import campaign from '../../../backend/content/campaigns/witches_spoon/campaign.json';
import type { SceneLine, SceneState } from '../../../frontend/src/game/scene/api';
import { SHOWS } from '../../../frontend/src/game/scene/witches/shows';
import type { StoryMap } from '../../../frontend/src/game/scene/witches/maps';

interface Placement { id: string; ref: string; cell: { x: number; y: number }; hidden?: boolean }
const SCENES = Object.fromEntries((campaign.scenes as unknown as { id: string; map_id: string; placements: Placement[] }[]).map((s) => [s.id, s]));
const ROWS: Record<string, [number, number]> = { wood: [28, 20], slope: [28, 20], mill: [28, 20] };
export interface Setup { look?: string[]; not?: RegExp; only?: RegExp; foes?: [string, string, number, number][]; exits?: [string, number, number][]; objects?: [string, string, number, number, string][]; heroes?: [string, number, number, boolean?][]; combat?: boolean; params?: Record<string, unknown> }
export interface Case { id: string; map: StoryMap; fx: string; params: Record<string, unknown>; before: Setup; after: Setup; d: number }

export function stateOf(map: StoryMap, s: Setup, lines: SceneLine[] = []): SceneState {
  const scene = SCENES[map], [cols, rows] = ROWS[map] ?? [14, 10];
  const people = scene.placements.filter((p) => p.ref.startsWith('sp.npc') && !(s.not?.test(p.id)) && (!s.only || s.only.test(p.id)));
  return {
    scene: { id: map, map: scene.map_id, look: s.look ?? [], ambience: [], stage: { params: s.params ?? {}, pieces: [] } },
    explored: Array.from({ length: rows }, () => '1'.repeat(cols)), combat: !!s.combat, asks: false, lines,
    heroes: (s.heroes ?? []).map(([id, x, y, alive = true]) => ({ id, ref: id, x, y, alive })),
    npcs: people.map((p) => ({ id: `${map}.${p.id}`, ref: p.ref, x: p.cell.x, y: p.cell.y, alive: true })),
    enemies: (s.foes ?? []).map(([id, ref, x, y]) => ({ id, ref, x, y, alive: true })),
    objects: [...scene.placements.filter((p) => p.ref.startsWith('sp.obj') && !p.hidden).map((p) => ({ id: `${map}.${p.id}`, ref: p.ref, x: p.cell.x, y: p.cell.y, state: 'idle' })),
      ...(s.objects ?? []).map(([id, ref, x, y, state]) => ({ id, ref, x, y, state }))],
    exits: (s.exits ?? []).map(([point, x, y]) => ({ point, x, y, open: true })),
  };
}

const DAY: Setup = { not: /^(fed2|ser2|ser3|dance|swa|mate|gil|table|fedb)$/ };
const EVE: Setup = { look: ['evening'], not: /^(fed|ser1|ser3|fedb|yav|hor)$/ };
const POST: Setup = { look: ['evening', 'table'], only: /^(fedb|ser3)$/ };
const HOUSE: Setup = { not: /^(kat2|cellar)$/, look: ['boot'] };
const NIGHT: Setup = { not: /^(kat2|cellar)$/, look: ['boot', 'night'] };
const FLOWN: Setup = { not: /^kat\d$/, look: ['boot', 'night', 'flew'] };
const watch = (p: string, d: string, look: string[] = [], but = ''): Setup => ({ look, not: new RegExp(`^(p(?!${p}$|ost).*|d(?!${d}$|evil).*${but})$`) });
const HILL: Setup = { not: /^(boy2|mom|yav|kat)$/ };
const PAST: Setup = { not: /^(guard|pole\d|boy2|mom|yav|kat)$/ };
const RITE = (n: number, gold = false): Setup => ({ look: ['ritual', ...(n ? [`struck${n}`] : []), ...(gold ? ['gold'] : [])], not: /^(guard|pole\d|boy\d)$/ });
const OVER: Setup = { look: ['over'], not: /^(guard|pole\d|boy\d)$/ };
const BROKEN: Setup = { look: ['over', 'fallen'], not: /^(guard|pole\d|boy\d)$/ };
const MILL: Setup = { not: /^(fed0|cat0|stone|mom)$/, look: [] };
const KNOT: Setup = { not: /^(fed0|cat0)$/, look: ['wheel'] };
const CUT: Setup = { not: /^(fed0|cat0|mom)$/, look: ['wheel', 'fallen'] };

function setup(id: string): [Setup, Setup] {
  const same = (s: Setup): [Setup, Setup] => [s, s], [card, v0] = id.split('/'), v = Number(v0 ?? 0);
  const map = SHOWS[id]?.map;
  if (map === 'fair') return ['day', 'rim', 'jump', 'gate', 'whistle', 'pet', 'ost', 'call'].includes(id) ? id === 'jump' ? [DAY, { ...DAY, look: ['down'] }] : same(id === 'gate' || id === 'whistle' || id === 'pet' ? { not: /^(fed2|ser1|ser3|dance|swa|mate|gil|table|fedb)$/, look: ['down', 'gate'] } : DAY)
    : id === 'sunset' ? [DAY, EVE] : id === 'honey' || id === 'warning' ? same({ ...EVE, look: ['evening', 'table'] }) : same(EVE);
  if (map === 'house') {
    if (id === 'flight') return [NIGHT, FLOWN];
    if (id === 'roofs' || card === 'HA12') return same({ ...FLOWN, look: [...FLOWN.look!, ...(v === 2 ? ['hatch'] : [])] });
    if (['HA09', 'HA10', 'HA11'].includes(card)) return same(NIGHT);
    if (card === 'HA08') return [HOUSE, { not: /^kat2$/, look: ['boot'] }];
    if (card === 'HA03' && !v) return [{ ...HOUSE, look: [] }, HOUSE];
    return same(card === 'HA01' || card === 'HA02' ? { ...HOUSE, look: [] } : HOUSE);
  }
  if (map === 'below') return id === 'BE07/0' || id === 'BE07/1' ? [{}, { look: ['model', 'modelwon'] }] : id === 'BE08/0' ? [{}, { look: ['model'] }]
    : id === 'BE02/3' ? [{ look: ['box'] }, { look: ['box', 'potout'] }] : id === 'BE04/1' ? [{ look: ['box', 'cracked'] }, { look: ['box', 'cracked', 'potout'] }] : id === 'BE04/0' ? [{}, { look: ['box', 'cracked'] }]
      : id === 'BE03/2' ? [{}, { look: ['boxjam'] }] : id === 'BE03/3' ? [{ look: ['boxjam'] }, { look: ['box'] }] : ['BE02/0', 'BE02/1', 'BE02/2'].includes(id) ? [{}, { look: ['box'] }] : same({});
  if (map === 'wood') {
    const shut: Setup = {}, open: Setup = { not: /^tw/ }, deep: Setup = { not: /^(tw|bush|gap)/, look: ['passed'] };
    if (id === 'freed') return [shut, open];
    if (['riddle', 'gift'].includes(id)) return same(shut);
    if (id === 'left' || id === 'right') return [open, deep];
    if (id === 'mara') return [deep, { ...deep, foes: [['mara1', 'sp.enemy.mara', 5, 4]] }];
    const hole: Setup = { ...open, objects: [['wood.pit0', 'sp.obj.pit', 6, 10, 'triggered']] };
    if (id === 'pitHelp') return [{ ...hole, heroes: [['h1', 6, 10, false]] }, { ...hole, heroes: [['h1', 6, 10]] }];
    if (id.startsWith('pit')) return [open, hole];
    return same(open);
  }
  if (map === 'slope') {
    const w = watch('2', '2');
    if (card === 'SL02') return [watch('1', '1'), watch('2', '2')];
    if (card === 'SL04') return v === 2 ? same(w) : [w, watch('rav', 'rav', [], '|crow')];
    if (card === 'SL07') return [w, watch('al', 'al', ['alarm', ...([1, 4].includes(v) ? ['pinp'] : []), ...([2, 5].includes(v) ? ['pind'] : [])])];
    if (card === 'SL05') return [w, { ...w, look: [...([2, 4].includes(v) ? ['pinp'] : []), ...([3, 4].includes(v) ? ['pind'] : [])] }];
    if (card === 'SL09') return [w, { ...w, look: [1, 2, 3].includes(v) ? ['lamp_shut'] : [] }];
    if (card === 'SL11' || card === 'SL12') return same(watch('5', '5', ['lamp_shut'], '|post'));
    if (id === 'SL01/1') return [w, { ...w, look: ['oldout'] }];
    if (id === 'SL03/2') return [w, { ...w, look: ['spare'] }];
    if (id === 'SL03/4') return [w, { ...w, look: ['roostout'] }];
    return same(w);
  }
  if (map === 'court') {
    const first: Setup = { not: /^(fed2|yav)$/ }, both: Setup = { not: /^(fed1|yav)$/ }, free: Setup = { ...both, look: ['freed'] }, yav: Setup = { not: /^fed1$/, look: ['freed'] };
    if (card === 'CO02') return [first, both];
    if (card === 'CO03') return v < 3 ? [both, free] : same(both);
    if (card === 'CO04') return [free, yav];
    if (card === 'CO05') return same(yav);
    if (card === 'CO06') return [yav, { not: /^(fed\d|cat|gate|bench)$/, look: ['freed', 'decided'] }];
    return same(first);
  }
  if (map === 'hill') {
    if (id === 'entrance') return same(HILL);
    if (id === 'H01') return [HILL, PAST];
    if (id === 'strike7a' || id === 'strike7b') return id === 'strike7a' ? [RITE(6), OVER] : same(OVER);
    if (id === 'gold') return [RITE(3), RITE(3, true)];
    if (id === 'jerk') return same(RITE(4, true));
    if (id === 'wash') return [RITE(4, true), RITE(4)];
    if (id.startsWith('look')) return same(RITE(2));
    if (id.startsWith('knock')) return same(RITE(id === 'knock' ? 5 : 1));
    return same(PAST);
  }
  if (map === 'mill') {
    if (id === 'wheel') return [{ ...MILL, look: ['drained', 'clear'] }, { ...MILL, look: ['wheel'] }];
    if (id === 'pay') return [KNOT, { not: /^(fed0|cat0)$/, look: ['wheel', 'free', 'calm'] }];
    if (id === 'release') return [CUT, { ...CUT, look: ['wheel', 'fallen', 'free', 'easing'] }];
    if (id === 'strand') return [CUT, { ...CUT, look: ['wheel', 'fallen', 'undone'], not: /^(fed0|cat0|mom|cat)$/ }];
    if (id === 'mother') return [KNOT, { not: /^(fed0|cat0|mom)$/, look: ['wheel'], foes: [['wolf1', 'sp.enemy.wolf', 20, 8]] }];
    if (id === 'lid') return [{ not: /^(fed0|cat0|mom)$/, look: ['wheel'], foes: [['wolf1', 'sp.enemy.wolf', 20, 8]] }, CUT];
    if (id === 'warn' || id === 'ta' || id === 'tb') return same(id === 'warn' ? KNOT : CUT);
    if (id === 'reveal') return same({ not: /^(fed|cat|stone|mom)$/ });
    return same(MILL);
  }
  return same({});
}

/** The gestures of the hill and the mill that are told on the board alone. */
const BOARD: [string, StoryMap, string, Record<string, unknown>, number, Setup, Setup][] = [
  ...Array.from({ length: 6 }, (_, i): [string, StoryMap, string, Record<string, unknown>, number, Setup, Setup] => [`strike${i + 1}`, 'hill', 'hill.strike', { n: i + 1 }, 1.6, RITE(i), RITE(i + 1)]),
  ['H02', 'hill', '', {}, 1.9, PAST, { not: /^(guard|pole\d|boy1|mom|yav|kat)$/ }],
  ['H03', 'hill', 'enemy.bear', {}, 2.3, HILL, { not: /^(guard|pole\d|boy2|mom|yav|kat)$/, foes: [['black1', 'sp.enemy.black1', 6, 8]], combat: true }],
  ['H10', 'hill', 'hill.call', {}, 2.4, { not: /^(guard|pole\d|boy2|mom|kat)$/ }, RITE(0)],
  ['H20', 'hill', '', {}, 1, OVER, { look: ['over'], not: /^(guard|pole\d|boy\d|mom|yav|kat)$/ }],
  ['H21', 'hill', 'hill.fall', {}, .66, OVER, BROKEN],
  ['H22', 'hill', 'hill.leave', { who: 'kat' }, 2.1, BROKEN, { look: ['over', 'fallen'], not: /^(guard|pole\d|boy\d|kat)$/ }],
  ['M11', 'mill', 'mill.water', {}, 2.52, MILL, { ...MILL, look: ['drained'] }],
  ['M12', 'mill', 'mill.trunk', {}, 2.75, { ...MILL, look: ['drained'] }, { ...MILL, look: ['drained', 'clear'] }],
  ['M15', 'mill', 'mill.jam', {}, 2.9, { ...MILL, look: ['drained'] }, { ...MILL, look: ['jammed'] }],
  ['M14', 'mill', '', {}, 4, KNOT, { not: /^(fed0|cat0)$/, look: ['wheel', 'free', 'calm'] }],
];
const KEYS: Record<string, Record<string, unknown>> = { keysFirst: { phase: 'given', from: 'pool', to: 'cat' }, keysDirect: { phase: 'passed', from: 'cat', to: 'fed' }, keysVia: { phase: 'passed', from: 'cat', to: 'fed', via: 'pool' }, keysDoor: { phase: 'door', from: 'cat' } };

export function cases(): Case[] {
  const out: Case[] = [];
  for (const [id, s] of Object.entries(SHOWS)) {
    const [before, after] = setup(id), line = (params: Record<string, unknown>, tag = '', d = s.d): Case => ({ id: id + tag, map: s.map, fx: s.mode === 'ending' ? 'sp.dawn' : 'sp.show', params: { show: id, ...params }, before, after, d });
    if (s.mode === 'ending') for (let i = 0; i < s.lines!; i++) out.push(line({ line: i }, `#${i}`, s.d / s.lines!));
    else if (id === 'BE06/0') for (const order of ['z', 'zs', 'zsd', 'dczs'].slice(0, 4)) out.push(line({ order }, `:${order}`));
    else if (id === 'BE07/0' || id === 'BE08/0') out.push(line({ order: id === 'BE07/0' ? 'zsd' : 'czd' }));
    else if (id in KEYS) out.push({ ...line({}), fx: 'mill.serve', params: KEYS[id] });
    else if (id === 'wheel') out.push({ ...line({}), fx: 'mill.start', params: {} }, { ...line({}, ':forced'), fx: 'mill.start', params: {}, before: { ...MILL, look: ['clear'] } });
    else out.push(line(id === 'HA11/0' ? { from: 0, to: 1.25 } : {}));
  }
  for (const [id, map, fx, params, d, before, after] of BOARD) out.push({ id, map, fx, params, before, after, d });
  return out;
}
