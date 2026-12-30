/**
 * B5: the places in the scenes which a finished hand-over (`d10/`) may fill with its own choreography. Where it has none, or
 * where its module throws, the scene draws what it drew before: a hand-over adds pictures and can take nothing away.
 *
 * A module draws the moment `ageMs` of its show on a clear transparent sheet of its own; the sheet is laid on the field by
 * its anchor. The clock, the choice of the variant and the moment it begins belong to the scene.
 *
 * Two rounds of it are understood. Up to D10.1 a module knows only its whole picture: a blow on the hill is taken only while
 * all ten of its circle are open, and Fedor's stop is his show held at its moment. From D10.2 on (`CONTRACT` 2) a module is
 * told who may be seen, and has a pose of its own to stand in. The ritual then stands on the hill all the time, at one size.
 */
import { openFiles, type Bank } from './bank';
import { CONTRACT, DETAILS, FOOTING, MANIFEST, REVISION, SLOTS, type Drawn, type Show } from './d10';

export const hasSlot = (id: string | undefined): id is string => !!id && Object.hasOwn(SLOTS, id);
/** Length of a show of the hand-over, seconds; null = there is none. */
export const slotLength = (id: string | undefined): number | null => (hasSlot(id) ? SLOTS[id].ms / 1000 : null);

export { CONTRACT, DETAILS, FOOTING };
/** What of a hand-over runs here and what of it has failed: for the diagnostics of the page, never for the players. */
export const handOver = { revision: REVISION, manifest: MANIFEST, contract: CONTRACT, open: new Map<string, number>(), /** what a frame of a show has cost the graphics card, ms */ price: {} as Record<string, number>, failed: [] as { slot: string; variant: string; ms: number; error: string }[] };

export interface Lay { variant?: string; /** ms of its show */ age: number; /** ms of the page's clock */ now: number; still?: boolean; /** the point of the field its anchor stands on; none = the same point */ at?: readonly [number, number]; alpha?: number; /** who of the show is open on the map now */ visibleIds?: readonly string[]; /** one foreground of the moment alone */ detail?: string;
  /** the ritual after so many blows; `rest`: nobody strikes now, it is only alive by `now` */ spent?: number; rest?: boolean; /** false = the map has a grass of its own */ grass?: boolean;
  /** open cells of the heroes a module may lay something under */ heroCells?: readonly (readonly [number, number])[];
  /** B5.3: the first stroke of the show closes all of `to`, which is as large as its sheet: it is painted there and not carried over */ whole?: boolean }
export interface Slots {
  has(id: string): boolean;
  /** what the module says of its moment; null = nothing has been drawn, the scene has to draw its own picture */
  lay(to: CanvasRenderingContext2D, id: string, l: Lay): Drawn | null;
  /** what a frame of the show costs this graphics card, ms; asked before it is wanted: three frames of it are drawn for that */
  price(id: string): number;
  close(): void;
}
interface Sheet { c: HTMLCanvasElement; g: CanvasRenderingContext2D; told: string; said: Drawn }
type Images = Readonly<Record<string, CanvasImageSource>>;

/** A variant has the show of its slot and what it says of its own; null = the hand-over does not know it. */
export function showOf(id: string, variant = 'default'): Show | null {
  const slot = SLOTS[id];
  return !slot ? null : Object.hasOwn(slot.variants, variant) ? { ...slot, ...slot.variants[variant] } : variant === 'default' ? slot : null;
}

/** Moments of a show at which each of its shots has been on the screen once. */
const REHEARSED = [.03, .14, .24, .35, .46, .57, .68, .79, .9, .99];

/** `rehearse`: every show is drawn through once while the map is still dark. The graphics card meets a picture or a shape for the
 * first time there, and not in the middle of the story, where it cost up to six frames at once. */
