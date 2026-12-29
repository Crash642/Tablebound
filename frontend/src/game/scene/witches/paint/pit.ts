/**
 * B5: a wolf pit from straight above. The hero who fell stands on the very cell, so the hole is wider than a token: the
 * dark, the crumbling edge and the broken brushwood are seen around it. Drawn only for a pit the players have met.
 */
export type Pit = 'pitFall' | 'pitSafe' | 'pitHelp';
type G = CanvasRenderingContext2D;
const ease = (t: number, a: number, b: number) => { const x = Math.max(0, Math.min(1, (t - a) / (b - a))); return x * x * (3 - 2 * x); };
const rnd = (n: number) => { const x = Math.sin(n * 91.7 + 13.1) * 43758.5453; return x - Math.floor(x); };
const HOLE = 35, STICKS = 13;

function blob(g: G, r: number, seed: number, k = 1): void {
  g.beginPath();
  for (let i = 0; i <= 26; i++) {
    const a = (i / 26) * Math.PI * 2, w = r * (1 + .07 * Math.sin(a * 3 + seed) + .05 * Math.sin(a * 7 + seed * 2)) * k;
    if (i) g.lineTo(Math.cos(a) * w, Math.sin(a) * w * .94); else g.moveTo(Math.cos(a) * w, Math.sin(a) * w * .94);
  }
  g.closePath();
}

/** a stick lit from the upper left, with its own shadow, thick at the butt and splintered at the broken end */
function stick(g: G, x1: number, y1: number, x2: number, y2: number, w: number, tone: number, alpha = 1): void {
  const dx = x2 - x1, dy = y2 - y1, d = Math.hypot(dx, dy) || 1, nx = -dy / d, ny = dx / d, bow = (rnd(tone * 3.7 + 1) - .5) * 5, split = .16 + .12 * rnd(tone * 5.1);
  const body = (ox: number, oy: number, k: number) => {
    const at = (u: number, s: number): [number, number] => [x1 + dx * u + nx * (s * k + bow * Math.sin(u * Math.PI)) + ox, y1 + dy * u + ny * (s * k + bow * Math.sin(u * Math.PI)) + oy];
    g.beginPath();
    for (const [i, p] of [at(0, w * .5), at(.45, w * .46), at(1 - split, w * .4), at(1, w * .16), at(1 - split * .5, 0), at(1 + split * .3, -w * .2), at(1 - split * .8, -w * .4), at(.45, -w * .46), at(0, -w * .5)].entries()) if (i) g.lineTo(...p); else g.moveTo(...p);
    g.closePath();
    g.fill();
  };
  g.globalAlpha = alpha;
  g.fillStyle = 'rgba(3,7,9,.6)';
  body(2.4, 3.6, 1.15);
  g.fillStyle = ['#3f2d1f', '#4c3522', '#38301f', '#453a2b'][tone % 4];
  body(0, 0, 1);
  g.fillStyle = ['#7d5d3b', '#8d6a42', '#6a5f40', '#82745a'][tone % 4];
  body(-.5, -.8, .5);
  g.globalAlpha = 1;
}

