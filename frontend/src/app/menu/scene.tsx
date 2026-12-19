/**
 * The main-menu panorama of the approved D0 reference (TABLEBOUND_D0_main_menu_FINAL), carried over as the owner's
 * mock-up: the night sky with stars and the moon, three aurora curtains (green, blue, violet), snow-edged mountains,
 * a lake, a winding trail, pines, and the rocky overlook on the left with two travellers at a campfire.
 *
 * The reference repaints a canvas ~25 times a second. Here the drawing is static and only CSS animates it
 * (transform / opacity, no JS loop, nothing follows the cursor):
 * - sky, terrain and the camp are SVG built from the reference's own coordinates (same seeded generator, so the
 *   stars, embers and trees stand where they stand in the reference);
 * - each aurora curtain is painted ONCE into a small canvas at two moments of the reference's wave, and the two
 *   cross-fade while the curtain drifts — the shimmer without repainting anything;
 * - the panorama stretches over the screen the way the reference stretches it (1440×900 → the window, +2.8%);
 *   the camp keeps its proportions and stands at a quarter of the width, level with the middle of the menu.
 * Reduced motion stops every animation (menu.css).
 */
import { useEffect, useMemo, useRef } from 'react';

const BW = 1440;
const BH = 900;
const TAU = Math.PI * 2;

/** The reference's generator (seed 812): stars, then embers, then trees — the same order, the same values. */
function referenceRandom() {
  let seed = 812;
  const rand = () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  };
  const stars = Array.from({ length: 250 }, () => ({ x: rand() * BW, y: rand() * 490, r: 0.4 + rand() * 1.32, s: rand() * TAU, a: 0.24 + rand() * 0.65 }));
  const embers = Array.from({ length: 28 }, () => ({ p: rand(), x: (rand() - 0.5) * 23, h: 55 + rand() * 120, drift: (rand() - 0.5) * 55, r: 0.65 + rand() * 1.8, d: 2.1 + rand() * 2.5 }));
  const trees = Array.from({ length: 25 }, (_, i) => ({ x: i < 13 ? rand() * 155 : 570 + rand() * 150, y: 628 + rand() * 170, h: 43 + rand() * 115, d: 0.6 + rand() * 0.4 }));
  return { stars, embers, trees };
}

const poly = (pts: number[][]) => `M${pts.map((p) => `${p[0]} ${p[1]}`).join('L')}Z`;

/** The reference's pine: a trunk and four stacked triangles. */
function pine(x: number, y: number, h: number): string {
  let d = `M${x - h * 0.027} ${y - h * 0.23}h${h * 0.054}v${h * 0.25}h${-h * 0.054}Z`;
  for (let j = 0; j < 4; j++) {
    const top = y - h + j * h * 0.17;
    const wide = h * (0.12 + j * 0.045);
    d += poly([[x, top], [x - wide, top + h * 0.38], [x - 3, top + h * 0.31], [x + wide, top + h * 0.38]]);
  }
  return d;
}

/** One aurora curtain of the reference (`sky()`, layer j) at the moment `time`, painted into a canvas. */
function paintCurtain(canvas: HTMLCanvasElement, j: number, time: number) {
  const k = canvas.getContext('2d');
  if (!k) return;
  // the canvas covers x −180…1620 of the 1440-wide panorama (room for the drift), y 0…900, at half resolution
  const x0 = -180;
  const span = 1800;
  k.setTransform(canvas.width / span, 0, 0, canvas.height / BH, -x0 * (canvas.width / span), 0);
  k.clearRect(x0, 0, span, BH);
  const palettes = [[[82, 116, 228], [103, 255, 183], [47, 194, 163]], [[74, 94, 221], [72, 197, 247], [57, 142, 211]], [[138, 78, 219], [172, 140, 248], [87, 136, 231]]];
  const pal = palettes[j];
  const N = 200;
  const dx = BW / N;
  for (let i = -25; i < N + 25; i++) {
    const u = i / N;
    const wave = Math.sin(u * TAU * 1.05 + time * 0.2 + j * 0.83) * 67 + Math.sin(u * TAU * 2.08 - time * 0.18 + j) * 18;
    const y = 85 + j * 34 + wave + u * 78;
    const len = (182 + j * 27) * (0.91 + 0.16 * Math.sin(u * TAU * 4.2 + time * 0.34 + j));
    const lum = (j === 0 ? 0.85 : j === 1 ? 0.48 : 0.31) * (0.65 + 0.23 * Math.sin(u * TAU * 6.2 - time * 0.51 + j) + 0.12 * Math.sin(u * TAU * 16 + time * 0.45));
    const st = y - len * 0.42;
    const en = y + len;
    const c = (idx: number, a: number) => `rgba(${pal[idx].join(',')},${Math.max(0, Math.min(1, a))})`;
    const g = k.createLinearGradient(0, st, 0, en);
    g.addColorStop(0, c(0, 0));
    g.addColorStop(0.24, c(0, lum * 0.16));
    g.addColorStop(0.46, c(1, lum * 0.52));
    g.addColorStop(0.63, c(1, lum));
    g.addColorStop(0.76, c(2, lum * 0.48));
    g.addColorStop(1, c(2, 0));
    k.fillStyle = g;
    k.fillRect(i * dx, st, dx + 0.6, en - st);
  }
}

