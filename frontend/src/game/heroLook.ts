/**
 * B5.2: how a hero of «The Seventh Spoon» looks — the same person in the choice, on the board and in the cards. The key
 * comes from the server (`look`, the ready-made hero this one was made from), never from a colour, a name or the order.
 * A picture has four states: `none` (the campaign has no pictures of heroes, the token of old), `wait` (it is on its way:
 * only the shadow and the owner's mark are drawn, never the old pictogram), `ok`, and `lost` (it did not come, or nothing
 * is known of this hero): a stand-in that cannot be taken for a painted hero, and a line in the console.
 */
import list from './scene/witches/heroes/heroes.json';
import { storyMap } from './scene/witches/maps';

const FILES = import.meta.glob('./scene/witches/heroes/*.webp', { query: '?url', import: 'default', eager: true }) as Record<string, string>;
const KNOWN = list as Readonly<Record<string, { file: string; w: number; h: number }>>;
const TRIES = 3, AGAIN_MS = 15000;

/** The board was drawn on cells of 112 and of 56 px: on the small ones a hero takes a little more of the cell. */
const SMALL_CELLS = new Set(['sp.map.wood.i2.n33', 'sp.map.slope.n33', 'sp.map.mill.i1.n33']);
export const heroSpan = (map: string | undefined): number => (map && SMALL_CELLS.has(map) ? 1.05 : 0.964);

export type LookState = 'none' | 'wait' | 'ok' | 'lost';
export interface HeroLook { state: LookState; w: number; h: number; mips: readonly (HTMLCanvasElement | ImageBitmap)[]; fallen: HTMLCanvasElement | null }
const NONE: HeroLook = { state: 'none', w: 1, h: 1, mips: [], fallen: null };
const UNKNOWN: HeroLook = { ...NONE, state: 'lost' };

interface Held { look: HeroLook; until: number }
const held = new Map<string, Held>();
const told = new Set<string>();
const listeners = new Set<() => void>();
let version = 0;
const changed = () => { version++; for (const f of listeners) f(); };
export const subscribeLooks = (f: () => void) => { listeners.add(f); return () => { listeners.delete(f); }; };
export const looksVersion = () => version;

const known = (look: string | null | undefined): look is string => !!look && Object.hasOwn(KNOWN, look);
const url = (look: string, face: boolean) => FILES[`./scene/witches/heroes/${KNOWN[look].file}${face ? '.face' : ''}.webp`] ?? null;
/** The address of a hero's picture (the whole figure or the face), null when there is none. */
export const heroUrl = (look: string | null | undefined, face = false): string | null => (known(look) ? url(look, face) : null);

function diagnose(what: string): void {
  if (told.has(what)) return;
  told.add(what);
  console.warn(`hero look: ${what}`);
}

/** Halves of the picture: a figure of 60 px is taken from the nearest larger one and keeps its face and fingers clean. */
function halves(im: ImageBitmap): (HTMLCanvasElement | ImageBitmap)[] {
  const out: (HTMLCanvasElement | ImageBitmap)[] = [im];
  for (let w = im.width >> 1, h = im.height >> 1; Math.max(w, h) >= 72; w >>= 1, h >>= 1) {
    const c = document.createElement('canvas');
    c.width = w;
    c.height = h;
    const g = c.getContext('2d');
    if (!g) break;
    g.imageSmoothingQuality = 'high';
    g.drawImage(out[out.length - 1], 0, 0, w, h);
    out.push(c);
  }
  return out;
}

/** The fallen one: the same picture without its colours. */
function pale(from: HTMLCanvasElement | ImageBitmap): HTMLCanvasElement | null {
  const c = document.createElement('canvas');
  c.width = from.width;
  c.height = from.height;
  const g = c.getContext('2d');
  if (!g) return null;
  g.filter = 'grayscale(.82) brightness(.74)';
  g.drawImage(from, 0, 0);
  return c;
}

async function load(look: string): Promise<HeroLook> {
  const at = url(look, false);
  if (!at) throw new Error('no file');
  for (let left = TRIES - 1; ; left--) {
    try {
      const r = await fetch(at);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const im = await createImageBitmap(await r.blob()), mips = halves(im);
      return { state: 'ok', w: im.width, h: im.height, mips, fallen: pale(mips[Math.min(1, mips.length - 1)]) };
    } catch (e) {
      if (!left) throw e;
      await new Promise((go) => window.setTimeout(go, 300));
    }
  }
}

function ask(look: string): HeroLook {
  const had = held.get(look);
  if (had && (had.look.state !== 'lost' || Date.now() < had.until)) return had.look;
  const mine: Held = { look: { state: 'wait', w: KNOWN[look].w, h: KNOWN[look].h, mips: [], fallen: null }, until: 0 };
  held.set(look, mine);
  load(look).then((got) => { mine.look = got; }, (e: unknown) => {
    mine.look = { ...mine.look, state: 'lost' };
    mine.until = Date.now() + AGAIN_MS;                  // the next change of the board after that asks for it again
    diagnose(`${look}: ${e instanceof Error ? e.message : String(e)}`);
  }).finally(changed);
  return mine.look;
}

/** The picture of this hero now; the first call starts loading it. On the maps of another campaign nothing changes. */
export function heroLook(hero: { look?: string | null; class_id?: string | null }, map?: string): HeroLook {
  if (known(hero.look)) return ask(hero.look);
  if (!map || !storyMap(map)) return NONE;
  diagnose(`no picture for ${hero.look ?? hero.class_id ?? 'a hero without a class'}`);
  return UNKNOWN;
}

/** Whether the pictures of these heroes are already here (or known not to come). */
export const looksReady = (heroes: readonly { look?: string | null }[]): boolean => heroes.every((h) => !known(h.look) || ask(h.look).state !== 'wait');
