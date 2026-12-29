/**
 * B5.2: what the windows of this computer know of the words that are told now. The table shows a phrase only when it is not
 * heard anyway: the window that plays the voice says so, the computer's own screen says that the whole text stands there. Only
 * the name of the game, the name of the line and one of three words go this way, and only between windows of this browser.
 */
import { useEffect, useState } from 'react';

/** sounds: it is being said; said: it was said to the end; silent: nothing is heard (muted, no file, refused by the browser) */
export type Voice = 'sounds' | 'said' | 'silent';
interface Word { pid: string; ask?: boolean; key?: string; voice?: Voice; text?: boolean }

/** How long a phrase waits for the word that it is heard, ms: longer than a voice needs to begin, shorter than one notices. */
export const WAIT = 900;
/** The computer's screen is asked this often while a phrase stands; one that has not answered for twice as long is not there. */
export const EVERY = 2500;

let line: BroadcastChannel | null = null, last: Word | null = null;
const texts = new Map<string, number>(), ears = new Set<(w: Word) => void>();

function open(): BroadcastChannel | null {
  if (line || typeof BroadcastChannel === 'undefined') return line;
  line = new BroadcastChannel('tb-b5-spoken');
  line.onmessage = ({ data }: MessageEvent<Word>) => {
    if (!data?.pid) return;
    if (data.ask) {
      if (last?.pid === data.pid) line?.postMessage(last);
      if (texts.has(data.pid)) line?.postMessage({ pid: data.pid, text: true } satisfies Word);
    }
    for (const f of ears) f(data);
  };
  return line;
}

/** The window that speaks: what has become of this line. */
export function tellVoice(pid: string, key: string, voice: Voice): void {
  if (last?.pid === pid && last.key === key && last.voice === voice) return;
  last = { pid, key, voice };
  open()?.postMessage(last);
  for (const f of ears) f(last);
}

/** The computer's own screen, where the whole text of this game can be read. */
export function useTextHere(pid: string): void {
  useEffect(() => {
    texts.set(pid, (texts.get(pid) ?? 0) + 1);
    open()?.postMessage({ pid, text: true } satisfies Word);
    return () => {
      const n = (texts.get(pid) ?? 1) - 1;
      if (n) texts.set(pid, n);
      else texts.delete(pid);
    };
  }, [pid]);
}

export interface Heard { key: string | null; since: number; voice: Voice | null; text: number }
/** Is this phrase to be shown? While the word may still come it waits; without it, or without the other text, it is shown. */
export function needed(h: Heard, now: number): boolean {
  if (h.voice === 'silent') return true;
  const early = now - h.since < WAIT;
  if (h.voice === null || !h.text) return !early;
  return now - h.text > 2 * EVERY + 500;
}

/** «Auto» of the table: false while the phrase of `key` is heard and stands to be read on the computer. `voiced`: this game is
 * played with the voice and the line has a recording. */
export function useNeeded(pid: string, key: string | null, voiced: boolean): boolean {
  const [now, setNow] = useState<{ key: string | null; show: boolean }>({ key: null, show: false });
  useEffect(() => {
    if (!key || !voiced) return undefined;
    const c = open(), h: Heard = { key, since: performance.now(), voice: last?.pid === pid && last.key === key ? last.voice ?? null : null, text: 0 };
    const look = () => { const show = needed(h, performance.now()); setNow((was) => (was.key === key && was.show === show ? was : { key, show })); };
    const hear = (w: Word) => {
      if (w.pid !== pid || w.ask) return;
      if (w.key === key && w.voice) h.voice = w.voice;
      if (w.text) h.text = performance.now();
      look();
    };
    const ask = () => { c?.postMessage({ pid, ask: true } satisfies Word); look(); };
    ears.add(hear);
    ask();
    const soon = window.setTimeout(look, WAIT + 20), id = window.setInterval(ask, EVERY);
    return () => { ears.delete(hear); window.clearTimeout(soon); window.clearInterval(id); };
  }, [pid, key, voiced]);
  return !key || !voiced || (now.key === key && now.show);
}
