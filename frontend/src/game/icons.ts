/**
 * Night task §3: the game's own icon set — original, flat, top-down pictograms in a 24×24 box, as path data.
 * ONE source for both the board canvas (Path2D, cached) and the React interface (inline <svg>, see IconSvg).
 * Colour tokens: `cc` = the glyph colour of a token (white), `bg` = the token's own colour (cut-outs), `tint` = a
 * per-object accent (a red lever and its red portcullis). No raster files, no third-party art.
 */

export interface Shape { d: string; fill?: string; stroke?: string; w?: number }
export type IconDef = readonly Shape[];

const DARK = '#1b1612', WOOD = '#8b5a2b', WOOD_L = '#b4823f', WOOD_D = '#5a3818', BRASS = '#d0a640', IRON = '#9aa1aa';
const STONE = '#8f8b84', STONE_D = '#5c5953', PAPER = '#eadfbe', FIRE = '#f09a30', FIRE2 = '#ffd45c', WATER = '#4f93cc';
const LEAF = '#3f7035', LEAF_D = '#23401e', HOLE = '#24170c';

const circle = (cx: number, cy: number, r: number) => `M${cx - r} ${cy}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0z`;

// ------------------------------------------------------------------ world objects

const chestBody: Shape[] = [
  { d: 'M3 7h18v12H3z', fill: WOOD, stroke: DARK, w: 1.2 },
  { d: 'M3 11.5h18M3 15.5h18', stroke: WOOD_D, w: 0.8 },
  { d: 'M6.5 7v12M17.5 7v12', stroke: BRASS, w: 1.6 },
];
const doorPosts: Shape = { d: 'M1 7.5h3v9H1zM20 7.5h3v9h-3z', fill: STONE_D, stroke: DARK, w: 1 };

