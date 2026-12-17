/**
 * Original SVG art of the main menu (D0): the northern-night sky with an aurora, the idle camp scene, the
 * logo mark and a decorative cover for a campaign that has no picture of its own. Everything is drawn here
 * (no external images, no fonts); animation is CSS-only (no JS loop, nothing to leak after leaving the menu)
 * and stops under reduced motion. Covers are decoration chosen deterministically from the campaign's id and
 * name — never a claim about the campaign's content.
 */
import { useMemo } from 'react';
import { motifOf } from './motif';

/** Small deterministic PRNG (mulberry32) so the sky and covers are the same on every render. */
function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function hash(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  return h >>> 0;
}

export function LogoMark({ size = 44 }: { size?: number }) {
  return (
    <svg className="tb-logo-mark" width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
      <path d="M24 3 43 14v20L24 45 5 34V14Z" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinejoin="round" />
      <path d="M24 10c1.6 7.4 6.6 12.4 14 14-7.4 1.6-12.4 6.6-14 14-1.6-7.4-6.6-12.4-14-14 7.4-1.6 12.4-6.6 14-14Z" fill="currentColor" opacity=".9" />
      <circle cx="24" cy="24" r="2.6" fill="#0b1b22" />
    </svg>
  );
}

/** Full-screen animated night sky: gradient, stars (a few twinkle), three aurora ribbons, far ridges. */
export function AuroraSky() {
  const stars = useMemo(() => {
    const r = rng(42);
    return Array.from({ length: 110 }, (_, i) => ({ x: r() * 1600, y: r() * 560, s: 0.5 + r() * 1.4, tw: i % 7 === 0, d: (r() * 6).toFixed(2) }));
  }, []);
  return (
    <div className="tb-sky" aria-hidden="true">
      <svg className="tb-stars" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice">
        {stars.map((s, i) => (
          <circle key={i} cx={s.x} cy={s.y} r={s.s} className={s.tw ? 'tw' : undefined} style={s.tw ? { animationDelay: `${s.d}s` } : undefined} />
        ))}
      </svg>
      <svg className="tb-aurora a1" viewBox="0 0 1600 600" preserveAspectRatio="none">
        <defs>
          <linearGradient id="au1" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#7cf0c8" stopOpacity="0" />
            <stop offset=".45" stopColor="#5fe0b0" stopOpacity=".55" />
            <stop offset="1" stopColor="#2a9d8f" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d="M-50 260C220 120 420 330 700 210s520-160 950 40v120C1220 230 990 330 700 330S260 230-50 380Z" fill="url(#au1)" />
      </svg>
      <svg className="tb-aurora a2" viewBox="0 0 1600 600" preserveAspectRatio="none">
        <defs>
          <linearGradient id="au2" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#9b8cff" stopOpacity="0" />
            <stop offset=".5" stopColor="#8a7dff" stopOpacity=".38" />
            <stop offset="1" stopColor="#4a3fb5" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d="M-50 180C300 60 520 240 860 150s480-110 790 10v110C1330 170 1100 260 860 260S300 160-50 290Z" fill="url(#au2)" />
      </svg>
      <svg className="tb-aurora a3" viewBox="0 0 1600 600" preserveAspectRatio="none">
        <defs>
          <linearGradient id="au3" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#6fe3ff" stopOpacity="0" />
            <stop offset=".5" stopColor="#59d2e8" stopOpacity=".3" />
            <stop offset="1" stopColor="#1d7f95" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d="M-50 330C260 250 560 400 900 300s470-80 750 0v100C1360 330 1120 390 900 400S300 330-50 440Z" fill="url(#au3)" />
      </svg>
      <svg className="tb-ridges" viewBox="0 0 1600 300" preserveAspectRatio="none">
        <path d="M0 210 120 150l90 40 130-90 120 70 110-50 140 80 120-60 150 70 110-40 140 60 120-50 150 70 L1600 180V300H0Z" fill="#0b2028" />
        <path d="M0 250 160 200l120 40 140-60 160 70 130-40 170 50 150-50 160 60 140-40 170 50 L1600 230V300H0Z" fill="#081820" />
      </svg>
    </div>
  );
}

