/**
 * B5: the pictures of the scenes, each once in memory however many layers and screens of the page ask for it. A map takes
 * only the names that are really asked for on it (`art.json`, recorded over every show and every look), decoded before the
 * first frame. When nobody holds a picture it goes after a while: a passage back onto the map just left finds it there.
 */
import art from './art.json';
import { fileOf } from './d10';

export type Images = Record<string, ImageBitmap>;
export type Engine = keyof typeof art.banks;
const FILES = import.meta.glob('./art/*', { query: '?url', import: 'default', eager: true }) as Record<string, string>;
const URLS = new Map(Object.entries(FILES).map(([path, url]) => [path.slice(6).replace(/\.\w+$/, ''), url]));
const KEEP_MS = 20000, AT_ONCE = 6;

interface Held { n: number; picture: Promise<ImageBitmap>; timer: number }
const held = new Map<string, Held>();
let busy = 0;
const queue: (() => void)[] = [];

async function decode(id: string): Promise<ImageBitmap> {
  const url = URLS.get(id) ?? fileOf(id);
  if (!url) throw new Error(`no picture ${id}`);
  if (busy >= AT_ONCE) await new Promise<void>((go) => { queue.push(go); });
  busy++;
  try {
    if (/\.svg|^data:image\/svg/.test(url)) {             // a drawing in lines has no pixels of its own until an element lays it
      const im = new Image();
      im.src = url;
      await im.decode();
      return await createImageBitmap(im);
    }
    for (let left = 2; ; left--) {                         // one lost answer of the network is no reason to lose the whole map
      try {
        const r = await fetch(url);
        if (!r.ok) throw new Error(`picture ${id}: ${r.status}`);
        return await createImageBitmap(await r.blob());
      } catch (e) {
        if (!left) throw e;
        await new Promise((go) => window.setTimeout(go, 250));
      }
    }
  } finally {
    busy--;
    queue.shift()?.();
  }
}

function take(id: string): Promise<ImageBitmap> {
  let h = held.get(id);
  if (!h) {
    h = { n: 0, picture: decode(id), timer: 0 };
    const mine = h;
    mine.picture.catch(() => { if (held.get(id) === mine) held.delete(id); });        // the next one asks for it again
    held.set(id, h);
  }
  window.clearTimeout(h.timer);
  h.n++;
  return h.picture;
}

function give(id: string): void {
  const h = held.get(id);
  if (!h || --h.n > 0) return;
  h.timer = window.setTimeout(() => {
    if (h.n > 0 || held.get(id) !== h) return;
    held.delete(id);
    void h.picture.then((im) => im.close(), () => undefined);
  }, KEEP_MS);
}

/** How many pictures are in memory now (for the checks). */
export const heldPictures = (): number => held.size;

/** Pictures of a hand-over by the names it gives them itself. */
export async function openFiles(names: readonly string[]): Promise<Bank> {
  const ids = [...names], got = await Promise.allSettled(ids.map(take)), images: Images = {};
  const close = () => { for (const id of ids.splice(0)) give(id); };
  const bad = got.find((g) => g.status === 'rejected');
  if (bad) { close(); throw (bad as PromiseRejectedResult).reason; }
  names.forEach((k, i) => { images[k] = (got[i] as PromiseFulfilledResult<ImageBitmap>).value; });
  return { images, close };
}

declare global { interface Window { tbB5Use?: Record<string, Set<string>> } }

export interface Bank { images: Images; close(): void }
/** `use`: which list of names, e.g. `rooms/house`; none = everything of the engine. */
export async function openBank(engine: Engine, use: string): Promise<Bank> {
  const all = art.banks[engine] as Record<string, string>, names = (art.use as Record<string, string[]>)[use] ?? Object.keys(all);
  const ids = names.map((k) => all[k]);
  const got = await Promise.allSettled(ids.map(take));
  const close = () => { for (const id of ids.splice(0)) give(id); };
  const bad = got.find((g) => g.status === 'rejected');
  if (bad) { close(); throw (bad as PromiseRejectedResult).reason; }
  const images: Images = {};
  names.forEach((k, i) => { images[k] = (got[i] as PromiseFulfilledResult<ImageBitmap>).value; });
  const log = typeof window !== 'undefined' ? window.tbB5Use : undefined, asked = log && (log[use] ??= new Set());
  return { close, images: new Proxy(images, { get(o, k) {
    if (typeof k !== 'string') return undefined;
    asked?.add(k);                                  // the viewer's recording of what is really asked for
    return o[k] ?? nothing(use, k);
  } }) };
}
/** A name outside the list would be a mistake of the build: the scene goes on without that one picture, and says so once. */
const absent = new Map<string, ImageBitmap>();
function nothing(use: string, name: string): ImageBitmap {
  const key = `${use}/${name}`;
  let im = absent.get(key);
  if (!im) {
    console.warn(`B5: no picture ${key}`);
    im = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }) as unknown as ImageBitmap;
    absent.set(key, im);
  }
  return im;
}
export const urlOf = (engine: Engine, name: string): string => URLS.get((art.banks[engine] as Record<string, string>)[name]) ?? '';
export const namesOf = (engine: Engine): string[] => Object.keys(art.banks[engine]);