export const ICONS = {
  chest: [...chestBody, { d: 'M10.4 9.6h3.2v3.6h-3.2z', fill: BRASS, stroke: DARK, w: 0.8 }],
  chest_open: [
    { d: 'M3 3.5h18v4H3z', fill: WOOD_L, stroke: DARK, w: 1.2 },
    { d: 'M3 8h18v11H3z', fill: WOOD, stroke: DARK, w: 1.2 },
    { d: 'M5 9.5h14v5H5z', fill: HOLE },
    { d: 'M6.5 8v11M17.5 8v11', stroke: BRASS, w: 1.6 },
  ],
  crate: [
    { d: 'M4 4h16v16H4z', fill: WOOD_L, stroke: DARK, w: 1.2 },
    { d: 'M6.2 6.2h11.6v11.6H6.2z', stroke: WOOD_D, w: 1 },
    { d: 'M6.2 6.2l11.6 11.6M17.8 6.2L6.2 17.8', stroke: WOOD_D, w: 1.6 },
  ],
  crate_open: [
    { d: 'M4 4h16v16H4z', fill: WOOD_L, stroke: DARK, w: 1.2 },
    { d: 'M6.2 6.2h11.6v11.6H6.2z', fill: HOLE, stroke: WOOD_D, w: 1 },
  ],
  barrel: [
    { d: circle(12, 12, 9), fill: WOOD, stroke: DARK, w: 1.2 },
    { d: circle(12, 12, 6.6), stroke: IRON, w: 1.4 },
    { d: circle(12, 12, 3.4), fill: WOOD_L, stroke: WOOD_D, w: 0.8 },
  ],
  sack: [
    { d: 'M8.5 6.5c-1.2-2 .8-3.4 2.2-2.2l1.3 1 1.3-1c1.4-1.2 3.4.2 2.2 2.2 3.2 2.2 4.9 6.2 3.9 10.2-.9 3.6-3.9 4.8-7.4 4.8s-6.5-1.2-7.4-4.8c-1-4 .7-8 3.9-10.2z', fill: '#b89b68', stroke: DARK, w: 1.1 },
    { d: 'M8.8 7.4h6.4', stroke: WOOD_D, w: 1.5 },
  ],
  shelf: [
    { d: 'M3 4h18v16H3z', fill: WOOD, stroke: DARK, w: 1.2 },
    { d: 'M3 9.3h18M3 14.6h18', stroke: WOOD_D, w: 1.2 },
    { d: 'M5 5.2h1.6v4H5zM7.2 5.6h1.4v3.6H7.2zM12 10.4h1.7v4h-1.7zM15 15.8h1.6v4H15z', fill: '#a8483a' },
    { d: 'M9.2 5.2h1.5v4H9.2zM14.2 10.8h1.5v3.7h-1.5zM6 15.8h1.6v4H6zM17.2 5.6h1.5v3.6h-1.5z', fill: '#4d6fa6' },
  ],
  coffin: [
    { d: 'M9 2.5h6l3 5.5-2 13.5H8L6 8z', fill: WOOD_D, stroke: DARK, w: 1.1 },
    { d: 'M12 6.5v9M9.6 9.5h4.8', stroke: PAPER, w: 1.4 },
  ],
  door: [doorPosts, { d: 'M4 9.3h16v5.4H4z', fill: WOOD, stroke: DARK, w: 1.2 }, { d: 'M8 9.3v5.4M12 9.3v5.4M16 9.3v5.4', stroke: WOOD_D, w: 0.8 },
    { d: 'M17.8 12h.01', stroke: BRASS, w: 2.2 }],
  door_open: [doorPosts, { d: 'M4 9.3h2.6V22H4z', fill: WOOD, stroke: DARK, w: 1.1 }, { d: 'M6.6 9.6A11 11 0 0 1 19.6 13', stroke: '#d8c7a0', w: 0.8 }],
  door_barred: [doorPosts, { d: 'M4 9.3h16v5.4H4z', fill: WOOD, stroke: DARK, w: 1.2 }, { d: 'M4.5 7.5l15 9M4.5 16.5l15-9', stroke: WOOD_D, w: 2.2 }],
  portcullis: [doorPosts, { d: 'M4 10h16M4 14h16', stroke: 'tint', w: 1.3 }, { d: 'M6 8.6v6.8M9 8.6v6.8M12 8.6v6.8M15 8.6v6.8M18 8.6v6.8', stroke: 'tint', w: 1.6 }],
  portcullis_open: [doorPosts, { d: 'M4 12h16', stroke: 'tint', w: 0.8 }],
  secret_door: [doorPosts, { d: 'M4 9.3h16v5.4H4z', fill: STONE, stroke: STONE_D, w: 1 }, { d: 'M9 9.3l1.6 2.6-1.1 2.8M14.5 9.3l-1 2.4', stroke: DARK, w: 0.8 }],
  key: [
    { d: `${circle(7.5, 12, 3.4)}M10.9 12h10.4M17.3 12v3.4M20.3 12v2.8`, stroke: DARK, w: 3.6 },
    { d: `${circle(7.5, 12, 3.4)}M10.9 12h10.4M17.3 12v3.4M20.3 12v2.8`, stroke: 'tint', w: 1.9 },
  ],
  trap: [
    { d: 'M4 4h16v16H4z', fill: '#3a2d29', stroke: '#c8463c', w: 1.4 },
    { d: 'M6 18l2-7 2 7 2-7 2 7 2-7 2 7', stroke: '#e2dacb', w: 1.3 },
  ],
  trap_off: [
    { d: 'M4 4h16v16H4z', fill: '#3a3634', stroke: IRON, w: 1.1 },
    { d: 'M6 18l2-3 2 3 2-3 2 3 2-3 2 3', stroke: '#8b857c', w: 1.1 },
  ],
  rune: [
    { d: circle(12, 12, 8.4), fill: 'rgba(20,16,30,.55)', stroke: 'tint', w: 1.5 },
    { d: 'M12 5.6l1.7 4.4 4.6.3-3.6 3 1.2 4.6L12 15.4 8.1 17.9l1.2-4.6-3.6-3 4.6-.3z', fill: 'tint' },
  ],
  lever_up: [
    { d: 'M6.5 15h11v4.5h-11z', fill: STONE_D, stroke: DARK, w: 1 },
    { d: 'M12 16.5L16.5 6.5', stroke: WOOD_D, w: 2.2 },
    { d: circle(16.5, 6.2, 2.3), fill: 'tint', stroke: DARK, w: 0.9 },
  ],
  lever_down: [
    { d: 'M6.5 15h11v4.5h-11z', fill: STONE_D, stroke: DARK, w: 1 },
    { d: 'M12 16.5L7.5 6.5', stroke: WOOD_D, w: 2.2 },
    { d: circle(7.5, 6.2, 2.3), fill: 'tint', stroke: DARK, w: 0.9 },
  ],
  plate: [{ d: 'M4.5 4.5h15v15h-15z', fill: STONE, stroke: STONE_D, w: 1.3 }, { d: 'M8 8h8v8H8z', stroke: STONE_D, w: 1 }],
  wheel: [
    { d: circle(12, 12, 7.5), stroke: DARK, w: 3.6 },
    { d: `${circle(12, 12, 7.5)}M12 4.5v15M4.5 12h15`, stroke: IRON, w: 1.8 },
    { d: circle(12, 12, 2.2), fill: IRON, stroke: DARK, w: 0.8 },
  ],
  bell: [{ d: 'M6.8 16c0-6 1.8-10 5.2-10s5.2 4 5.2 10zM5.2 16h13.6v2.2H5.2z', fill: BRASS, stroke: DARK, w: 1 }, { d: circle(12, 19.6, 1.2), fill: DARK }],
  boulder: [
    { d: 'M5 15.5c-1-4 1-8.2 5-9.2 3-.9 7 0 9 3s1.2 8-1.8 10-8.2 2-10.2 0c-1.2-1.1-1.7-2.3-2-3.8z', fill: STONE, stroke: STONE_D, w: 1.2 },
    { d: 'M9 9.3c1.1-1 2.9-1.5 4.1-1', stroke: '#c2beb6', w: 1 },
  ],
  rubble: [{ d: 'M3.5 14.5l3-3 3.2 2-1 4.2-4.4-.2zM11 8.5l4-2.2 3.2 3-2 3.2-4.2-.2zM11.8 15.2l4.2-1 3 3-2 3.2-4.2-1z', fill: STONE, stroke: STONE_D, w: 1 }],
  log: [
    { d: 'M3 10l15.5-3.2 1.8 5-15.4 3.4z', fill: WOOD, stroke: DARK, w: 1.1 },
    { d: circle(19.3, 9.3, 2.6), fill: WOOD_L, stroke: DARK, w: 1 },
    { d: 'M8 11.3l-2 4.8M12.5 10.3l1 4.6', stroke: WOOD_D, w: 1.4 },
  ],
  bush: [
    { d: 'M7 13.5a4 4 0 1 1 4.8-4.6 4 4 0 1 1 5.6 4.1 3.6 3.6 0 1 1-4.3 5.3 4 4 0 1 1-6-1.1 3.4 3.4 0 0 1-.1-3.7z', fill: LEAF, stroke: LEAF_D, w: 1.1 },
    { d: `${circle(9, 11, 0.8)}${circle(14.5, 9, 0.8)}${circle(13, 15, 0.8)}`, fill: '#e6d3f2' },
  ],
  thorns: [
    { d: 'M7 13.5a4 4 0 1 1 4.8-4.6 4 4 0 1 1 5.6 4.1 3.6 3.6 0 1 1-4.3 5.3 4 4 0 1 1-6-1.1 3.4 3.4 0 0 1-.1-3.7z', fill: '#4a5a2e', stroke: LEAF_D, w: 1.1 },
    { d: 'M5 9L3 7.5M19.5 11.5l2-1.2M12 20.5v2M8.5 5.5L8 3.5M16 5.5l1-1.8', stroke: '#2b3418', w: 1.4 },
  ],
  web: [{ d: `M12 3v18M3 12h18M5.6 5.6l12.8 12.8M18.4 5.6L5.6 18.4${circle(12, 12, 4.4)}${circle(12, 12, 8)}`, stroke: '#dedede', w: 0.75 }],
  chasm: [{ d: 'M4 8c3-3 6 1 9-2s6 0 7 3l-1 8.5c-3 2-6-1-9 2s-6-1-6-3z', fill: '#0b0b0f', stroke: STONE_D, w: 1.3 }],
  water: [
    { d: 'M2.5 4h19v16h-19z', fill: '#2c5373', stroke: '#1c3850', w: 1 },
    { d: 'M4 9c2-2 3.5 2 5.5 0s3.5 2 5.5 0 3.5 2 5 0M4 14.5c2-2 3.5 2 5.5 0s3.5 2 5.5 0 3.5 2 5 0', stroke: '#8fc4ea', w: 1.3 },
  ],
  palisade: [
    { d: 'M3.5 20V8l1.6-3 1.6 3v12zM8.7 20V8l1.6-3L12 8v12zM14 20V8l1.6-3 1.6 3v12zM19.2 20V8l1.6-3 1.6 3v12z', fill: WOOD, stroke: DARK, w: 0.8 },
    { d: 'M3 13.5h19.5', stroke: WOOD_D, w: 1.6 },
  ],
  bridge: [{ d: 'M6 3h12v18H6z', fill: WOOD, stroke: DARK, w: 1.1 }, { d: 'M6 7.5h12M6 12h12M6 16.5h12', stroke: WOOD_D, w: 0.9 }],
  barrier: [{ d: circle(12, 12, 8.6), fill: 'rgba(138,92,201,.35)', stroke: '#a77be6', w: 2 }, { d: 'M8 8l8 8M16 8l-8 8', stroke: '#d9c4ff', w: 1.2 }],
  notice: [
    { d: 'M6.5 14v7.5M17.5 14v7.5', stroke: WOOD_D, w: 2 },
    { d: 'M3 3.5h18V14H3z', fill: WOOD, stroke: DARK, w: 1.1 },
    { d: 'M5.4 5.6h5.4v6.3H5.4zM12.6 6h5.6v4.4h-5.6z', fill: PAPER },
  ],
  obelisk: [{ d: 'M5 17.5h14v4H5z', fill: STONE_D, stroke: DARK, w: 1 }, { d: 'M10 17.5l.7-12.2L12 3l1.3 2.3.7 12.2z', fill: STONE, stroke: DARK, w: 1 }],
  altar: [
    { d: 'M4 10h16v8.5H4z', fill: STONE, stroke: DARK, w: 1.1 },
    { d: 'M4 12.5h16', stroke: STONE_D, w: 0.9 },
    { d: 'M12 3.4c1.6 2.1 1.6 3.7 0 4.8-1.6-1.1-1.6-2.7 0-4.8z', fill: FIRE2, stroke: FIRE, w: 0.6 },
  ],
  tome: [
    { d: 'M3.5 6c3.1-1.6 5.7-1.6 8.5 0 2.8-1.6 5.4-1.6 8.5 0v12.3c-3.1-1.6-5.7-1.6-8.5 0-2.8-1.6-5.4-1.6-8.5 0z', fill: '#7d302a', stroke: DARK, w: 1.1 },
    { d: 'M12 6v12.3', stroke: BRASS, w: 1.1 },
  ],
  crystal: [{ d: 'M12 2.8l6.2 6.2L12 21.2 5.8 9z', fill: '#86d7ff', stroke: '#2a5f80', w: 1.2 }, { d: 'M5.8 9h12.4M12 2.8v18.4', stroke: '#d2f3ff', w: 0.6 }],
  grave: [
    { d: 'M5 19.6h14v2.4H5z', fill: STONE_D },
    { d: 'M7 19.6V10a5 5 0 0 1 10 0v9.6z', fill: STONE, stroke: DARK, w: 1.1 },
    { d: 'M12 9.4v6.4M9.6 11.6h4.8', stroke: STONE_D, w: 1.3 },
  ],
  medallion: [{ d: circle(12, 12, 7.6), fill: BRASS, stroke: DARK, w: 1.1 }, { d: 'M12 7.4l1.3 3.2 3.4.2-2.6 2.2.9 3.4L12 14.6l-3 1.8.9-3.4-2.6-2.2 3.4-.2z', fill: '#fff3c4' }],
  campfire: [
    { d: 'M5 18.5l14-5M5 13.5l14 5', stroke: WOOD_D, w: 2.6 },
    { d: 'M12 3.5c3 3 4.2 6.2 2.2 9.2-1 1.5-3.4 1.5-4.4 0-2-3-.8-6.2 2.2-9.2z', fill: FIRE, stroke: '#b4561a', w: 0.6 },
    { d: 'M12 7.6c1.5 1.5 2 3 1 4.5-.5.8-1.5.8-2 0-1-1.5-.5-3 1-4.5z', fill: FIRE2 },
  ],
  ash: [{ d: 'M5 18.5l14-5M5 13.5l14 5', stroke: '#4a3a2c', w: 2.6 }, { d: circle(12, 15.8, 2.4), fill: '#6b6660' }],
  well: [{ d: circle(12, 12, 9), fill: STONE, stroke: DARK, w: 1.2 }, { d: circle(12, 12, 5.6), fill: WATER, stroke: '#2b5a80', w: 1 }],
  hay: [{ d: 'M4 18.5c0-7 4-12.5 8-12.5s8 5.5 8 12.5z', fill: '#d9b24a', stroke: '#8a6a20', w: 1.1 }, { d: 'M9 10l-1.5 7M12 8v9.5M15 10l1.5 7', stroke: '#a8822e', w: 0.9 }],
  mushrooms: [
    { d: 'M8 13v5.5M16 10v8', stroke: PAPER, w: 1.9 },
    { d: 'M4 13.2a4 3.2 0 0 1 8 0zM11.4 10.2a4.6 4 0 0 1 9.2 0z', fill: '#c8463c', stroke: DARK, w: 1 },
  ],
  sconce: [{ d: 'M10.5 12h3v7h-3z', fill: IRON, stroke: DARK, w: 0.9 }, { d: 'M12 3.5c2.2 2.4 2.6 5 1 7-.6.8-1.4.8-2 0-1.6-2-1.2-4.6 1-7z', fill: FIRE, stroke: '#b4561a', w: 0.6 }],
  beehive: [{ d: 'M6 19.5c0-8 3-13 6-13s6 5 6 13z', fill: '#d9a63a', stroke: DARK, w: 1.1 }, { d: 'M6.6 15h10.8M7.8 11h8.4', stroke: '#8a6420', w: 1 }],
  stairs: [
    { d: 'M4 4.5h16v15H4z', fill: STONE_D, stroke: DARK, w: 1.1 },
    { d: 'M4 8.2h16M4 12h16M4 15.8h16', stroke: STONE, w: 1 },
  ],
  cave: [{ d: 'M3.5 20.5V12a8.5 8.5 0 0 1 17 0v8.5z', fill: '#121016', stroke: STONE, w: 2 }],
  hatch: [{ d: 'M5 5h14v14H5z', fill: WOOD, stroke: DARK, w: 1.2 }, { d: 'M5 9.7h14M5 14.3h14', stroke: WOOD_D, w: 0.8 }, { d: circle(12, 12, 2), stroke: BRASS, w: 1.3 }],
  portal: [{ d: circle(12, 12, 8.6), fill: 'rgba(120,90,220,.45)', stroke: '#b896ff', w: 2.2 }, { d: 'M12 7.5a4.5 4.5 0 1 1-4.3 5.8', stroke: '#e6dbff', w: 1.3 }],
  gate: [{ d: 'M3 21V9a9 9 0 0 1 18 0v12h-3.5V9.5a5.5 5.5 0 0 0-11 0V21z', fill: STONE, stroke: DARK, w: 1 }, { d: 'M8 13h8M8 17h8M10 10.5v10M14 10.5v10', stroke: WOOD, w: 1.2 }],
  path: [{ d: 'M4 12h13M13 7l5 5-5 5', stroke: DARK, w: 4 }, { d: 'M4 12h13M13 7l5 5-5 5', stroke: PAPER, w: 2.2 }],
  item: [{ d: 'M12 5l1.7 5.3L19 12l-5.3 1.7L12 19l-1.7-5.3L5 12l5.3-1.7z', fill: BRASS, stroke: DARK, w: 0.9 }],
  potion: [
    { d: 'M10 2.8h4v4.6l4.4 7.4a4 4 0 0 1-3.4 6.2H9a4 4 0 0 1-3.4-6.2L10 7.4z', fill: 'rgba(230,236,240,.35)', stroke: DARK, w: 1.1 },
    { d: 'M6.6 14.6h10.8l1 1.8a2.8 2.8 0 0 1-2.4 4.2H8a2.8 2.8 0 0 1-2.4-4.2z', fill: 'tint' },
    { d: 'M9.4 2.8h5.2', stroke: WOOD_D, w: 2 },
  ],
  padlock: [
    { d: 'M8.2 11V8.6a3.8 3.8 0 0 1 7.6 0V11', stroke: DARK, w: 3.6 },
    { d: 'M8.2 11V8.6a3.8 3.8 0 0 1 7.6 0V11', stroke: IRON, w: 1.8 },
    { d: 'M5.8 11h12.4v9.4H5.8z', fill: BRASS, stroke: DARK, w: 1.2 },
    { d: 'M12 14.3v2.8', stroke: DARK, w: 1.8 },
  ],
  unknown: [{ d: circle(12, 12, 7), fill: '#6a6f78', stroke: DARK, w: 1.1 }, { d: 'M9.6 9.6a2.6 2.6 0 1 1 3.4 2.5c-.7.3-1 .8-1 1.5v.6M12 17h.01', stroke: '#fff', w: 1.6 }],

  // ---------------------------------------------------------------- glyphs inside character tokens (cc / bg)
  axe: [{ d: 'M6.5 20.5L16.5 6', stroke: 'cc', w: 2.2 }, { d: 'M13.6 4c4.2-.3 6.7 2.7 6.6 6.4l-3.2.8-4.4-4.3z', fill: 'cc' }],
  sword: [{ d: 'M12 2.5l1.6 3.2v9.1h-3.2V5.7z', fill: 'cc' }, { d: 'M7.8 15h8.4M12 15.5v5', stroke: 'cc', w: 2.2 }],
  shield: [{ d: 'M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z', fill: 'cc' }],
  shield_cross: [{ d: 'M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z', fill: 'cc' }, { d: 'M12 7.2v9M8.6 10.6h6.8', stroke: 'bg', w: 2 }],
  bow: [{ d: 'M7.5 3c7 3 7 15 0 18', stroke: 'cc', w: 2.1 }, { d: 'M7.5 3v18', stroke: 'cc', w: 0.9 }, { d: 'M4.5 12h14M15.5 9l3 3-3 3', stroke: 'cc', w: 1.7 }],
  eye: [{ d: 'M2.5 12c3-4.8 6.6-6.8 9.5-6.8s6.5 2 9.5 6.8c-3 4.8-6.6 6.8-9.5 6.8s-6.5-2-9.5-6.8z', stroke: 'cc', w: 1.9 }, { d: circle(12, 12, 2.8), fill: 'cc' }],
  dagger: [{ d: 'M12 2l2.1 11.2H9.9z', fill: 'cc' }, { d: 'M8.4 13.8h7.2M12 14.2v6.3', stroke: 'cc', w: 2.2 }],
  star: [{ d: 'M12 2.8l2.3 5.6 6 .5-4.6 3.9 1.4 5.9L12 15.5l-5.1 3.2 1.4-5.9-4.6-3.9 6-.5z', fill: 'cc' }],
  cross: [{ d: 'M10 3.5h4v6.5h6.5v4H14v6.5h-4V14H3.5v-4H10z', fill: 'cc' }],
  speech: [{ d: 'M3.5 4.5h17v10.5h-8.5l-4.5 4.5V15h-4z', fill: 'cc' }],
  gem: [{ d: 'M12 3l7.5 9L12 21 4.5 12z', fill: 'cc' }, { d: 'M4.5 12h15', stroke: 'bg', w: 1.2 }],
  compass: [{ d: 'M12 2l2.6 7.4L22 12l-7.4 2.6L12 22l-2.6-7.4L2 12l7.4-2.6z', fill: 'cc' }],
  goblin: [{ d: 'M3.5 7.5l5.5 3.2h6l5.5-3.2-2.2 6.4c-1.2 4-3.8 6.1-6.3 6.1s-5.1-2.1-6.3-6.1z', fill: 'cc' }, { d: 'M9.6 13.3h.01M14.4 13.3h.01', stroke: 'bg', w: 2.6 }],
  orc: [{ d: 'M6 8c0-3.1 2.8-5 6-5s6 1.9 6 5v5c0 4-2.8 7-6 7s-6-3-6-7z', fill: 'cc' }, { d: 'M9.2 15l.9 3.2M14.8 15l-.9 3.2M9.5 10.5h.01M14.5 10.5h.01', stroke: 'bg', w: 1.8 }],
  claws: [{ d: 'M6.5 4c2 5 2 11 0 16M12 3c2 6 2 12 0 18M17.5 4c2 5 2 11 0 16', stroke: 'cc', w: 2.2 }],
  skull: [{ d: 'M12 3c5 0 8 3 8 7 0 3-2 4.2-3 5v3.5H7V15c-1-.8-3-2-3-5 0-4 3-7 8-7z', fill: 'cc' }, { d: 'M9 10h.01M15 10h.01M10.5 18.5v-2M13.5 18.5v-2', stroke: 'bg', w: 2.6 }],
  hood: [{ d: 'M12 2c5 3 7.5 9 7.5 17.5h-15C4.5 11 7 5 12 2z', fill: 'cc' }, { d: 'M12 8.6c2 1 3 3.2 3 6.4H9c0-3.2 1-5.4 3-6.4z', fill: 'bg' }],
  flame: [{ d: 'M12 2.5c4 4 5.6 8.2 3 12.2-1.3 2-4.7 2-6 0-2.6-4-1-8.2 3-12.2z', fill: 'cc' }],
  crown: [{ d: 'M3 18.5l1.8-11.2 4.4 5 2.8-7.3 2.8 7.3 4.4-5L21 18.5z', fill: 'cc' }],
  teeth: [{ d: 'M3.5 7h17v10h-17z', fill: 'cc' }, { d: 'M5 11l1.6 2.4L8.2 11l1.6 2.4 1.6-2.4 1.6 2.4 1.6-2.4 1.6 2.4 1.6-2.4 1.6 2.4', stroke: 'bg', w: 1.3 }],
  slime: [{ d: 'M3.5 18.5c0-6.5 4-12 8.5-12s8.5 5.5 8.5 12z', fill: 'cc' }, { d: 'M9.5 13.5h.01M14.5 13.5h.01', stroke: 'bg', w: 2.6 }],
  person: [{ d: `${circle(12, 7.8, 4)}M4.5 21c0-5 3.5-8 7.5-8s7.5 3 7.5 8z`, fill: 'cc' }],
  paw: [{ d: `M12 12.5c3.2 0 5.2 3 5.2 5.2 0 1.6-1.6 2.3-5.2 2.3s-5.2-.7-5.2-2.3c0-2.2 2-5.2 5.2-5.2z${circle(6.2, 10, 1.9)}${circle(9.6, 6.4, 1.9)}${circle(14.4, 6.4, 1.9)}${circle(17.8, 10, 1.9)}`, fill: 'cc' }],
  helmet: [{ d: 'M4.5 15c0-6 3.3-11 7.5-11s7.5 5 7.5 11v3h-15z', fill: 'cc' }, { d: 'M12 8v8M8 13.5h8', stroke: 'bg', w: 1.6 }],
  scroll: [{ d: 'M6 4h11a2.5 2.5 0 0 1 0 5H8v11H6z', fill: 'cc' }, { d: 'M9 12h7M9 15.5h7', stroke: 'cc', w: 1.6 }],
  bang: [{ d: 'M10.4 3.5h3.2l-.6 11h-2zM12 17.2a1.8 1.8 0 1 1 0 3.6 1.8 1.8 0 0 1 0-3.6z', fill: 'cc' }],
} satisfies Record<string, IconDef>;