/** A hooded traveller sitting on the ground, facing right (mirror the group for the other side). */
function Traveller({ cloak, shade, staff, delay }: { cloak: string; shade: string; staff?: boolean; delay?: string }) {
  return (
    <g>
      <ellipse cx="0" cy="66" rx="52" ry="10" fill="#04121a" opacity=".55" />
      {staff && <path d="M-44 66 -14 -64" stroke="#5e4a38" strokeWidth="5" strokeLinecap="round" />}
      <g className="tb-trav" style={delay ? { animationDelay: delay } : undefined}>
        {/* backpack */}
        <path d="M-44 8c-8 2-12 14-10 30 2 14 8 22 18 24l8-44Z" fill={shade} />
        {/* cloak: back, shoulders, knees pulled up towards the fire */}
        <path d="M-38 64C-46 34-40 6-22-10c10-9 26-10 36-2 10 8 14 22 18 36l14 12c6 6 6 16 0 20Z" fill={cloak} />
        <path d="M14 26c10 0 22 4 30 12 4 6 2 14-6 16L4 60Z" fill={shade} opacity=".9" />
        {/* hood with the face opening turned to the fire */}
        <path d="M-26-8c-8-22 0-44 20-48 18-3 32 8 34 24 2 12-2 22-10 30-14 4-30 2-44-6Z" fill={cloak} />
        <path d="M10-40c10-2 18 6 18 16 0 8-4 14-10 16-6-6-10-18-8-32Z" fill="#071820" />
        <circle cx="18" cy="-24" r="1.6" fill="#ffcf8a" opacity=".8" />
        {/* hands held out to the warmth */}
        <path d="M24 22c8-2 14 0 18 4" stroke={shade} strokeWidth="8" strokeLinecap="round" fill="none" />
        <circle cx="45" cy="27" r="5" fill="#d9a77c" />
        {/* warm rim light on the side facing the fire */}
        <path d="M27-28c4 10 2 20-4 28M40 30c6 10 8 22 6 30" stroke="#ffb35c" strokeOpacity=".55" strokeWidth="3" fill="none" strokeLinecap="round" />
      </g>
    </g>
  );
}

function Pine({ x, y, s, c }: { x: number; y: number; s: number; c: string }) {
  return (
    <path transform={`translate(${x} ${y}) scale(${s})`} fill={c}
      d="M0-120 22-76h-12l28 40H22l32 46H6v14h-12v-14h-48l32-46h-16l28-40h-12Z" />
  );
}

