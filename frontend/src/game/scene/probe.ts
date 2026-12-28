/**
 * B4: two plain pictures that prove the way from an event of the game to the table. They are not art: whoever draws the
 * scene takes their place (`packs.ts`), and nothing of them is loaded while B4 is off.
 *
 * `pulse` — Canvas 2D: a short ring for every action, a turning cross where the look says that a wheel turns.
 * `glow`  — WebGL2 on a canvas of its own: a patch of light that goes round the map and fades to nothing at its edge.
 */
import type { SceneAction, SceneFactory, SceneInit, SceneState, Surface } from './api';

/** What the panel of the tests may ask of the probes: marks on known cells, a break, figures drawn by the probe, a lost
 * graphics context (it comes back a second later). */
export interface Asked { marks?: '' | '2d' | 'gl'; fail?: boolean; cover?: boolean; lose?: true }
export const probe = { marks: '' as '' | '2d' | 'gl', fail: false, cover: false };
const alive = new Set<{ redraw(): void; lose?(): void }>();
export function ask({ lose, ...set }: Asked): void {
  Object.assign(probe, set);
  for (const x of [...alive]) {
    x.redraw();
    if (lose) x.lose?.();
  }
}

const PULSE_MS = 900;
const TURN_MS = 6000;
const ROUND_MS = 9000;

/** The open cell nearest to (x, y), without those of `but`; the cell itself when the map closes nothing. */
function nearest(explored: readonly string[], x: number, y: number, but: readonly [number, number][] = []): [number, number] {
  let best: [number, number] = [Math.floor(x), Math.floor(y)], far = Infinity;
  explored.forEach((row, j) => [...row].forEach((c, i) => {
    const d = (i - x) ** 2 + (j - y) ** 2;
    if (c === '1' && d < far && !but.some(([a, b]) => a === i && b === j)) { far = d; best = [i, j]; }
  }));
  return best;
}

/** Five open cells to measure by: the middle and four towards the corners, no two alike in either direction on an open map. */
export function markCells(explored: readonly string[], cols: number, rows: number): [number, number][] {
  const out: [number, number][] = [];
  for (const [x, y] of [[Math.floor(cols / 2), Math.floor(rows / 2)], [1, 1], [cols - 3, 2], [cols - 2, rows - 2], [2, rows - 3]]) out.push(nearest(explored, x, y, out));
  return out;
}

/** Where an action without a place is shown: the open cell nearest to the middle of the map. */
export function middle(explored: readonly string[], cols: number, rows: number): [number, number] {
  return explored.length ? nearest(explored, cols / 2 - .5, rows / 2 - .5) : [Math.floor(cols / 2), Math.floor(rows / 2)];
}

/** The colour says which effect with which params: two different ones never look the same in a row. */
export function hue(a: Pick<SceneAction, 'fx' | 'params'>): number {
  let h = 7;
  for (const c of a.fx + JSON.stringify(a.params)) h = (h * 31 + c.charCodeAt(0)) % 360;
  return h;
}

function canvas2d(s: Surface): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const c = document.createElement('canvas');
  c.width = s.w;
  c.height = s.h;
  return [c, c.getContext('2d')!];
}

const wheelOf = (s: SceneState) => (s.scene.stage.params.wheel === 'turning' ? s.npcs.find((n) => n.id.endsWith('.wheel')) : undefined);

export const pulse: SceneFactory = (init: SceneInit) => {
  let surface = init.surface, look: SceneState | null = null, going: SceneAction[] = [];
  const [c, g] = canvas2d(surface), me = { redraw: init.redraw };
  alive.add(me);
  const at = (a: SceneAction): [number, number] => {
    if (a.x != null && a.y != null) return [a.x, a.y];
    return middle(look?.explored ?? [], surface.cols, surface.rows);
  };
  return {
    get covers() { return probe.cover ? { figures: (look?.npcs ?? []).map((n) => n.id) } : undefined; },
    resize(s) { surface = s; c.width = s.w; c.height = s.h; },
    state(s) { look = s; },
    play(a) {
      if (!/^(hill|mill|enemy|probe)\./.test(a.fx)) return false;
      going.push(a);
      return true;
    },
    frame({ now }) {
      if (probe.fail) throw new Error('probe: broken on purpose');
      const { cell, px } = surface;
      g.clearRect(0, 0, c.width, c.height);
      const wheel = look && wheelOf(look);
      if (wheel) {
        g.save();
        g.translate((wheel.x + .5) * cell, (wheel.y + .5) * cell);
        g.rotate(((now % TURN_MS) / TURN_MS) * Math.PI * 2);
        g.strokeStyle = 'rgba(120, 230, 255, .9)';
        g.lineWidth = 4 * px;
        g.beginPath();
        for (const [x, y] of [[1, 0], [0, 1]]) { g.moveTo(-x * cell, -y * cell); g.lineTo(x * cell, y * cell); }
        g.stroke();
        g.restore();
      }
      if (probe.cover) for (const n of look?.npcs ?? []) {
        g.fillStyle = '#e8e8e8';
        g.fillRect((n.x + .25) * cell, (n.y + .25) * cell, cell * .5, cell * .5);
      }
      going = going.filter((a) => now - a.start < PULSE_MS);
      for (const a of going) {
        const k = Math.max(0, (now - a.start) / PULSE_MS), [x, y] = at(a), n = Number(a.params.n) || 0, color = `hsla(${hue(a)}, 95%, 62%, ${1 - k})`;
        g.strokeStyle = color;
        g.lineWidth = 6 * px;
        g.beginPath();
        g.arc((x + .5) * cell, (y + .5) * cell, cell * (.3 + 1.7 * k), 0, Math.PI * 2);
        g.stroke();
        for (let i = 0; i < n; i++) {             // `n` of the params: so many dots on the ring
          const t = (i / n) * Math.PI * 2 - Math.PI / 2, r = cell * (.6 + 1.7 * k);
          g.fillStyle = color;
          g.beginPath();
          g.arc((x + .5) * cell + Math.cos(t) * r, (y + .5) * cell + Math.sin(t) * r, 5 * px, 0, Math.PI * 2);
          g.fill();
        }
      }
      if (probe.marks === '2d') for (const [x, y] of markCells(look?.explored ?? [], surface.cols, surface.rows)) {
        g.fillStyle = '#ff00ff';
        g.beginPath();
        g.arc((x + .5) * cell, (y + .5) * cell, cell * .2, 0, Math.PI * 2);
        g.fill();
      }
      return c;
    },
    moving: () => going.length > 0 || !!(look && wheelOf(look)),
    dispose() { going = []; alive.delete(me); },
  };
};

