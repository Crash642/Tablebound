/**
 * B4: who draws the scenes. Code of the client, chosen here and nowhere else: a campaign's data names looks and effects,
 * never code. The two probes hold the place until the pictures of the scenes are accepted.
 */
import { air } from './air';
import type { SceneFactory } from './api';
import { storyMap } from './witches/maps';

/** `story`: B5 is on; its maps are drawn by the pictures of that campaign alone, every other map stays as it was. */
export async function loadPacks(story = false): Promise<SceneFactory[]> {
  const { pulse, glow } = await import('./probe');
  const common: SceneFactory[] = [glow, pulse, air];
  if (!story) return common;
  const { witches } = await import('./witches');
  return [...witches(), ...common.map((make): SceneFactory => (init) => (storyMap(init.map) ? null : make(init)))];
}