/** Three curtains × two moments of the wave; painted once on mount (no loop), animated by CSS. */
function Aurora() {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    host.current?.querySelectorAll<HTMLCanvasElement>('canvas').forEach((c) => paintCurtain(c, Number(c.dataset.layer), Number(c.dataset.time)));
  }, []);
  return (
    <div ref={host} className="tb-aurora-box">
      {[2, 1, 0].map((j) => (
        <div key={j} className={`tb-aurora a${j + 1}`}>
          <canvas className="ph1" width={900} height={450} data-layer={j} data-time={13} />
          <canvas className="ph2" width={900} height={450} data-layer={j} data-time={21 + j * 3} />
        </div>
      ))}
    </div>
  );
}

function Sky({ stars }: { stars: ReturnType<typeof referenceRandom>['stars'] }) {
  // a sixth of the stars twinkle: they sit in two layers whose opacity breathes (a cheap compositor animation)
  const groups = [0, 1, 2].map((g) => stars.filter((_, i) => (i % 6 === 0 ? (i % 12 === 0 ? 1 : 2) : 0) === g));
  const star = (a: (typeof stars)[number], i: number) => (
    <g key={i}>
      <circle cx={a.x} cy={a.y} r={a.r} fill="#d6f3fe" opacity={a.a * (0.84 + 0.16 * Math.sin(13 * 0.9 + a.s))} />
      {a.r > 1.45 && <path d={`M${a.x - 3} ${a.y}h6M${a.x} ${a.y - 3}v6`} stroke="#bff1fe" strokeOpacity={a.a * 0.5} strokeWidth=".65" />}
    </g>
  );
  return (
    <>
      <svg className="tb-pano" viewBox={`0 0 ${BW} ${BH}`} preserveAspectRatio="none">
        <defs>
          <linearGradient id="tbSky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#08162e" />
            <stop offset=".42" stopColor="#123747" />
            <stop offset=".7" stopColor="#123b40" />
            <stop offset="1" stopColor="#091b26" />
          </linearGradient>
          <radialGradient id="tbSkyGlow" gradientUnits="userSpaceOnUse" cx="810" cy="216" r="760">
            <stop offset="0" stopColor="rgb(46,145,160)" stopOpacity=".22" />
            <stop offset="1" stopColor="rgb(46,145,160)" stopOpacity="0" />
          </radialGradient>
          <radialGradient id="tbMoonGlow" gradientUnits="userSpaceOnUse" cx="1159" cy="106" r="99">
            <stop offset="0" stopColor="rgb(155,232,244)" stopOpacity=".17" />
            <stop offset="1" stopColor="rgb(155,232,244)" stopOpacity="0" />
          </radialGradient>
          <radialGradient id="tbMoon" gradientUnits="userSpaceOnUse" cx="1159" cy="106" r="28" fx="1148" fy="96" fr="1">
            <stop offset="0" stopColor="#d6f1ef" />
            <stop offset="1" stopColor="#84b6c2" />
          </radialGradient>
        </defs>
        <rect width={BW} height={BH} fill="url(#tbSky)" />
        <rect width={BW} height={BH} fill="url(#tbSkyGlow)" />
        {groups[0].map(star)}
        <circle cx="1159" cy="106" r="99" fill="url(#tbMoonGlow)" />
        <circle cx="1159" cy="106" r="27" fill="url(#tbMoon)" />
      </svg>
      {[1, 2].map((g) => (
        <svg key={g} className={`tb-pano tb-stars tw${g}`} viewBox={`0 0 ${BW} ${BH}`} preserveAspectRatio="none">{groups[g].map(star)}</svg>
      ))}
    </>
  );
}

