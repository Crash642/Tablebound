/** B5.4: a show the server has sent is a picture, not only a line in a journal. Every show of every map is drawn here from its first moment to its last;
 * whatever a painter trips over fails (the ribbon of the wood was announced and never seen: a name of the engine was hidden by a local one). */
import { readFileSync } from 'node:fs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { SceneState } from '../src/game/scene/api';
import { gestureOf } from '../src/game/scene/witches/gesture';
import { Look } from '../src/game/scene/witches/look';
import { fairPainter } from '../src/game/scene/witches/paint/fair';
import { fieldPainter } from '../src/game/scene/witches/paint/field';
import { grovePainter } from '../src/game/scene/witches/paint/grove';
import { roomsPainter } from '../src/game/scene/witches/paint/rooms';
import type { Painter, Slots } from '../src/game/scene/witches/paint/painter';
import { partOf, SHOWS } from '../src/game/scene/witches/shows';

let laid = 0;
const pen = (): unknown => new Proxy({ canvas: { width: 1568, height: 1120 }, getTransform: () => ({ a: 1, b: 0, c: 0, d: 1, e: 0, f: 0, transformPoint: (p: unknown) => p }), measureText: () => ({ width: 10 }), getImageData: () => ({ data: new Uint8ClampedArray(4) }) } as Record<string, unknown>, {
  get: (t, k: string) => t[k] ?? (/^create/.test(k) ? () => ({ addColorStop() {}, setTransform() {} }) : () => { if (/^(drawImage|fill|stroke)$/.test(k)) laid++; }),
  set: (t, k: string, v) => { t[k] = v; return true; },
});
/** the water of the mill is drawn by WebGL: every question about it is answered with yes */
const gl = (): unknown => new Proxy({}, { get: (_, k: string) => (/^create|^get(Uniform|Attrib)/.test(k) ? () => ({}) : /^get|^check/.test(k) ? () => true : /^[A-Z_\d]+$/.test(k) ? k : () => undefined) });
const sheet = () => { const p = pen(), w = gl(); return { width: 1568, height: 1120, addEventListener() {}, removeEventListener() {}, getContext: (kind: string) => (kind === '2d' ? p : w) } as unknown as HTMLCanvasElement; };
const images = new Proxy({}, { get: (_, name) => ({ name: String(name), width: 640, height: 621 }), has: () => true });
const bank = { images, close() {} } as never;
beforeEach(() => { vi.stubGlobal('document', { createElement: sheet }); vi.stubGlobal('OffscreenCanvas', class { getContext() { return pen(); } }); vi.stubGlobal('Path2D', class {}); vi.stubGlobal('ImageData', class { data: Uint8ClampedArray; constructor(public width: number, public height: number) { this.data = new Uint8ClampedArray(width * height * 4); } }); });
afterEach(() => { vi.unstubAllGlobals(); });

type Scene = { id: string; placements: { id: string; ref: string; cell?: { x: number; y: number } }[] };
const story = JSON.parse(readFileSync(new URL('../../backend/content/campaigns/witches_spoon/campaign.json', import.meta.url), 'utf8')) as { scenes: Scene[] };
const PAINTERS: Record<string, (slots: Slots) => Painter> = {
  fair: (s) => fairPainter(sheet(), bank, false, s), wood: () => grovePainter(sheet(), bank, false),
  hill: (s) => fieldPainter('hill', sheet(), bank, false, s, {} as never), mill: (s) => fieldPainter('mill', sheet(), bank, false, s),
  ...Object.fromEntries((['house', 'below', 'slope', 'court'] as const).map((m) => [m, (s: Slots) => roomsPainter(m, sheet(), bank, false, s)])),
};
const none: Slots = { has: () => false, lay: () => null, price: () => 0, close() {} };
const everybody = (id: string): SceneState => ({
  scene: { id, map: '', look: [], ambience: [], stage: { params: {}, pieces: [] } }, explored: [], combat: false, heroes: [{ id: 'h1', ref: 'x', x: 3, y: 3, alive: true }], stand: [[3, 3]], enemies: [], objects: [], exits: [],
  npcs: story.scenes.find((s) => s.id === id)!.placements.filter((p) => p.cell && p.ref.startsWith('sp.npc.')).map((p) => ({ id: p.id, ref: p.ref, x: p.cell!.x, y: p.cell!.y, alive: true })),
}) as unknown as SceneState;

type Cue = { fx: string; params?: Record<string, unknown> };
const cues = Object.values((JSON.parse(readFileSync(new URL('../../tools/scene/stage/witches_spoon/stage.json', import.meta.url), 'utf8')) as { cues: Record<string, Cue[]> }).cues).flat();
const asked = [...new Map([...cues, ...Object.keys(SHOWS).map((show): Cue => ({ fx: 'sp.show', params: { show } }))].map((c) => [JSON.stringify([c.fx, c.params ?? {}]), { fx: c.fx, params: c.params ?? {} }])).entries()];
const placeOf = (c: Cue): string => partOf(c as never)?.show.map ?? (c.fx.startsWith('mill') || c.fx === 'enemy.wolf' ? 'mill' : 'hill');

describe('every show of the tale', () => {
  it.each(asked.filter(([, c]) => placeOf(c) in PAINTERS))('%s is drawn from its beginning to its end', (_, cue) => {
    const place = placeOf(cue), s = everybody(place), part = partOf(cue as never);
    if (cue.fx.startsWith('sp.') && !part) return;                    // an ending is told by its own lines, over the board
    for (const quiet of [false, true]) {
      const paint = PAINTERS[place](none), g = gestureOf({ play: 'p', id: 'a', key: 'k', channel: 'pause', start: 1000, ...cue } as never, part, s, quiet), long = Math.max(g.d, .3) * 1000;
      laid = 0;
      for (let i = 0; i <= 12; i++) { const now = 1000 + long * i / 12; paint.draw({ look: new Look(s), now, T: now / 1000, going: [g], quiet, still: false }); }
      expect(laid).toBeGreaterThan(0);
    }
  });
});