export type IconName = keyof typeof ICONS;

const TINTS: Record<string, string> = { red: '#e0524b', green: '#4fbf6a', blue: '#4f93e8', gold: '#e8c04a', bronze: '#c98a3e', copper: '#d0804a',
  frost: '#86d7ff', thunder: '#f0d64a', hex: '#b67ae6', fire: '#f07a3a', rune: '#9f8cff', bone: '#e6dcc6', iron: '#c9ced6', rusty: '#b0703a' };
const tintOf = (ref: string, fallback: string) => {
  for (const [k, c] of Object.entries(TINTS)) if (ref.includes(k)) return c;
  return fallback;
};

/** The pictogram of a world object or a loose item in its current state (chest ≠ crate, open door ≠ closed). */
export function objectIcon(o: { ref: string; kind: string; subtype?: string | null; state?: string | null }): { icon: IconName; tint: string } {
  const ref = o.ref, st = o.state ?? '';
  const t = (icon: IconName, fallback = BRASS) => ({ icon, tint: tintOf(ref, fallback) });
  if (o.kind === 'loose') return t('item');
  switch (o.subtype) {
    case 'container': {
      const open = st === 'open';
      if (/crate/.test(ref)) return t(open ? 'crate_open' : 'crate');
      if (/barrel/.test(ref)) return t('barrel');
      if (/sack|basket|stash/.test(ref)) return t('sack');
      if (/shelf|cupboard|dresser|stand|rack/.test(ref)) return t('shelf');
      if (/coffin|sarcophag/.test(ref)) return t('coffin');
      if (/grave|bone_pile/.test(ref)) return t('grave');
      return t(open ? 'chest_open' : 'chest');
    }
    case 'door': {
      const open = st === 'open' || st === 'broken';
      if (/portcullis/.test(ref)) return t(open ? 'portcullis_open' : 'portcullis', IRON);
      if (/secret/.test(ref) && !open) return t('secret_door');
      if (/barricade/.test(ref) || st === 'barred') return t(open ? 'door_open' : 'door_barred');
      return t(open ? 'door_open' : 'door');
    }
    case 'key': return t('key', BRASS);
    case 'trap':
      if (st === 'disarmed') return t('trap_off');
      return /rune|glyph/.test(ref) ? t('rune', '#f07a3a') : t('trap');
    case 'mechanism':
      if (/lever/.test(ref)) return t(st === 'down' ? 'lever_down' : 'lever_up', '#e0524b');
      if (/plate/.test(ref)) return t('plate');
      if (/bell/.test(ref)) return t('bell');
      return t('wheel');
    case 'obstacle':
      if (/boulder/.test(ref)) return t('boulder');
      if (/rubble|cave_in|cliff/.test(ref)) return t('rubble');
      if (/tree/.test(ref)) return t('log');
      if (/thorn/.test(ref)) return t('thorns');
      if (/web/.test(ref)) return t('web');
      if (/chasm/.test(ref)) return t('chasm');
      if (/flood/.test(ref)) return t('water');
      if (/palisade/.test(ref)) return t('palisade');
      if (/bridge/.test(ref)) return t('bridge');
      if (/barrier/.test(ref)) return t('barrier');
      return t('boulder');
    case 'story_object':
      if (/notice/.test(ref)) return t('notice');
      if (/tome/.test(ref)) return t('tome');
      if (/crystal|heart/.test(ref)) return t('crystal');
      if (/grave|memorial/.test(ref)) return t('grave');
      if (/medallion|seal/.test(ref)) return t('medallion');
      if (/altar|shrine/.test(ref)) return t('altar');
      return t('obelisk');
    case 'environment':
      if (/campfire|hearth/.test(ref)) return t(st === 'used' ? 'ash' : 'campfire');
      if (/well|fountain|spring/.test(ref)) return t('well');
      if (/hay/.test(ref)) return t('hay');
      if (/mushroom/.test(ref)) return t('mushrooms');
      if (/sconce/.test(ref)) return t('sconce');
      if (/beehive/.test(ref)) return t('beehive');
      if (/crystal/.test(ref)) return t('crystal');
      if (/stone/.test(ref)) return t('boulder');
      return t('bush');
    case 'transition':
      if (/stairs/.test(ref)) return t('stairs');
      if (/cave|crawl|crypt/.test(ref)) return t('cave');
      if (/trapdoor/.test(ref)) return t('hatch');
      if (/portal/.test(ref)) return t('portal', '#9f8cff');
      if (/gate/.test(ref)) return t('gate');
      return t('path');
    default:
      return t('unknown');
  }
}