/** Idle camp scene (left column of the menu): moon, hill, pines, tent, campfire, two travellers. */
export function CampScene({ label }: { label: string }) {
  return (
    <svg className="tb-camp" viewBox="0 0 720 560" role="img" aria-label={label}>
      <defs>
        <radialGradient id="fireGlow" cx=".5" cy=".5" r=".5">
          <stop offset="0" stopColor="#ffc46b" stopOpacity=".6" />
          <stop offset=".4" stopColor="#ff8a3d" stopOpacity=".2" />
          <stop offset="1" stopColor="#ff8a3d" stopOpacity="0" />
        </radialGradient>
        <radialGradient id="moonGlow" cx=".5" cy=".5" r=".5">
          <stop offset="0" stopColor="#e9fbff" stopOpacity=".35" />
          <stop offset="1" stopColor="#e9fbff" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="hill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#14404a" />
          <stop offset=".5" stopColor="#0c2a32" />
          <stop offset="1" stopColor="#061419" stopOpacity="0" />
        </linearGradient>
      </defs>
      <circle cx="560" cy="100" r="92" fill="url(#moonGlow)" />
      <circle cx="560" cy="100" r="34" fill="#dff6f8" />
      <circle cx="548" cy="92" r="6" fill="#c3e3e7" />
      <circle cx="571" cy="112" r="4" fill="#c3e3e7" />
      <Pine x={92} y={392} s={1.3} c="#0c262e" />
      <Pine x={150} y={408} s={0.9} c="#0f2e37" />
      <Pine x={628} y={398} s={1.15} c="#0c262e" />
      <Pine x={584} y={414} s={0.78} c="#0f2e37" />
      <path d="M0 560V438C110 392 240 366 360 366s250 26 360 72v122Z" fill="url(#hill)" />
      <path d="M40 432C150 392 260 374 360 374s210 18 320 58" stroke="#2a6a72" strokeOpacity=".35" strokeWidth="2" fill="none" />
      {/* tent */}
      <path d="M486 420 542 330l56 90Z" fill="#1d4a52" />
      <path d="M542 330 528 420h28Z" fill="#0b252c" />
      <path d="M486 420 542 330 598 420" stroke="#3a7d84" strokeWidth="3" fill="none" strokeLinejoin="round" />
      {/* fire */}
      <ellipse className="tb-glow" cx="360" cy="424" rx="230" ry="120" fill="url(#fireGlow)" />
      <g transform="translate(360 444)">
        <ellipse cx="0" cy="10" rx="40" ry="8" fill="#04121a" opacity=".6" />
        <path d="M-34 6 30-8" stroke="#5a3d2b" strokeWidth="11" strokeLinecap="round" />
        <path d="M-30-8 34 6" stroke="#6b4932" strokeWidth="11" strokeLinecap="round" />
        <g className="tb-flame f1"><path d="M0-66C15-42 23-27 19-10 15 4-15 4-19-10-23-27-11-38 0-66Z" fill="#ff8a3d" /></g>
        <g className="tb-flame f2"><path d="M2-47C12-32 15-19 11-8 7 0-8 0-11-8-14-19-6-28 2-47Z" fill="#ffc46b" /></g>
        <g className="tb-flame f3"><path d="M0-28C6-19 8-11 5-5 2-1-5-1-6-5-9-11-4-17 0-28Z" fill="#fff1c9" /></g>
        <circle className="tb-spark s1" cx="-6" cy="-62" r="2" fill="#ffd28a" />
        <circle className="tb-spark s2" cx="8" cy="-72" r="1.6" fill="#ffd28a" />
        <circle className="tb-spark s3" cx="2" cy="-56" r="1.4" fill="#ffe3b0" />
        <circle className="tb-smoke m1" cx="0" cy="-92" r="10" fill="#9fb7bd" />
        <circle className="tb-smoke m2" cx="6" cy="-112" r="13" fill="#9fb7bd" />
      </g>
      <g transform="translate(262 396)"><Traveller cloak="#2c5a64" shade="#1d3f47" staff /></g>
      <g transform="translate(464 400) scale(-1 1)"><Traveller cloak="#3d5078" shade="#2a3756" delay="-2.2s" /></g>
      {/* foreground stones */}
      <path d="M150 506c10-16 40-18 52-2Z" fill="#0b2228" />
      <path d="M548 512c14-20 50-20 62 0Z" fill="#0b2228" />
    </svg>
  );
}

const PALETTES = [
  ['#1d4e5f', '#0f2f3a', '#2c6f7a', '#163b46', '#d7f3f2'],
  ['#2b2f5e', '#171a3a', '#45509a', '#232856', '#e4e2ff'],
  ['#3e3550', '#1f1a2c', '#5e5374', '#2e2840', '#ffe2c4'],
  ['#1f4a3c', '#0f2a22', '#3c7a63', '#173b30', '#e8ffe9'],
];

function ridge(r: () => number, base: number, amp: number, w: number): string {
  let d = `M0 ${base}`;
  const n = 5;
  for (let i = 1; i <= n; i++) {
    const x = (w / n) * i;
    const peak = base - amp * (0.35 + r() * 0.65);
    d += ` L${(x - w / n / 2).toFixed(0)} ${peak.toFixed(0)} L${x.toFixed(0)} ${(base - amp * 0.15 * r()).toFixed(0)}`;
  }
  return `${d} V200 H0Z`;
}

