/**
 * Small SVG art of the menu (D0/D1): the logo mark, hero icons and a decorative cover for a campaign that has no
 * picture of its own (the panorama is in scene.tsx). Everything is drawn here (no external images, no fonts). Covers are decoration chosen deterministically from the campaign's id and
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

export function LogoMark({ size = 52 }: { size?: number }) {
  // the brand mark of the approved D0 reference: a hexagon with a four-point star
  return (
    <svg className="tb-logo-mark" width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
      <path d="M24 3 43 14v20L24 45 5 34V14Z" fill="none" stroke="currentColor" strokeWidth="1.5" />
      <path d="m24 10 4.2 9.8 9.8 4.2-9.8 4.2L24 38l-4.2-9.8L10 24l9.8-4.2L24 10Z" fill="currentColor" />
      <path d="m24 18 6 6-6 6-6-6 6-6Z" fill="#17223d" />
    </svg>
  );
}

/** Cover palettes in the manner of the D1 reference cards: sky top/middle/bottom, far and near ridge, the motif,
 * its lit windows and the moon. */
const PALETTES = [
  ['#294764', '#487d82', '#142f39', '#244c56', '#102a34', '#081d27', '#96d9ca', '#bde2e6'],
  ['#132e52', '#487a8f', '#193d4a', '#244c56', '#102a34', '#0c2831', '#96d9ca', '#bde2e6'],
  ['#48465c', '#8c7373', '#383b44', '#4a4656', '#263039', '#1e252c', '#e5bd9f', '#f1dccb'],
  ['#223b45', '#3c5854', '#173238', '#2e4f4c', '#173f37', '#102b26', '#a9e0c4', '#cfeee0'],
];

/** The two ridges of the reference cover (percent of the card → the 360×200 cover). */
const FAR = [[0, 72], [12, 45], [24, 68], [38, 36], [50, 59], [63, 43], [74, 69], [86, 31], [100, 59], [100, 100], [0, 100]];
const NEAR = [[0, 90], [10, 74], [26, 85], [40, 67], [49, 78], [61, 64], [74, 85], [86, 69], [100, 78], [100, 100], [0, 100]];
const ridgePath = (pts: number[][]) => `M${pts.map(([x, y]) => `${(x * 3.6).toFixed(0)} ${y * 2}`).join('L')}Z`;

/** Decorative cover of a campaign without its own picture (deterministic, original). */
export function CampaignArt({ id, name, className }: { id: string; name: string; className?: string }) {
  const art = useMemo(() => {
    const h = hash(id || name);
    const r = rng(h);
    const pal = PALETTES[h % PALETTES.length];
    return { pal, motif: motifOf(`${name} ${id}`), mx: 120 + r() * 120, moonX: 230 + r() * 70 };
  }, [id, name]);
  const [top, mid, bottom, far, near, deep, lit, moon] = art.pal;
  const gid = `cv${hash(id + name).toString(36)}`;
  const m = art.mx;
  return (
    <svg className={className ?? 'tb-cover'} viewBox="0 0 360 200" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <defs>
        <linearGradient id={gid} x1="0" y1="0" x2=".45" y2="1">
          <stop offset="0" stopColor={top} />
          <stop offset=".62" stopColor={mid} />
          <stop offset="1" stopColor={bottom} />
        </linearGradient>
        <radialGradient id={`${gid}m`}>
          <stop offset="0" stopColor={moon} stopOpacity=".5" />
          <stop offset="1" stopColor={moon} stopOpacity="0" />
        </radialGradient>
        <linearGradient id={`${gid}f`} x1="0" y1="1" x2="0" y2="0">
          <stop offset="0" stopColor="#112a34" />
          <stop offset=".54" stopColor="#112a34" stopOpacity="0" />
        </linearGradient>
      </defs>
      <rect width="360" height="200" fill={`url(#${gid})`} />
      <circle cx={art.moonX} cy="60" r="46" fill={`url(#${gid}m)`} />
      <circle cx={art.moonX} cy="60" r="21" fill={moon} />
      <path d={ridgePath(FAR)} fill={far} />
      <path d={ridgePath(NEAR)} fill={near} />
      {art.motif === 'tower' && (
        <g fill={deep}><rect x={m - 12} y="70" width="24" height="110" /><path d={`M${m - 18} 70h36v-14h-8v8h-6v-8h-8v8h-6v-8h-8Z`} />
          <rect x={m - 3} y="92" width="6" height="9" fill={lit} /><rect x={m - 3} y="120" width="6" height="9" fill={lit} /></g>
      )}
      {art.motif === 'castle' && (
        <g fill={deep}><path d={`M${m - 50} 180v-60h12v-10h10v10h12v-24h10v-10h10v10h10v24h12v-10h10v10h12v60Z`} />
          <rect x={m - 6} y="150" width="12" height="30" fill={lit} opacity=".35" /></g>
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
          <g key={i}><path d={`M${m - 40 + dx} 180v-26l16-14 16 14v26Z`} /><rect x={m - 28 + dx} y="164" width="7" height="7" fill={lit} opacity=".8" /></g>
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
      <rect width="360" height="200" fill={`url(#${gid}f)`} />
    </svg>
  );
}

const HERO_GLYPHS = [
  'M12 3 20 6v5c0 5-3 8-8 10-5-2-8-5-8-10V6l8-3Zm0 4v10M7 12h10',
  'M4 20 18 6m-9 9c-2-7 4-12 11-12 0 7-3 13-11 12Zm3 0 3-3',
  'M12 3a9 9 0 1 0 0.01 0ZM16 8l-2.5 5.5L8 16l2.5-5.5L16 8Z',
  'M5 19 15 9m-2-4 6 6M14 4l6 6-2 2-6-6 2-2ZM4 20l2-1-1-1Z',
];

/** Hero icon of the save card (the reference's rounded tile with a line glyph). The glyph is decoration by the
 * hero's place in the party (shield, feather, …) — not a claim about the class. */
export function HeroIcon({ index }: { index: number }) {
  return (
    <span className="tb-hero-icon" aria-hidden="true">
      <svg viewBox="0 0 24 24"><path d={HERO_GLYPHS[index % HERO_GLYPHS.length]} fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" /></svg>
    </span>
  );
}
