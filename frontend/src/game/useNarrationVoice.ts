/**
 * §12: the prepared voice-over of a narrative point, on the computer that leads a game without a GM (solo / phones).
 * With a GM the master reads; phones never play it. The text is always on screen — the audio only adds to it,
 * and a missing, refused or switched-off voice never holds the game: the pause is resolved as before.
 *
 * - plays once when a narrative pause with `audio` opens and the lobby choice is «озвучка» (`TableSettings.voice`);
 * - one line at a time: a new point or the end of the pause fades the current one out (no overlap, no loop);
 * - volume = master × voice, mute → silent; Settings changes act live (`tb-audio-settings`);
 * - a browser that refuses autoplay (Safari) gets the line on the next user gesture, if the pause is still open.
 */
import { useEffect, useRef } from 'react';
import { imageSrc } from './api';

interface VoiceAudio { master?: number; voice?: number; muted?: boolean }

const EVENT = 'tb-audio-settings';
const GESTURES = ['pointerdown', 'touchend', 'click', 'keydown'] as const;
const FADE_MS = 400;

export function voiceVolume(a: VoiceAudio): number {
  return a.muted ? 0 : Math.max(0, Math.min(1, (a.master ?? 0.8) * (a.voice ?? 1)));
}

/** The media URL of a voice asset: the same id → URL rule as the map art. */
export const voiceSrc = imageSrc;

function fadeOut(a: HTMLAudioElement): void {
  const start = a.volume;
  const t0 = performance.now();
  const step = () => {
    const k = Math.min(1, (performance.now() - t0) / FADE_MS);
    a.volume = Math.max(0, start * (1 - k));
    if (k < 1 && !a.paused) requestAnimationFrame(step);
    else {
      a.pause();
      a.src = '';
    }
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
    let waiting = false;
    let done = false;
    const unlock = () => {
      waiting = false;
      for (const g of GESTURES) window.removeEventListener(g, unlock);
      start();
    };
    function start() {
      if (done) return;
      const v = voiceVolume(settings.current);
      if (v === 0) return;                         // muted: nothing plays, the text stays
      a.volume = v;
      a.play().catch(() => {
        if (done || waiting) return;               // autoplay refused: wait for the next gesture
        waiting = true;
        for (const g of GESTURES) window.addEventListener(g, unlock);
      });
    }
    a.addEventListener('ended', () => { done = true; });
    void loaded.current.then(start);
    return () => {
      done = true;
      for (const g of GESTURES) window.removeEventListener(g, unlock);
      if (current.current === a) current.current = null;
      if (!a.paused) fadeOut(a);
      else {
        a.pause();                                 // a play() still loading must not start after the pause closed
        a.src = '';
      }
    };
  }, [key, audio, enabled]);
}