/** `age` seconds since it opened before this screen, null for a pit that was open already. */
export function drawPit(g: G, x: number, y: number, how: Pit, age: number | null, brush: CanvasImageSource | undefined): void {
  const seed = x * .37 + y * .11, t = age ?? 99, open = ease(t, .1, .42), settle = ease(t, .3, 1.1);
  if (open <= 0) return;
  g.save();
  g.translate(x, y);
  // earth thrown up around the edge
  const rim = g.createRadialGradient(0, 0, HOLE * .8, 0, 0, HOLE * 1.62);
  rim.addColorStop(0, `rgba(44,31,21,${.95 * open})`);
  rim.addColorStop(.45, `rgba(62,45,30,${.7 * open})`);
  rim.addColorStop(1, 'rgba(40,34,26,0)');
  g.fillStyle = rim;
  blob(g, HOLE * 1.62, seed);
  g.fill();
  // brushwood that still lies around the hole
  if (brush) {
    g.save();
    g.beginPath();
    g.rect(-90, -90, 180, 180);
    g.ellipse(0, 0, HOLE * .97, HOLE * .92, 0, 0, Math.PI * 2, true);
    g.clip('evenodd');
    g.globalAlpha = .9 * open;
    g.rotate(seed % 3);
    g.drawImage(brush, -64, -50, 128, 100);
    g.restore();
  }
  // the hole: earth walls, then the dark
  g.save();
  g.scale(.55 + .45 * open, .55 + .45 * open);
  const wall = g.createRadialGradient(5, 8, HOLE * .2, 0, 0, HOLE * 1.05);
  wall.addColorStop(0, '#020405');
  wall.addColorStop(.62, '#070a0c');
  wall.addColorStop(.84, '#21170f');
  wall.addColorStop(1, '#4a3421');
  g.fillStyle = wall;
  blob(g, HOLE, seed);
  g.fill();
  g.strokeStyle = 'rgba(141,108,70,.5)';
  g.lineWidth = 1.4;
  g.stroke();
  g.restore();
  // the snapped cover: butts stick out over the edge, broken ends hang into the hole
  for (let i = 0; i < STICKS; i++) {
    const a = ((i + .7 * rnd(i + seed)) / STICKS) * Math.PI * 2, out = HOLE * (1.12 + .52 * rnd(i * 3 + seed)), into = HOLE * (.98 - .42 * rnd(i * 5 + seed) * settle), lean = (rnd(i * 7 + seed) - .5) * .8;
    stick(g, Math.cos(a) * out, Math.sin(a) * out * .94, Math.cos(a + lean * settle) * into, Math.sin(a + lean * settle) * into * .94, 3.6 + 3.4 * rnd(i * 11 + 2), i + 2 * Math.floor(rnd(i) * 2));
  }
  // held on the edge: the half of the cover that did not give way
  if (how === 'pitSafe') for (let j = 0; j < 4; j++) stick(g, -HOLE * (1.42 - .1 * rnd(j)), -HOLE * .9 + j * 9.5, HOLE * (1.4 - .3 * j * rnd(j + 4)), -HOLE * (1.04 - .1 * rnd(j + 2)) + j * 10, 7, j + 1, open);
  // helped out: a long pole over the edge
  if (how === 'pitHelp') { const u = ease(t, .5, 1.3); stick(g, 58 + 26 * (1 - u), 50 + 24 * (1 - u), 8 + 40 * (1 - u), 6 + 38 * (1 - u), 7, 1, u); }
  // what flies up at the moment itself
  if (age !== null && age < 1.9) {
    for (let i = 0; i < 22; i++) {
      const a = rnd(i * 2 + 5) * Math.PI * 2, u = ease(age, .1, .75 + .5 * rnd(i)), r = HOLE * .7 + u * (26 + 34 * rnd(i * 9)), fade = 1 - ease(age, 1, 1.9);
      g.save();
      g.globalAlpha = open * fade;
      g.translate(Math.cos(a) * r, Math.sin(a) * r - 10 * Math.sin(u * Math.PI));
      g.rotate(a * 3 + u * 4);
      g.fillStyle = ['#a8652b', '#c98a3a', '#6d5a34', '#4d3826'][i % 4];
      g.beginPath();
      if (i % 4 < 3) g.ellipse(0, 0, 4.6, 2.1, 0, 0, Math.PI * 2); else g.rect(-3.5, -1.2, 7, 2.4);
      g.fill();
      g.restore();
    }
    const puff = ease(age, .12, .5) * (1 - ease(age, .6, 1.7));
    if (puff > 0) {
      const r = HOLE * (1.2 + 1.1 * ease(age, .12, 1.3)), dust = g.createRadialGradient(0, 0, r * .35, 0, 0, r);
      dust.addColorStop(0, 'rgba(150,132,104,0)');
      dust.addColorStop(.6, `rgba(150,132,104,${.42 * puff})`);
      dust.addColorStop(1, 'rgba(150,132,104,0)');
      g.fillStyle = dust;
      g.beginPath();
      g.arc(0, 0, r, 0, Math.PI * 2);
      g.fill();
    }
  }
  g.restore();
}