/** The reference's `terrain()` (drawn at 720 wide and stretched ×2 horizontally, as there). */
function Terrain({ trees }: { trees: ReturnType<typeof referenceRandom>['trees'] }) {
  const shimmer = Array.from({ length: 13 }, (_, j) => {
    const u = j / 13, y = 548 + j * 3, x = 270 + Math.sin(j * 1.8) * 45;
    return <path key={j} d={`M${x - 32 - j * 6} ${y}H${x + 65 + j * 8}`} stroke="rgb(154,232,221)" strokeOpacity={0.12 + 0.075 * (1 - u)} strokeWidth="1" />;
  });
  const brush = Array.from({ length: 18 }, (_, j) => {
    const x = (j * 71.3) % 720, y = 827 + (j * 29.7) % 72;
    return x < 182 || x > 542 ? `M${x} ${y}l-5 -7M${x} ${y}l7 -12` : '';
  }).join('');
  return (
    <svg className="tb-pano tb-terrain" viewBox={`0 0 ${BW} ${BH}`} preserveAspectRatio="none">
      <g transform="scale(2 1)">
        <path fill="#2b4e61" d={poly([[0, 447], [62, 374], [111, 397], [194, 307], [242, 350], [270, 337], [348, 430], [414, 353], [448, 385], [510, 292], [545, 332], [591, 319], [657, 382], [720, 337], [720, 900], [0, 900]])} />
        <path fill="#83a6ae" d={poly([[62, 374], [111, 397], [194, 307], [242, 350], [222, 346], [210, 367], [195, 340], [163, 372], [143, 374], [121, 402]])} />
        <path fill="#85adb5" d={poly([[414, 353], [448, 385], [510, 292], [545, 332], [591, 319], [624, 352], [594, 344], [577, 357], [544, 350], [526, 366], [510, 332], [478, 385], [451, 395]])} />
        <path fill="#173b4e" d={poly([[0, 447], [62, 374], [79, 421], [111, 397], [194, 307], [180, 391], [223, 418], [242, 350], [270, 337], [348, 430], [414, 353], [432, 426], [510, 292], [553, 414], [591, 319], [613, 414], [720, 337], [720, 552], [0, 553]])} />
        <path fill="#173b49" d={poly([[0, 501], [74, 443], [109, 476], [149, 434], [206, 478], [292, 411], [340, 443], [390, 464], [449, 405], [512, 469], [564, 430], [626, 474], [720, 432], [720, 900], [0, 900]])} />
        <path fill="#183c42" d={poly([[0, 545], [91, 504], [148, 520], [209, 493], [291, 505], [347, 478], [412, 508], [490, 488], [560, 512], [635, 482], [720, 520], [720, 900], [0, 900]])} />
        <path fill="#357078" d="M0 544C188 550 271 546 337 527C445 542 532 550 720 550L720 585C500 576 378 566 300 591C180 613 81 598 0 605Z" />
        {shimmer}
        <path fill="#0e3035" d={poly([[0, 584], [63, 563], [161, 576], [220, 568], [282, 585], [343, 572], [416, 601], [497, 566], [592, 581], [648, 556], [720, 576], [720, 900], [0, 900]])} />
        <path fill="#0b252c" d="M0 653Q119 611 223 654Q340 635 445 646Q590 614 720 647L720 900L0 900Z" />
        <path fill="#244647" d="M318 588C350 615 397 639 341 665C261 700 334 731 385 754C484 808 439 857 525 900L171 900C205 827 284 800 260 762C217 698 248 672 309 644C355 620 321 599 318 588Z" />
        <path fill="#32504c" d="M320 590C346 618 386 636 334 660C264 699 338 734 394 760C461 804 418 857 471 900L220 900C245 833 310 798 278 754C238 701 270 676 319 646C354 619 323 599 320 590Z" />
        <path fill="#0a222a" d={trees.filter((t) => t.y <= 720).map((t) => pine(t.x, t.y, t.h * t.d)).join('')} />
        <path fill="#061b22" d={trees.filter((t) => t.y > 720).map((t) => pine(t.x, t.y, t.h * t.d)).join('')} />
        <path fill="#06181f" d={pine(28, 772, 195)} />
        <path fill="#06171e" d={pine(687, 787, 208)} />
        <path fill="#0a2026" d={pine(650, 749, 132)} />
        <path fill="#071c23" d={poly([[0, 820], [48, 793], [85, 802], [115, 786], [160, 809], [191, 834], [218, 853], [247, 900], [0, 900]])} />
        <path fill="#071b23" d={poly([[720, 800], [680, 785], [636, 806], [601, 792], [560, 822], [520, 866], [503, 900], [720, 900]])} />
        <path d={brush} stroke="#15373b" strokeWidth="1.6" strokeLinecap="round" fill="none" />
      </g>
    </svg>
  );
}

