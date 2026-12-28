/** B4: the light air of the scene (`scene.ambience`: mist, embers, rain…) as a layer of the common picture: this way the
 * projector shows it too. The particles are those of `Atmosphere.tsx`. */
import { airOver } from '../Atmosphere';
import type { Ambience } from '../Atmosphere';
import type { SceneFactory, Surface } from './api';

export const air: SceneFactory = (init) => {
  if (init.still) return null;
  const c = document.createElement('canvas'), g = c.getContext('2d')!;
  let kinds = '', s = init.surface, over: ReturnType<typeof airOver> | null = null;
  const fill = () => {
    c.width = s.w;
    c.height = s.h;
    over = kinds ? airOver(kinds.split(',') as Ambience[], s.w / s.px, s.h / s.px) : null;
  };
  return {
    blend: 'screen', fps: 30,
    resize(now: Surface) { s = now; fill(); },
    state(now) {
      const next = now.scene.ambience.join();
      if (next === kinds) return;
      kinds = next;
      fill();
    },
    play: () => false,
    frame({ dt }) {
      if (!over) return null;
      g.setTransform(s.px, 0, 0, s.px, 0, 0);
      g.clearRect(0, 0, s.w / s.px, s.h / s.px);
      over.step(dt / 1000);
      over.draw(g);
      return c;
    },
    moving: () => !!over,
    dispose() { over = null; },
  };
};
