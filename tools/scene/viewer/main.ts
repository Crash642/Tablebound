/** B5: every show of the game on one page, by the very layers the game uses, on looks written by hand (`states.ts`).
 * A tool beside the game: it is built apart and nothing of it is in the client. */
import type { SceneInit, SceneLayer } from '../../../frontend/src/game/scene/api';
import { sceneState } from '../../../frontend/src/game/scene/cues';
import type { GameView } from '../../../frontend/src/game/types';
import { witches } from '../../../frontend/src/game/scene/witches';
import { heldPictures } from '../../../frontend/src/game/scene/witches/bank';
import { MAP_IDS } from '../../../frontend/src/game/scene/witches/maps';
import { loseStage } from '../../../frontend/src/game/scene/witches/stage';
import { cases, stateOf, type Case } from './states';

const T0 = 100000;                               // the moment a show begins, ms of the clock the layers are told
const out = document.querySelector<HTMLCanvasElement>('#field')!, g = out.getContext('2d')!;
const list = cases();
interface Open { c: Case; ground: SceneLayer | null; over: SceneLayer | null; at: number }
let open: Open | null = null;
let real: { map: string; ground: SceneLayer } | null = null;
const FACTS = ['evening', 'table', 'down', 'gate', 'boot', 'night', 'flew', 'hatch', 'ritual', 'gold', 'over', 'fallen', 'drained', 'clear', 'wheel', 'jammed', 'free', 'calm', 'easing', 'undone', 'freed', 'decided', 'alarm', 'pinp', 'pind', 'passed'];

async function show(c: Case, audience: SceneInit['audience'] = 'public', told = true): Promise<Open> {
  open?.ground?.dispose();
  open?.over?.dispose();
  const init = (): SceneInit => ({ scene: c.map, map: MAP_IDS[c.map], audience, still: false, surface: { w: 1568, h: 1120, cell: 112, px: 1, cols: 14, rows: 10 }, redraw: () => undefined, renew: () => undefined, coming: () => false });
  const [ground, over] = witches().map((f) => f(init())), layers = [ground, over].filter((l): l is SceneLayer => !!l);
  const mine: Open = open = { c, ground, over, at: 0 };
  const line = { play: 'v1', channel: 'pause' as const, choice: false, cues: c.fx ? [{ id: 'v', fx: c.fx, params: c.params }] : [] };
  const before = stateOf(c.map, c.before);
  for (const l of layers) l.state(before);
  await Promise.all(layers.map((l) => l.ready));
  if (open !== mine) return mine;
  for (const l of layers) l.frame({ now: T0 - 16, dt: 16 });
  for (const l of layers) l.state(stateOf(c.map, c.after, [line]));
  if (c.fx && told) for (const l of layers) l.play({ play: 'v1', key: null, channel: 'pause', id: 'v', fx: c.fx, params: c.params, start: T0 }, before);
  return mine;
}
/** Draws the moment `t` (seconds since the signal): only ever forward within one opening. */
function draw(o: Open, t: number, lines = true): void {
  o.at = t;
  g.clearRect(0, 0, 1568, 1120);
  for (const l of [o.ground, o.over]) { const p = l?.frame({ now: T0 + t * 1000, dt: 16 }); if (p) g.drawImage(p, 0, 0, 1568, 1120); }
  if (lines && grid.checked) {
    const u = ['wood', 'slope', 'mill'].includes(o.c.map) ? 56 : 112;
    g.strokeStyle = 'rgba(255,255,255,.18)';
    for (let x = u; x < 1568; x += u) { g.beginPath(); g.moveTo(x, 0); g.lineTo(x, 1120); g.stroke(); }
    for (let y = u; y < 1120; y += u) { g.beginPath(); g.moveTo(0, y); g.lineTo(1568, y); g.stroke(); }
  }
}

const box = document.querySelector<HTMLSelectElement>('#shows')!, time = document.querySelector<HTMLInputElement>('#time')!, label = document.querySelector('#label')!;
const grid = document.querySelector<HTMLInputElement>('#grid')!, rate = document.querySelector<HTMLSelectElement>('#rate')!, who = document.querySelector<HTMLSelectElement>('#who')!;
const NAMES: Record<string, string> = { fair: 'Свадьба', house: 'Хата', below: 'Подполье', wood: 'Лес', slope: 'Склон', hill: 'Лысая гора', court: 'Двор', mill: 'Мельница', dawn: 'Рассвет' };
for (const [map, name] of Object.entries(NAMES)) {
  const group = Object.assign(document.createElement('optgroup'), { label: name });
  list.forEach((c, i) => { if (c.map === map) group.append(Object.assign(document.createElement('option'), { value: String(i), textContent: c.id })); });
  box.append(group);
}
let playing = false, began = 0;
const tell = () => { if (open) label.textContent = `${open.c.id} · ${open.at.toFixed(2)} с из ${open.c.d.toFixed(2)}`; };
async function choose(i: number, play: boolean): Promise<void> {
  playing = false;
  const o = await show(list[i], who.value as SceneInit['audience']);
  time.max = String(o.c.d + .6);
  time.value = '0';
  draw(o, 0);
  tell();
  if (play) { playing = true; began = performance.now(); requestAnimationFrame(tick); }
}
function tick(now: number): void {
  if (!playing || !open) return;
  const t = ((now - began) / 1000) * Number(rate.value);
  draw(open, Math.min(t, open.c.d + 6));
  time.value = String(Math.min(t, open.c.d + .6));
  tell();
  if (t < open.c.d + 6) requestAnimationFrame(tick); else playing = false;
}
box.onchange = () => { void choose(Number(box.value), true); };
who.onchange = () => { void choose(Number(box.value), true); };
document.querySelector<HTMLButtonElement>('#play')!.onclick = () => { void choose(Number(box.value), true); };
time.oninput = () => { void (async () => { const t = Number(time.value); playing = false; if (open && t < open.at) await show(open.c, who.value as SceneInit['audience']); if (open) { draw(open, t); tell(); } })(); };

