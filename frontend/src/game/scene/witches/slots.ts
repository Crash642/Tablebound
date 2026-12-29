/**
 * B5: the places in the scenes which a finished hand-over (`d10/`) may fill with its own choreography. Where it has none, or
 * where its module throws, the scene draws what it drew before: a hand-over adds pictures and can take nothing away.
 *
 * A module draws the moment `ageMs` of its show on a clear transparent sheet of its own; the sheet is laid on the field by
 * its anchor. The clock, the choice of the variant and the moment it begins belong to the scene.
 */
import { openFiles, type Bank } from './bank';
import { SLOTS } from './d10';

export const hasSlot = (id: string | undefined): id is string => !!id && Object.hasOwn(SLOTS, id);
/** Length of a show of the hand-over, seconds; null = there is none. */
export const slotLength = (id: string | undefined): number | null => (hasSlot(id) ? SLOTS[id].ms / 1000 : null);

export interface Lay { variant?: string; /** ms of its show */ age: number; /** ms of the page's clock */ now: number; still?: boolean; /** the point of the field its anchor stands on; none = the same point */ at?: readonly [number, number]; alpha?: number }
export interface Slots {
  has(id: string): boolean;
  /** false = nothing has been drawn, the scene has to draw its own picture */
  lay(to: CanvasRenderingContext2D, id: string, l: Lay): boolean;
  close(): void;
}
interface Sheet { c: HTMLCanvasElement; g: CanvasRenderingContext2D; told: string }

export async function openSlots(names: readonly string[]): Promise<Slots> {
  const mine = names.filter(hasSlot), bank: Bank = await openFiles([...new Set(mine.flatMap((id) => SLOTS[id].assets))]);
  const sheets = new Map<string, Sheet>(), bad = new Set<string>();
  const has = (id: string) => mine.includes(id) && !bad.has(id);
  return {
    has,
    lay(to, id, { variant = 'default', age, now, still = false, at, alpha = 1 }) {
      if (!has(id)) return false;
      const x = SLOTS[id], known = variant === 'default' || x.variants.includes(variant);
      if (!known) return false;
      let s = sheets.get(id);
      if (!s) {
        const c = Object.assign(document.createElement('canvas'), { width: x.size[0], height: x.size[1] });
        sheets.set(id, s = { c, g: c.getContext('2d')!, told: '' });
      }
      // the same moment of the same picture is not painted twice
      const ms = Math.max(0, Math.min(x.lone[variant] ?? x.ms, age)), told = `${variant}/${still ? 'still' : ms}`;
      if (told !== s.told) {
        const { g } = s;
        g.reset();
        try {
          x.draw(g, { variant, ageMs: ms, nowMs: now, still, assets: bank.images });
          s.told = told;
        } catch (e) {
          bad.add(id);
          console.warn(`B5: ${id} of the hand-over does not draw, the own picture takes its place`, e);
          return false;
        }
      }
      to.save();
      to.globalAlpha *= alpha;
      to.drawImage(s.c, (at?.[0] ?? x.anchor[0]) - x.anchor[0], (at?.[1] ?? x.anchor[1]) - x.anchor[1]);
      to.restore();
      return true;
    },
    close() {
      bank.close();
      for (const { c } of sheets.values()) c.width = c.height = 0;
      sheets.clear();
      mine.length = 0;
    },
  };
}