const CLASS_GLYPH: Record<string, IconName> = {
  berserker: 'axe', warrior: 'sword', guardian: 'shield', paladin: 'shield_cross', ranger: 'bow', scout: 'eye', rogue: 'dagger',
  mage: 'star', healer: 'cross', envoy: 'speech', fortune_seeker: 'gem', wanderer: 'compass',
};
const ENEMY_GLYPH: Record<string, IconName> = {
  bandit: 'dagger', goblin: 'goblin', orc: 'orc', beast: 'claws', skeleton: 'skull', undead: 'skull', cultist: 'hood', mage: 'hood',
  elemental: 'flame', boss: 'crown', mimic: 'teeth', slime: 'slime',
};

/** The glyph inside a character token: the hero's class, the enemy's family, the NPC's calling. null = initials. */
export function charGlyph(ch: { side: string; ref: string; class_id?: string | null }): IconName | null {
  if (ch.side === 'hero') return CLASS_GLYPH[(ch.class_id ?? '').split('.').pop() ?? ''] ?? null;
  const fam = ch.ref.split('.')[1] ?? '';
  if (ch.side === 'enemy') return ENEMY_GLYPH[fam] ?? 'claws';
  if (/dog/.test(ch.ref)) return 'paw';
  if (fam === 'guard') return 'helmet';
  if (fam === 'sage') return 'scroll';
  if (fam === 'quest_giver') return 'bang';
  return 'person';
}

