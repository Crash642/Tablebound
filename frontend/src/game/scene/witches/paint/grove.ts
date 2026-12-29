/** B5: the night wood. Its living things stand where the data puts them; a pit is there only after somebody has met it. */
import type { Bank } from '../bank';
import { grove9 } from '../engine/grove';
import { settings9 } from '../engine/pose';
import { ageOf, type Gesture } from '../gesture';
import type { Look } from '../look';
import { partTime, quietGesture, type Drawn, type Moment, type Painter } from './painter';
import { drawPit, type Pit } from './pit';

const UNIT = 56, TWIGS = ['tw1', 'tw2', 'tw3'], BUSHES = ['bush0', 'bush1', 'bush2', 'bush3', 'bush4', 'bush5'];
const FX: Record<string, string> = { freed: 'open', voices: 'voices', left: 'part', right: 'part', mara: 'mara', deer: 'flux' };
const SURFACE = /^glade\d$/, PIT = /^sp\.obj\.pit$/;

export const pitsOf = (l: Look): { id: string; x: number; y: number }[] => l.s.objects.filter((o) => PIT.test(o.ref) && o.state === 'triggered' && l.seen(o.x, o.y));
export const groveAsk = (g: Gesture, now: number): { e: Parameters<ReturnType<typeof grove9>>[0]; t: number } => {
  const id = g.part!.id;
  return { e: { id, d: g.part!.show.d, fx: FX[id] ?? null, stage: 0, side: id === 'left' ? -1 : id === 'right' ? 1 : 0 }, t: partTime(g, now) };
};

export function grovePainter(raster: HTMLCanvasElement, bank: Bank, still: boolean): Painter {
  const paint = grove9(raster, bank.images), g2 = raster.getContext('2d')!, base = settings9({ publicOnly: true, order: [], env: !still, particles: !still, big: false });
  /** what is told of a pit on this screen, and which pits have been fallen into */
  const fell = new Map<string, Pit>();
  return {
    draw(m: Moment): Drawn {
      const { look, now, T } = m, g = m.going.filter((x) => x.part && !x.part.id.startsWith('pit')).at(-1);
      const list = [...look.ids()].flatMap((id) => { const n = look.get(id)!; return [{ id, x: (n.x + .5) * UNIT, y: (n.y + .5) * UNIT }]; });
      const pits = pitsOf(look), line = m.going.find((x) => x.part?.id === 'pitFall');
      const ask = g ? groveAsk(g, now) : { e: { id: 'rest', d: 1, fx: null, stage: 0 }, t: 0 };
      paint(ask.e, ask.t, { ...base, T, list, open: TWIGS.every((k) => !look.has(k)), part: BUSHES.every((k) => !look.has(k)), mara: false, quiet: m.quiet });
      for (const p of pits) {
        const fresh = m.going.filter((x) => x.fx === 'pit' && x.params.id === p.id).at(-1);
        if (fresh && (fresh.params.how === 'pitHelp' || !fell.has(p.id))) fell.set(p.id, fresh.params.how as Pit);
        // the line about the fall belongs to the pit that has just opened
        if (line && fresh && fresh.params.how !== 'pitHelp') fell.set(p.id, 'pitFall');
        g2.save();
        g2.setTransform(1, 0, 0, 1, 0, 0);
        drawPit(g2, (p.x + .5) * UNIT, (p.y + .5) * UNIT, fell.get(p.id) ?? 'pitFall', fresh && !still ? ageOf(fresh, now) : null, bank.images.tangle);
        g2.restore();
      }
      return { figures: look.full(look.ids()), things: look.s.objects.filter((o) => SURFACE.test(o.id.slice(o.id.lastIndexOf('.') + 1)) || pits.some((p) => p.id === o.id)).map((o) => o.id) };
    },
    change(was, is, now): Gesture[] {
      const before = new Set(pitsOf(was).map((p) => p.id)), out: Gesture[] = [];
      for (const p of pitsOf(is)) {
        if (!before.has(p.id)) out.push(quietGesture('pit', now, 3.2, { id: p.id, how: 'pitSafe' }));
        // somebody lay in it and is on their feet again
        else if (is.s.heroes.some((h) => h.alive && h.x === p.x && h.y === p.y && was.s.heroes.some((b) => b.id === h.id && !b.alive && b.x === p.x && b.y === p.y))) out.push(quietGesture('pit', now, 3.2, { id: p.id, how: 'pitHelp' }));
      }
      return out;
    },
  };
}
