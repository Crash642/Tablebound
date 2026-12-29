/** B5: the wedding. The guests of the picture who are in no list of the game give way to whoever stands on their place. */
import type { Bank } from '../bank';
import { fair9 } from '../engine/fair';
import { settings9 } from '../engine/pose';
import { partTime, type Drawn, type Moment, type Painter } from './painter';

const CELL = 112;
export function fairPainter(raster: HTMLCanvasElement, bank: Bank, still: boolean): Painter {
  const paint = fair9(raster, bank.images), base = settings9({ publicOnly: true, order: [], env: !still, particles: !still, detail: false });
  return {
    draw(m: Moment): Drawn {
      const { look, now, T } = m, g = m.going.filter((x) => x.part && x.part.id !== 'honey').at(-1), t = g ? partTime(g, now) : 9;
      const evening = look.on('evening'), post = evening && (look.has('fedb') || look.has('ser3'));
      const id = g ? g.part!.id : post ? 'post' : look.on('table') ? 'table' : evening ? 'eve' : 'day';
      const s = look.s, busy = [...s.heroes, ...s.enemies.filter((e) => e.alive)];
      const who = (k: string) => (k === 'ser' ? look.has('ser1') || look.has('ser2') : look.has(k));
      paint({ id, d: g ? g.part!.show.d : 4, night: evening && id !== 'sunset', post, dog: look.has('ser2'), down: look.on('down') }, t, { ...base, T, who,
        taken: (x: number, y: number) => busy.some((h) => Math.abs((h.x + .5) * CELL - x) < CELL * .8 && Math.abs((h.y + .5) * CELL - y) < CELL * .8) });
      return { figures: look.full(look.ids()), things: [] };
    },
  };
}