const VS = `#version 300 es
in vec2 a;
void main() { gl_Position = vec4(a, 0., 1.); }`;
// The colour goes out already multiplied by its own transparency: the browser lays a WebGL canvas over a picture that way,
// and a colour that is not multiplied gives a dark or a bright rim.
const FS = `#version 300 es
precision highp float;
uniform vec2 size;      // of the picture, px
uniform vec2 at;        // middle of the light, px, y down
uniform float radius;
uniform vec2 marks[5];
uniform float mark;     // radius of the marks, 0 = the light
out vec4 o;
void main() {
  vec2 p = vec2(gl_FragCoord.x, size.y - gl_FragCoord.y);
  if (mark > 0.) {
    float m = 0.;
    for (int i = 0; i < 5; i++) m = max(m, 1. - smoothstep(mark - 1., mark + 1., distance(p, marks[i])));
    o = vec4(0., m, m, m);
    return;
  }
  float k = clamp(1. - distance(p, at) / radius, 0., 1.);
  float alpha = .6 * k * k * (3. - 2. * k);
  o = vec4(vec3(1., .86, .5) * alpha, alpha);
}`;

export const glow: SceneFactory = (init: SceneInit) => {
  let surface = init.surface, explored: readonly string[] = [];
  const c = document.createElement('canvas');
  c.width = surface.w;
  c.height = surface.h;
  const gl = c.getContext('webgl2', { alpha: true, premultipliedAlpha: true, antialias: false });
  if (!gl) return null;                                    // no WebGL2 on this computer: the scene goes without the light
  const p = gl.createProgram()!;
  for (const [type, src] of [[gl.VERTEX_SHADER, VS], [gl.FRAGMENT_SHADER, FS]] as const) {
    const s = gl.createShader(type)!;
    gl.shaderSource(s, src);
    gl.compileShader(s);
    gl.attachShader(p, s);
  }
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) || 'glow: the program does not link');
  gl.useProgram(p);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const a = gl.getAttribLocation(p, 'a');
  gl.enableVertexAttribArray(a);
  gl.vertexAttribPointer(a, 2, gl.FLOAT, false, 0, 0);
  const u = (n: string) => gl.getUniformLocation(p, n);
  const [size, at, radius, marks, mark] = ['size', 'at', 'radius', 'marks', 'mark'].map(u);
  const ext = gl.getExtension('WEBGL_lose_context');
  const me = { redraw: init.redraw, lose: () => { ext?.loseContext(); window.setTimeout(() => ext?.restoreContext(), 1000); } };
  alive.add(me);
  return {
    resize(s) { surface = s; c.width = s.w; c.height = s.h; },
    state(s) { explored = s.explored; },
    play: () => false,
    frame({ now }) {
      const { w, h, cell, cols, rows } = surface, t = ((now % ROUND_MS) / ROUND_MS) * Math.PI * 2;
      gl.viewport(0, 0, w, h);
      gl.uniform2f(size, w, h);
      gl.uniform2f(at, w * (.5 + .3 * Math.cos(t)), h * (.5 + .3 * Math.sin(t)));
      gl.uniform1f(radius, cell * 2.6);
      gl.uniform2fv(marks, markCells(explored, cols, rows).flatMap(([x, y]) => [(x + .5) * cell, (y + .5) * cell]));
      gl.uniform1f(mark, probe.marks === 'gl' ? cell * .2 : 0);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      return c;
    },
    moving: () => true,
    dispose() { alive.delete(me); gl.deleteProgram(p); },
  };
};