export async function openSlots(names: readonly string[], rehearse = false): Promise<Slots> {
  const mine = names.filter(hasSlot), shows = mine.flatMap((id) => [SLOTS[id], ...Object.values(SLOTS[id].variants)]);
  const bank: Bank = await openFiles([...new Set(shows.flatMap((x) => x.assets ?? []))]);
  const sheets = new Map<string, Sheet>(), bad = new Set<string>();
  const sheetOf = (id: string): Sheet => {
    let s = sheets.get(id);
    if (!s) {
      const [width, height] = SLOTS[id].size, c = Object.assign(document.createElement('canvas'), { width, height });
      sheets.set(id, s = { c, g: c.getContext('2d')!, told: '', said: {} });
    }
    return s;
  };
  // a show gets the pictures of its own list, by their whole paths
  const lists = new Map<string, Images>();
  const imagesOf = (key: string, { assets }: Show): Images => {
    let own = lists.get(key);
    if (!own) lists.set(key, own = Object.fromEntries(assets.map((a) => [a, bank.images[a]])));
    return own;
  };
  for (const id of mine) handOver.open.set(id, (handOver.open.get(id) ?? 0) + 1);
  for (const id of rehearse ? mine : []) {
    const { c, g } = sheetOf(id);
    try {
      for (const k of REHEARSED) {
        g.reset();
        SLOTS[id].draw(g, { variant: 'default', ageMs: SLOTS[id].ms * k, nowMs: 0, still: false, assets: imagesOf(id, SLOTS[id]) });
        (await createImageBitmap(c, 0, 0, 1, 1)).close();      // the drawing is really done now, and nothing is read back
      }
    } catch { /* what cannot be drawn says so when it is asked for */ }
    g.reset();
  }
  const has = (id: string) => mine.includes(id) && !bad.has(id);
  return {
    has,
    price(id) {
      if (!has(id)) return 0;
      // one point of the finished sheet is read to know that the card is ready with it: off a copy, for a sheet that is read
      // itself would be taken away from the card
      const { c, g } = sheetOf(id), eye = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!, x = SLOTS[id];
      const done = () => { eye.drawImage(c, c.width >> 1, c.height >> 1, 1, 1, 0, 0, 1, 1); eye.getImageData(0, 0, 1, 1); }, cost: number[] = [];
      try {
        done();
        for (let i = 0; i < 3; i++) {
          const at = performance.now();
          g.reset();
          x.draw(g, { variant: 'default', ageMs: x.ms / 2 + i, nowMs: 0, still: false, assets: imagesOf(id, x) });
          done();
          cost.push(performance.now() - at);
        }
      } catch { /* what cannot be drawn says so when it is asked for */ }
      g.reset();
      return cost.length ? handOver.price[id] = Math.round(Math.min(...cost) * 10) / 10 : 0;
    },
    lay(to, id, { variant = 'default', age, now, still = false, at, alpha = 1, visibleIds, detail, spent, rest, grass, heroCells, whole = false }) {
      const x = has(id) ? showOf(id, variant) : null;
      if (!x) return null;
      const s = sheetOf(id);
      // the same moment of the same picture is not painted twice
      const ms = Math.max(0, Math.min(x.ms, age)), told = `${variant}/${ms}/${still}/${visibleIds?.join() ?? '*'}/${detail ?? ''}/${spent ?? ''}${rest ? `@${now}` : ''}/${grass ?? ''}/${heroCells?.join(';') ?? ''}`;
      if (whole || told !== s.told) {
        const g = whole ? to : s.g;
        g.reset();
        try {
          const said = x.draw(g, { variant, ageMs: ms, nowMs: now, still, assets: imagesOf(`${id}/${variant}`, x), ...(visibleIds ? { visibleIds } : {}), ...(detail ? { detail } : {}),
            ...(spent == null ? {} : { spent }), ...(rest ? { staticPose: true, control: false } : {}), ...(grass == null ? {} : { grass }), ...(heroCells ? { heroCells } : {}) });
          s.said = said && typeof said === 'object' ? said : {};
          if (whole) return s.said;
          s.told = told;
        } catch (e) {
          bad.add(id);
          g.reset();
          handOver.failed.push({ slot: id, variant, ms: Math.round(ms), error: (e instanceof Error ? e.message : String(e)).slice(0, 160) });
          console.warn(`B5: ${id} of the hand-over does not draw, the own picture takes its place`, e);
          return null;
        }
      }
      to.save();
      to.globalAlpha *= alpha;
      to.drawImage(s.c, (at?.[0] ?? x.anchor[0]) - x.anchor[0], (at?.[1] ?? x.anchor[1]) - x.anchor[1]);
      to.restore();
      return s.said;
    },
    close() {
      for (const id of mine) if (handOver.open.get(id) === 1) handOver.open.delete(id); else handOver.open.set(id, handOver.open.get(id)! - 1);
      bank.close();
      lists.clear();
      for (const { c } of sheets.values()) c.width = c.height = 0;
      sheets.clear();
      mine.length = 0;
    },
  };
}
