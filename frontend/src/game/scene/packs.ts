/**
 * B4: who draws the scenes. Code of the client, chosen here and nowhere else: a campaign's data names looks and effects,
 * never code. The two probes hold the place until the pictures of the scenes are accepted.
 */
import { air } from './air';
import type { SceneFactory } from './api';

export async function loadPacks(): Promise<SceneFactory[]> {
  const { pulse, glow } = await import('./probe');
  return [glow, pulse, air];
}
