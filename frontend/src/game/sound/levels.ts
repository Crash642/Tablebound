/** B5.4: the sliders of the sound are one for this computer: what one window sets the others hear at once (the window of the table has
 * no settings of its own, and it may be the one that sounds). Only the levels go this way, and only between windows of this browser. */
import { loadSoundSettings, type AudioOutput } from '../sfx';
import type { Levels } from './types';

const EVENT = 'tb-audio-settings';
export type Set = Levels & { output?: AudioOutput };
let line: BroadcastChannel | null = null, own = false;

/** From the first call on this window tells the others of its changes and hears theirs: every window of a game, and the page of the
 * settings, which has no game of its own. */
export function shareLevels(): void {
  if (line || typeof BroadcastChannel === 'undefined') return;
  line = new BroadcastChannel('tb-b54-levels');
  line.onmessage = ({ data }: MessageEvent<Set>) => { own = true; try { window.dispatchEvent(new CustomEvent<Set>(EVENT, { detail: data })); } finally { own = false; } };
  window.addEventListener(EVENT, (e) => { if (!own) line?.postMessage({ ...(e as CustomEvent<Set>).detail }); });
}
/** `fn` gets the saved settings and every change after them. */
export function watchLevels(fn: (s: Set) => void): () => void {
  shareLevels();
  const ctl = new AbortController();
  let now: Set = {};
  const say = (e: Event) => { now = { ...now, ...(e as CustomEvent<Set>).detail }; fn(now); };
  window.addEventListener(EVENT, say);
  loadSoundSettings(ctl.signal).then((s) => { now = { ...s, ...now }; fn(now); }, () => { if (!ctl.signal.aborted) fn(now); });
  return () => { ctl.abort(); window.removeEventListener(EVENT, say); };
}
