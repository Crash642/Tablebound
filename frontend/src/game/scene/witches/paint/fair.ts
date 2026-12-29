/** B5: the wedding. The guests of the picture who are in no list of the game give way to whoever stands on their place. */
import type { Bank } from '../bank';
import { fair9 } from '../engine/fair';
import { settings9, smooth } from '../engine/pose';
import { falling, partTime, type Drawn, type Moment, type Painter, type Slots } from './painter';

/** The sun is down, seconds; what is left of the show melts into the evening of the game, where some have gone home. */
const CELL = 112, DUSK = 2.65;
export function fairPainter(raster: HTMLCanvasElement, bank: Bank, still: boolean, slots: Slots): Painter {
  const g2 = raster.getContext('2d')!, paint = fair9(raster, bank.images), base = settings9({ publicOnly: true, order: [], env: !still, particles: !still, detail: false }), gate = falling();
  return {
    draw(m: Moment): Drawn {
      const { look, now, T } = m, g = m.going.filter((x) => x.part && x.part.id !== 'honey').at(-1), t = g ? partTime(g, now) : 9;
      // the feast is over when Fedor has gone to the bench, and stays over when he is led away
      const evening = look.on('evening'), post = evening && (look.has('fedb') || (look.on('table') && !look.has('ost')));
      const id = g ? g.part!.id : post ? 'post' : look.on('table') ? 'table' : evening ? 'eve' : 'day';
      const rest = id === 'sunset' && t > DUSK && slots.has('fair.sunset') ? (post ? 'post' : look.on('table') ? 'table' : 'eve') : id;
      const s = look.s, busy = [...s.heroes, ...s.enemies.filter((e) => e.alive)];
      const who = (k: string) => (k === 'ser' ? look.has('ser1') || look.has('ser2') : look.has(k));
      // the sun goes down over the whole field and everybody on it: nothing of the ordinary picture lies under it
      const melt = id === 'sunset' ? Math.max(0, (t - DUSK) / (g!.part!.show.d - DUSK)) : 1;
      if (!melt && slots.lay(g2, 'fair.sunset', { age: t * 1000, now })) return { figures: look.full(look.ids()), things: [] };
      const drawn = paint({ id: rest, d: g && !melt ? DUSK : g ? g.part!.show.d : 4, night: evening && rest !== 'sunset', post, dog: look.has('ser2'), down: look.on('down') }, t, { ...base, T, who, swing: still ? 0 : gate.least(now),
        taken: (x: number, y: number) => busy.some((h) => Math.abs((h.x + .5) * CELL - x) < CELL * .8 && Math.abs((h.y + .5) * CELL - y) < CELL * .8) });
      gate.seen(drawn.swing, now);
      if (melt > 0 && melt < 1) slots.lay(g2, 'fair.sunset', { age: DUSK * 1000, now, alpha: 1 - smooth(melt) });
      return { figures: look.full(look.ids()), things: [] };
    },
  };
}
