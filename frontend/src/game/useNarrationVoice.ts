/**
 * §12: the prepared voice-over of a narrative point, on the computer that leads a game without a GM (solo / phones).
 * With a GM the master reads; phones never play it. The text is always on screen — the audio only adds to it,
 * and a missing, refused or switched-off voice never holds the game: the pause is resolved as before.
 *
 * - plays once when a narrative pause with `audio` opens and the lobby choice is «озвучка» (`TableSettings.voice`);
 * - one line at a time: a new point or the end of the pause fades the current one out (no overlap, no loop);
 * - volume = master × voice, mute → silent; Settings changes act live (`tb-audio-settings`);
 * - a browser that refuses autoplay (Safari) gets the line on the next user gesture, if the pause is still open.
 *
 * 0.3.0 rework U20: ONE speech channel per page. A new line starts only after the previous one has stopped (a short
 * fade), never on top of it; a late play() of a line that is no longer wanted is cancelled by its token; a missing file
 * or a refused autoplay never blocks anything (nothing waits for `ended`).
 */
import { useEffect, useRef } from 'react';
import { imageSrc } from './api';

interface VoiceAudio { master?: number; voice?: number; muted?: boolean }

const EVENT = 'tb-audio-settings';
const GESTURES = ['pointerdown', 'touchend', 'click', 'keydown'] as const;
const FADE_MS = 160;

// the page's single speech channel: the line now playing and the promise of the last stop (U20)
let speaking: HTMLAudioElement | null = null;
let stopped: Promise<void> = Promise.resolve();
let speechToken = 0;

/** Stop whatever speaks now; resolves when it is silent. */
export function stopSpeech(): Promise<void> {
  const a = speaking;
  speaking = null;
  if (!a) return stopped;
  stopped = new Promise<void>((resolve) => {
    if (a.paused) { a.pause(); a.src = ''; resolve(); return; }
    fadeOut(a, resolve);
  });
  return stopped;
}

export function voiceVolume(a: VoiceAudio): number {
  return a.muted ? 0 : Math.max(0, Math.min(1, (a.master ?? 0.8) * (a.voice ?? 1)));
}

/** The media URL of a voice asset: the same id → URL rule as the map art. */
export const voiceSrc = imageSrc;

function fadeOut(a: HTMLAudioElement, done?: () => void): void {
  const start = a.volume;
  const t0 = performance.now();
  // a hidden tab gets no animation frames: a timer guarantees the line really stops (and the next may start)
  const hard = window.setTimeout(() => finish(), FADE_MS + 120);
  let over = false;
  function finish() {
    if (over) return;
    over = true;
    window.clearTimeout(hard);
    a.pause();
    a.src = '';
    done?.();
  }
  const step = () => {
    if (over) return;
    const k = Math.min(1, (performance.now() - t0) / FADE_MS);
    a.volume = Math.max(0, start * (1 - k));
    if (k < 1 && !a.paused) requestAnimationFrame(step);
    else finish();
  };
  requestAnimationFrame(step);
}

/** `key` names the open narration (changes when another point opens); `audio` its asset id or null. */
export function useNarrationVoice(key: string | null, audio: string | null | undefined, enabled: boolean): void {
  const settings = useRef<VoiceAudio>({});
  const current = useRef<HTMLAudioElement | null>(null);
  // the first narration waits for the computer's sound settings: a view arriving before them must not speak at the
  // default volume when the voice is muted (audit C-FTS-06); a failed request falls back to the defaults
  const loaded = useRef<Promise<void>>(Promise.resolve());

  useEffect(() => {
    const ctl = new AbortController();
    loaded.current = fetch('/api/settings', { signal: ctl.signal }).then(async (r) => {
      if (r.ok) settings.current = { ...((await r.json()) as { audio?: VoiceAudio }).audio ?? {}, ...settings.current };
    }).catch(() => undefined);
    const onChange = (e: Event) => {
      settings.current = { ...settings.current, ...(e as CustomEvent<VoiceAudio>).detail };
      if (current.current) current.current.volume = voiceVolume(settings.current);
    };
    window.addEventListener(EVENT, onChange);
    return () => {
      ctl.abort();
      window.removeEventListener(EVENT, onChange);
    };
  }, []);

  useEffect(() => {
    if (!enabled || !key || !audio) return undefined;
    const a = new Audio(voiceSrc(audio));
    a.preload = 'auto';
    a.loop = false;
    a.dataset.voice = audio;
    current.current = a;
    const token = ++speechToken;
    let waiting = false;
    let done = false;
    const unlock = () => {
      waiting = false;
      for (const g of GESTURES) window.removeEventListener(g, unlock);
      start();
    };
    function start() {
      if (done || token !== speechToken) return;   // a newer line was asked for meanwhile: this one is stale
      const v = voiceVolume(settings.current);
      if (v === 0) return;                         // muted: nothing plays, the text stays
      a.volume = v;
      speaking = a;
      a.play().catch(() => {
        if (speaking === a) speaking = null;
        if (done || waiting) return;               // autoplay refused: wait for the next gesture
        waiting = true;
        for (const g of GESTURES) window.addEventListener(g, unlock);
      });
    }
    a.addEventListener('ended', () => { done = true; if (speaking === a) speaking = null; });
    a.addEventListener('error', () => { done = true; if (speaking === a) speaking = null; });   // missing file: silence, no wait
    // U20: the previous line stops first (whoever started it), then this one may speak
    void Promise.all([loaded.current, stopSpeech()]).then(start);
    return () => {
      done = true;
      for (const g of GESTURES) window.removeEventListener(g, unlock);
      if (current.current === a) current.current = null;
      if (speaking === a) void stopSpeech();
      else {
        a.pause();                                 // a play() still loading must not start after the pause closed
        a.src = '';
      }
    };
  }, [key, audio, enabled]);
}
