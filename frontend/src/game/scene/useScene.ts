/** The moving pictures of one screen, or null where there are none (then the board is what it always was). */
import { useEffect, useRef, useState } from 'react';
import { reducedMotion } from '../Atmosphere';
import type { GameView } from '../types';
import { useSceneOn, useStoryOn } from './flag';
import { SceneHost } from './host';
import type { Audience } from './cues';
import { openPeers } from './peers';
import { storyMap } from './witches/maps';
import { onHold } from '../hold';
import { hearScene } from '../sound/bus';

export function useScene(view: GameView | null | undefined, o: { audience: Audience; heroes?: boolean; hold?: boolean; epoch?: number; where: string; off?: boolean }): SceneHost | null {
  // a view between two places has no scene: the pictures of the last one stay on
  const seen = useRef(false);
  if (view?.scene) seen.current = view.scene.stage !== undefined && o.audience !== 'player';      // a phone has a small map of its own: there they are asked for
  const on = useSceneOn(seen.current) && !o.off, story = useStoryOn(seen.current), { audience, heroes = true, hold = false, epoch = 0, where } = o;
  const [host, setHost] = useState<SceneHost | null>(null);
  useEffect(() => {
    if (!on) return undefined;
    const h = new SceneHost({ audience, still: reducedMotion(), lead: where === 'table', ...(story ? { story: storyMap, peers: audience === 'player' ? null : openPeers() } : {}) });
    let quiet = () => undefined as void, live = true;
    setHost(h);
    // the layers did not come: the ordinary board, with everything it always had
    const give = () => { live = false; quiet(); h.dispose(); setHost(null); };
    void import('./packs').then((m) => m.loadPacks(story)).then((list) => { if (live) h.use(list); }, (e) => { console.warn('scene layers', e); if (live) give(); });
    void import('./report').then((m) => { if (live) quiet = m.tellPanel(h, where); }, () => undefined);
    return give;
  }, [on, story, audience, where]);
  useEffect(() => {
    if (host && view) host.update(view, { heroes, hold, epoch });
  }, [host, view, heroes, hold, epoch]);
  // B5.4: the pictures stand while the menu of the session is open; the sound of the page follows them
  const pid = view?.id;
  useEffect(() => (host && pid ? onHold(pid, (x) => host.freeze(x)) : undefined), [host, pid]);
  useEffect(() => (host && audience !== 'player' ? hearScene(host) : undefined), [host, audience]);
  return on ? host : null;
}