/** Each hero keeps one colour everywhere (token on every map, chip in the panels); never red (enemies) or gold (NPCs). */
export const HERO_COLORS = ['#3f8cff', '#e8873a', '#2fb3a0', '#b05fd6', '#7fbf3f', '#e0607e'] as const;
export function heroColor(index: number): string {
  return HERO_COLORS[((index % HERO_COLORS.length) + HERO_COLORS.length) % HERO_COLORS.length];
}

/** A built-in picture for an inventory entry when the local media pack has none (by the definition's kind). */
export function itemIcon(d: { id: string; kind?: string; subtype?: string | null; slot?: string | null; category?: string | null }): { icon: IconName; tint?: string; glyph?: boolean } | null {
  const ref = d.id;
  switch (d.kind) {
    case 'weapon':
      return { icon: d.category === 'ranged' ? (/dagger|knife|knives|javelin/.test(ref) ? 'dagger' : 'bow') : d.category === 'magic' ? 'star'
        : /dagger|knife|knives|rapier/.test(ref) ? 'dagger' : /axe/.test(ref) ? 'axe' : 'sword', glyph: true };
    case 'gear':
      return d.slot === 'accessory' ? { icon: 'medallion' } : d.slot === 'armor' ? { icon: 'helmet', glyph: true } : { icon: 'shield', glyph: true };
    case 'consumable':
      return /scroll/.test(ref) ? { icon: 'scroll', glyph: true }
        : { icon: 'potion', tint: /heal/.test(ref) ? '#d8443c' : /mana|magic/.test(ref) ? '#4f93e8' : '#4fbf6a' };
    case 'tool':
      return { icon: 'wheel' };
    case 'ability':
      return { icon: 'star', glyph: true };
    case 'item':
      return /document|note|letter|map|chart|journal|page/.test(ref) ? { icon: 'scroll', glyph: true }
        : /valuable|gem|coin|jewel/.test(ref) ? { icon: 'gem', glyph: true } : /trophy/.test(ref) ? { icon: 'crown', glyph: true } : { icon: 'item' };
    case 'world_object':     // portable world objects: keys (codes, seals too) and story things
      return d.subtype === 'key' ? { icon: 'key', tint: tintOf(ref, BRASS) } : { icon: 'tome' };
    default:
      return null;
  }
}