/** Decorative cover of a campaign without its own picture (deterministic, original). */
export function CampaignArt({ id, name, className }: { id: string; name: string; className?: string }) {
  const art = useMemo(() => {
    const h = hash(id || name);
    const r = rng(h);
    const pal = PALETTES[h % PALETTES.length];
    return { pal, far: ridge(r, 150, 70, 360), near: ridge(r, 178, 46, 360), motif: motifOf(`${name} ${id}`), mx: 70 + r() * 220, moonX: 230 + r() * 90 };
  }, [id, name]);
  const [sky, deep, far, near, moon] = art.pal;
  const gid = `cv${hash(id + name).toString(36)}`;
  const m = art.mx;
  return (
    <svg className={className ?? 'tb-cover'} viewBox="0 0 360 200" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <defs>
        <linearGradient id={gid} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={sky} />
          <stop offset="1" stopColor={deep} />
        </linearGradient>
      </defs>
      <rect width="360" height="200" fill={`url(#${gid})`} />
      <circle cx={art.moonX} cy="52" r="34" fill={moon} opacity=".12" />
      <circle cx={art.moonX} cy="52" r="20" fill={moon} />
      <path d={art.far} fill={far} opacity=".55" />
      <path d={art.near} fill={near} />
      {art.motif === 'tower' && (
        <g fill={deep}><rect x={m - 12} y="70" width="24" height="110" /><path d={`M${m - 18} 70h36v-14h-8v8h-6v-8h-8v8h-6v-8h-8Z`} />
          <rect x={m - 3} y="92" width="6" height="9" fill={moon} opacity=".7" /><rect x={m - 3} y="120" width="6" height="9" fill={moon} opacity=".55" /></g>
      )}
      {art.motif === 'castle' && (
        <g fill={deep}><path d={`M${m - 50} 180v-60h12v-10h10v10h12v-24h10v-10h10v10h10v24h12v-10h10v10h12v60Z`} />
          <rect x={m - 6} y="150" width="12" height="30" fill={moon} opacity=".25" /></g>
      )}
      {art.motif === 'cave' && (
        <g><path d={`M${m - 70} 180c10-60 40-90 70-90s60 30 70 90Z`} fill={deep} /><path d={`M${m - 30} 180c6-34 18-50 30-50s24 16 30 50Z`} fill="#05090c" /></g>
      )}
      {art.motif === 'sea' && (
        <g><rect x="0" y="150" width="360" height="50" fill={deep} />
          <path d="M0 160q15-6 30 0t30 0 30 0 30 0 30 0 30 0 30 0 30 0 30 0 30 0 30 0 30 0" stroke={moon} strokeOpacity=".35" fill="none" />
          <path d={`M${m - 6} 150h12l-3-44h-6Z`} fill={near} /><circle cx={m} cy="102" r="5" fill={moon} /></g>
      )}
      {art.motif === 'village' && (
        <g fill={deep}>{[0, 40, 84].map((dx, i) => (
          <g key={i}><path d={`M${m - 40 + dx} 180v-26l16-14 16 14v26Z`} /><rect x={m - 28 + dx} y="164" width="7" height="7" fill={moon} opacity=".6" /></g>
        ))}</g>
      )}
      {art.motif === 'pines' && (
        <g fill={deep}>{[0, 26, 50].map((dx, i) => (
          <path key={i} transform={`translate(${m + dx} ${178}) scale(${0.55 - i * 0.1})`} d="M0-120 22-76h-12l28 40H22l32 46H6v14h-12v-14h-48l32-46h-16l28-40h-12Z" />
        ))}</g>
      )}
      {art.motif === 'stones' && (
        <g fill={deep}><rect x={m - 34} y="120" width="16" height="60" rx="4" /><rect x={m - 8} y="106" width="18" height="74" rx="4" /><rect x={m + 20} y="126" width="15" height="54" rx="4" /></g>
      )}
    </svg>
  );
}

/** Generic hero badge (class not known to have art): a hooded silhouette in a ring. */
export function HeroBadge({ seed }: { seed: string }) {
  const hue = hash(seed) % 360;
  return (
    <svg className="tb-hero-badge" viewBox="0 0 40 40" aria-hidden="true">
      <circle cx="20" cy="20" r="19" fill={`hsl(${hue} 35% 26%)`} stroke={`hsl(${hue} 50% 62%)`} strokeWidth="1.5" />
      <path d="M11 33c0-8 4-13 9-13s9 5 9 13Z" fill={`hsl(${hue} 30% 70%)`} />
      <path d="M13 19c0-6 3-10 7-10s7 4 7 10c-2 2-4 3-7 3s-5-1-7-3Z" fill={`hsl(${hue} 30% 70%)`} />
      <path d="M16 18c1-3 2-4 4-4s3 1 4 4c-1 1-2 1.5-4 1.5s-3-.5-4-1.5Z" fill="#0b1b22" />
    </svg>
  );
}