/** For the checks (a script asks for frames by the name of a show). */
Object.assign(window, { viewer: {
  list: list.map(({ id, map, d }) => ({ id, map, d })),
  open: async (id: string, audience: SceneInit['audience'] = 'public', told = true) => { playing = false; const c = list.find((x) => x.id === id); if (!c) throw new Error(id); await show(c, audience, told); return c.d; },
  draw: (t: number, lines = false) => { draw(open!, t, lines); return { figures: open!.ground?.covers?.figures?.length ?? 0, things: open!.ground?.covers?.things?.length ?? 0 }; },
  shot: (w = 392) => { const c = Object.assign(document.createElement('canvas'), { width: w, height: Math.round(w * 1120 / 1568) }); c.getContext('2d')!.drawImage(out, 0, 0, c.width, c.height); return c.toDataURL('image/webp', .86); },
  use: () => Object.fromEntries(Object.entries(window.tbB5Use ?? {}).map(([k, v]) => [k, [...v].sort()])),
  /** Every open look the data could come to, by chance and more: which pictures a map may ever ask for. */
  fuzz: async (map: Case['map'], n: number) => {
    let r = 7;
    const chance = () => (r = (r * 48271) % 2147483647) / 2147483647, full = stateOf(map, {}), words = [...new Set(list.filter((c) => c.map === map).flatMap((c) => [...(c.before.look ?? []), ...(c.after.look ?? [])]).concat(FACTS))];
    const foes = list.filter((c) => c.map === map).flatMap((c) => [...(c.before.foes ?? []), ...(c.after.foes ?? [])]);
    const c: Case = { id: 'fuzz', map, fx: '', params: {}, before: {}, after: {}, d: 1 }, o = await show(c);
    for (let i = 0; i < n; i++) {
      const s = stateOf(map, { look: words.filter(() => chance() < .3), foes: foes.filter(() => chance() < .3), combat: chance() < .3 });
      s.npcs = full.npcs.filter(() => chance() < .55);
      o.ground?.state(s);
      for (let k = 0; k < 3; k++) o.ground?.frame({ now: T0 + i * 1700 + k * 430, dt: 16 });
    }
    return n;
  },
  /** Of a real open look of the game: whom the map covers and how much of the picture is theirs. A covered token nobody drew is lost. */
  drawn: async (view: GameView) => {
    const s = sceneState(view, true, 'public')!, map = s.scene.id as Case['map'], still = !real || real.map !== map;
    if (still) {
      real?.ground.dispose();
      const ground = witches()[0]({ scene: map, map: s.scene.map, audience: 'public', still: true, surface: { w: 1568, h: 1120, cell: 112, px: 1, cols: 14, rows: 10 }, redraw: () => undefined, renew: () => undefined, coming: () => false })!;
      real = { map, ground };
      ground.state(s);
      await ground.ready;
    }
    const { ground } = real!, unit = ['wood', 'slope', 'mill'].includes(map) ? 56 : 112, small = document.createElement('canvas'), k = .5;
    small.width = 1568 * k; small.height = 1120 * k;
    const q = small.getContext('2d', { willReadFrequently: true })!;
    const pixels = (x: typeof s) => { ground.state(x); const p = ground.frame({ now: T0, dt: 16 }) as CanvasImageSource; q.clearRect(0, 0, small.width, small.height); q.drawImage(p, 0, 0, small.width, small.height); return q.getImageData(0, 0, small.width, small.height).data; };
    const all = pixels(s), pic = small.toDataURL('image/webp', .9), who = [...(ground.covers?.figures ?? [])], out: [string, number][] = [];
    for (const id of who) {
      const n = [...s.npcs, ...s.enemies].find((x) => x.id === id);
      if (!n) { out.push([id, -1]); continue; }
      const less = pixels({ ...s, npcs: s.npcs.filter((x) => x.id !== id), enemies: s.enemies.filter((x) => x.id !== id) }), cx = (n.x + .5) * unit * k, cy = (n.y + .5) * unit * k, r = 1.7 * 112 * k;
      let c = 0;
      for (let y = Math.max(0, Math.round(cy - r)); y < Math.min(small.height, cy + r); y++) for (let x = Math.max(0, Math.round(cx - r)); x < Math.min(small.width, cx + r); x++) { const i = 4 * (y * small.width + x); if (Math.abs(all[i] - less[i]) + Math.abs(all[i + 1] - less[i + 1]) + Math.abs(all[i + 2] - less[i + 2]) > 36) c++; }
      out.push([id, c]);
    }
    const covered = new Set(who), bare = s.npcs.filter((n) => n.alive && !covered.has(n.id)).map((n) => n.id);
    return { map, look: s.scene.look, out, bare, pic };
  },
  held: heldPictures, lose: loseStage,
} });
void choose(Number(box.value), false);