// ------------------------------------------------------------------ canvas

const pathCache = new Map<string, Path2D>();
function path2d(d: string): Path2D {
  let p = pathCache.get(d);
  if (!p) {
    p = new Path2D(d);
    pathCache.set(d, p);
  }
  return p;
}

/** Draw an icon centred at (cx, cy), `size` px wide (canvas units). */
export function drawIcon(g: CanvasRenderingContext2D, name: IconName, cx: number, cy: number, size: number, colors: { cc?: string; bg?: string; tint?: string } = {}) {
  const def: IconDef = ICONS[name];
  const k = size / 24;
  g.save();
  g.translate(cx - size / 2, cy - size / 2);
  g.scale(k, k);
  g.lineJoin = 'round';
  g.lineCap = 'round';
  const col = (c: string) => (c === 'cc' ? colors.cc ?? '#fff' : c === 'bg' ? colors.bg ?? '#000' : c === 'tint' ? colors.tint ?? BRASS : c);
  for (const s of def) {
    const p = path2d(s.d);
    if (s.fill) {
      g.fillStyle = col(s.fill);
      g.fill(p);
    }
    if (s.stroke) {
      g.strokeStyle = col(s.stroke);
      g.lineWidth = s.w ?? 1.5;
      g.stroke(p);
    }
  }
  g.restore();
}
