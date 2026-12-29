/** B5: the pictures of «The Seventh Spoon»: the map of a scene and the story over it, two layers of one screen. */
import type { SceneFactory } from '../api';
import { groundLayer } from './ground';
import type { Link } from './link';
import { overLayer } from './over';

export function witches(): SceneFactory[] {
  let link: Link = { over: false, solid: false };
  return [
    (init) => { link = { over: false, solid: false }; return groundLayer(init, link); },
    (init) => overLayer(init, link),
  ];
}
