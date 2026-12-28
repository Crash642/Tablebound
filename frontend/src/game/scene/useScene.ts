/** B4: the moving pictures of one screen, or null while B4 is off (then the board is what it always was). */
import { useEffect, useState } from 'react';
import { reducedMotion } from '../Atmosphere';
import type { GameView } from '../types';
import { useSceneOn } from './flag';
import { SceneHost } from './host';
import type { Audience } from './cues';

export function useScene(view: GameView | null | undefined, o: { audience: Audience; heroes?: boolean; hold?: boolean; epoch?: number; where: string; off?: boolean }): SceneHost | null {
  const on = useSceneOn() && !o.off, { audience, heroes = true, hold = false, epoch = 0, where } = o;
  const [host, setHost] = useState<SceneHost | null>(null);
  useEffect(() => {
    if (!on) return undefined;
    const h = new SceneHost({ audience, still: reducedMotion() });
    let quiet = () => undefined as void, live = true;
    setHost(h);
    // without its pictures (a chunk that did not come) the board stays the ordinary one
    void import('./packs').then((m) => m.loadPacks()).then((list) => { if (live) h.use(list); }, (e) => { console.warn('scene layers', e); if (live) h.use([]); });
    void import('./report').then((m) => { if (live) quiet = m.tellPanel(h, where); }, () => undefined);
    return () => {
      live = false;
      quiet();
      h.dispose();
      setHost(null);
    };
  }, [on, audience, where]);
  useEffect(() => {
    if (host && view) host.update(view, { heroes, hold, epoch });
  }, [host, view, heroes, hold, epoch]);
  return on ? host : null;
}