const line = { fill: 'none', strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const };

/** The standing traveller with a pack and a staff, seen from behind (the reference's `traveler()`). */
function Traveller() {
  return (
    <g transform="translate(-67 -7)">
      <ellipse cx="0" cy="4" rx="43" ry="9" fill="#020c10" fillOpacity=".53" />
      <path fill="#0a202a" d="M-19 -57L20 -58L17 -7L22 3L5 3L0 -34L-5 -1L-24 3L-18 -11Z" />
      <g className="tb-cloak">
        <path fill="#132b32" d="M-23 -105C-38 -96 -36 -61 -42 -25Q-15 -15 11 -32Q30 -23 40 -35C31 -56 33 -94 18 -105Z" />
        <path fill="#29494e" d="M-23 -105Q-38 -85 -36 -58Q-42 -31 -48 -29Q-18 -20 -2 -39Q6 -71 -4 -100Z" />
        <path fill="#1c3b40" d="M-5 -101Q13 -96 18 -73Q30 -36 40 -35Q10 -40 1 -30Q5 -71 -5 -101Z" />
        <path {...line} stroke="#75b2b1" strokeOpacity=".63" strokeWidth="1.8" d="M-24 -102Q-35 -79 -36 -59Q-40 -36 -47 -29" />
      </g>
      <g className="tb-breathe">
        <path fill="#4d4a40" d="M-15 -94Q-21 -80 -14 -64Q-2 -56 14 -64Q19 -81 11 -96Z" />
        <path {...line} stroke="#897362" strokeWidth="2" d="M-15 -86Q-1 -81 14 -87M-4 -91L-3 -65" />
        <path fill="#1a353b" d="M-17 -103Q-17 -127 -2 -136Q15 -131 19 -113Q20 -102 7 -99Q-11 -98 -17 -103Z" />
        <path {...line} stroke="#629393" strokeWidth="1.7" d="M-16 -105Q-18 -127 -2 -135Q10 -132 15 -119" />
      </g>
      <path {...line} stroke="#674f40" strokeWidth="3.4" d="M28 -2L24 -74L29 -115" />
      <path {...line} stroke="#9b8970" strokeWidth="1.2" d="M30 -113L25 -74" />
      <path className="tb-breathe" fill="#395e5d" d="M17 -83Q27 -76 28 -70Q20 -66 14 -72Z" />
    </g>
  );
}

/** The sitting companion holding a hand to the fire (the reference's `companion()`). */
function Companion() {
  return (
    <g transform="translate(15 -3)">
      <ellipse cx="0" cy="3" rx="32" ry="7" fill="#030d12" fillOpacity=".5" />
      <path fill="#163139" d="M-14 -54Q-30 -40 -26 -12Q-23 0 1 1L25 -4Q24 -24 8 -28Q13 -46 5 -56Z" />
      <path fill="#42605d" d="M-12 -53Q-32 -39 -26 -13Q-17 -2 -4 -8Q-10 -30 -1 -40L4 -53Z" />
      <g className="tb-bob">
        <path fill="#203c40" d="M-15 -54Q-16 -76 -2 -82Q15 -80 17 -65Q17 -54 4 -51Z" />
        <path {...line} stroke="#83aaa0" strokeOpacity=".63" strokeWidth="1.8" d="M-14 -57Q-16 -76 -2 -82" />
        <path {...line} stroke="#8b8070" strokeWidth="4" d="M5 -43L22 -33L33 -31" />
      </g>
    </g>
  );
}

/** The campfire (the reference's `fire()`): glow, ring of stones, logs, five flames and rising embers. */
function Fire({ embers }: { embers: ReturnType<typeof referenceRandom>['embers'] }) {
  const x = 69, y = 1;
  const flames = [0, 1, 2, 3, 4].map((j) => {
    const dx = (j - 2) * 6, hh = 38 * (j === 2 ? 1.38 : 1), cx = x + dx;
    return (
      <path key={j} className={`tb-flame f${j}`} fill="url(#tbFlame)"
        d={`M${cx - 10} ${y}C${cx - 11} ${y - hh * 0.3} ${cx - 6} ${y - hh * 0.58} ${cx} ${y - hh}C${cx + 5} ${y - hh * 0.57} ${cx + 11} ${y - hh * 0.26} ${cx + 9} ${y}Z`} />
    );
  });
  return (
    <g>
      <g className="tb-fireglow">
        <circle cx={x} cy={y - 22} r="135" fill="url(#tbFireGlow1)" />
        <circle cx={x} cy={y - 13} r="63" fill="url(#tbFireGlow2)" />
      </g>
      {[0, 1, 2, 3, 4].map((j) => <circle key={j} cx={x + Math.cos((j * TAU) / 5) * 26} cy={y + Math.sin((j * TAU) / 5) * 9} r="5" fill="#344346" />)}
      <path {...line} stroke="#362822" strokeWidth="7" d={`M${x - 20} ${y - 1}L${x + 20} ${y + 5}M${x - 18} ${y + 4}L${x + 19} ${y - 2}`} />
      {flames}
      {embers.map((p, i) => (
        <circle key={i} className="tb-ember" cx={x + p.x} cy={y - 9} r={p.r} fill="#ffb760"
          style={{ ['--dx' as string]: `${p.drift + Math.sin(7 + p.p * 12) * 6}px`, ['--mx' as string]: `${p.drift * 0.25 + Math.sin(3.5 + p.p * 12) * 6}px`,
            ['--h' as string]: `${-p.h}px`, animationDuration: `${p.d.toFixed(2)}s`, animationDelay: `${(-p.p * p.d).toFixed(2)}s` }} />
      ))}
    </g>
  );
}

/** The rocky overlook with the two travellers and the fire (the reference's `renderCamp()`). */
function Camp({ embers }: { embers: ReturnType<typeof referenceRandom>['embers'] }) {
  return (
    <svg className="tb-camp" viewBox="-600 -300 1000 1400">
      <defs>
        <linearGradient id="tbRock" gradientUnits="userSpaceOnUse" x1="0" y1="-16" x2="0" y2="245">
          <stop offset="0" stopColor="#284449" />
          <stop offset=".22" stopColor="#17363b" />
          <stop offset="1" stopColor="#071b22" />
        </linearGradient>
        <radialGradient id="tbCampGlow" gradientUnits="userSpaceOnUse" cx="55" cy="-24" r="171">
          <stop offset="0" stopColor="rgb(243,164,81)" stopOpacity=".09" />
          <stop offset="1" stopColor="rgb(243,164,81)" stopOpacity="0" />
        </radialGradient>
        <radialGradient id="tbFireGlow1"><stop offset="0" stopColor="rgb(249,126,63)" stopOpacity=".17" /><stop offset="1" stopColor="rgb(249,126,63)" stopOpacity="0" /></radialGradient>
        <radialGradient id="tbFireGlow2"><stop offset="0" stopColor="rgb(255,174,87)" stopOpacity=".22" /><stop offset="1" stopColor="rgb(255,174,87)" stopOpacity="0" /></radialGradient>
        <linearGradient id="tbFlame" x1="0" y1="1" x2="0" y2="0">
          <stop offset="0" stopColor="#fff0a5" />
          <stop offset=".48" stopColor="#ffb55a" />
          <stop offset=".82" stopColor="#f17b43" />
          <stop offset="1" stopColor="rgb(227,83,44)" stopOpacity=".18" />
        </linearGradient>
      </defs>
      <path fill="url(#tbRock)" d="M-500 44C-214 15 -159 -2 -118 -1C-48 -17 38 -13 93 -5C124 -5 151 18 178 38C146 77 130 124 159 181L380 1100L-600 1100Z" />
      <path fill="#36514e" d="M-188 36Q-100 -15 -33 -9Q31 -10 93 -4Q124 3 145 14Q111 23 57 21Q-53 9 -139 30Z" />
      <path {...line} stroke="#6a9283" strokeOpacity=".42" strokeWidth="1.7"
        d={[[-143, 23], [-106, 30], [-89, 16], [117, 23], [136, 32], [-195, 40]].map(([gx, gy]) => `M${gx} ${gy}l-4 -9M${gx} ${gy}l5 -7`).join('')} />
      <circle cx="55" cy="-24" r="171" fill="url(#tbCampGlow)" />
      <Companion />
      <Traveller />
      <Fire embers={embers} />
      <path {...line} stroke="rgb(255,192,125)" strokeOpacity=".16" strokeWidth="2" d="M45 20L92 21" />
    </svg>
  );
}

/** Full-screen background of the main menu: sky, aurora, terrain and the camp (decoration: the menu's scenery
 * column carries the accessible name of the scene). */
export function NightScene() {
  const r = useMemo(() => referenceRandom(), []);
  return (
    <div className="tb-sky" aria-hidden="true">
      <div className="tb-pano-box">
        <Sky stars={r.stars} />
        <Aurora />
        <Terrain trees={r.trees} />
      </div>
      <Camp embers={r.embers} />
    </div>
  );
}
