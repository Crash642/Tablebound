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
import { useEffect, useRef, useState } from 'react';
import { imageSrc } from './api';
import { useAfterDice, useDiceBusy } from './rollStage';
import { loadSoundSettings, playsHere, type AudioOutput, type SoundWindow } from './sfx';
import { tellVoice, type Voice } from './spoken';
import { beginAlone, begun, forget, recorded } from './voiceOnce';
import type { GameView, LogEntry } from './types';

interface VoiceAudio { master?: number; voice?: number; muted?: boolean; output?: AudioOutput }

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

/** U10/U20: the ONE line the computer should speak now, in this order: an open narrative pause, the current NPC
 * line of a dialogue, the newest trigger narration (``narrate`` log with audio) that arrived after the page opened.
 * A trigger narration is spoken once: when a pause or a dialogue takes the channel it is dropped, never resumed. */
export function useSpeechLine(view: GameView | null | undefined, logs: LogEntry[]): { key: string | null; audio: string | null } {
  const seen = useRef<number | null>(null);
  const [say, setSay] = useState<{ seq: number; audio: string } | null>(null);
  const pause = view?.pause?.kind === 'narrative' ? view.pause : null;
  const { told: dlg } = useAfterDice(view?.world?.dialogue ?? null, logs);      // … and an answer that a check decided
  const dice = useDiceBusy(logs);       // U3: on a page with the shared dice the text of a pause waits for them, its voice too
  const top = logs.reduce((m, e) => Math.max(m, e.seq), 0);
  useEffect(() => {
    if (seen.current === null) { seen.current = top; return; }        // history at load is never read aloud
    const fresh = logs.filter((e) => e.seq > (seen.current ?? 0) && e.kind === 'narrate' && typeof e.data.audio === 'string');
    seen.current = Math.max(seen.current, top);
    const last = fresh[fresh.length - 1];
    if (last && !(pause || dlg?.audio)) setSay({ seq: last.seq, audio: last.data.audio as string });   // the channel is busy: drop it
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [top]);
  // a pause or a voiced dialogue taking the channel drops a pending trigger narration (adjusted during render)
  const busy = !!pause || !!dlg?.audio;
  const [wasBusy, setWasBusy] = useState(busy);
  if (busy !== wasBusy) {
    setWasBusy(busy);
    if (busy && say) setSay(null);
  }
  if (pause) return dice ? { key: null, audio: null } : { key: `pause:${pause.id}:${pause.text_id ?? ''}`, audio: pause.audio ?? null };
  if (dlg?.audio && !dlg.private) return { key: `dlg:${dlg.session}:${dlg.step}`, audio: dlg.audio };
  if (say) return { key: `say:${say.seq}`, audio: say.audio };
  return { key: null, audio: null };
}

/** `key` names the open narration (changes when another point opens); `audio` its asset id or null. */
export function useNarrationVoice(key: string | null, audio: string | null | undefined, enabled: boolean, where: SoundWindow = 'game', pid = ''): void {
  const settings = useRef<VoiceAudio>({});
  const current = useRef<HTMLAudioElement | null>(null), told = useRef<(v: Voice) => void>(() => undefined);
  // the first narration waits for the computer's sound settings: a view arriving before them must not speak at the
  // default volume when the voice is muted (audit C-FTS-06); a failed request falls back to the defaults
  const loaded = useRef<Promise<void>>(Promise.resolve());

  useEffect(() => {
    const ctl = new AbortController();
    loaded.current = loadSoundSettings(ctl.signal).then((s) => { settings.current = { ...s, ...settings.current }; }).catch(() => undefined);
    const onChange = (e: Event) => {
      settings.current = { ...settings.current, ...(e as CustomEvent<VoiceAudio>).detail };
      if (!current.current) return;
      current.current.volume = voiceVolume(settings.current);
      if (!current.current.paused) told.current(voiceVolume(settings.current) ? 'sounds' : 'silent');
    };
    window.addEventListener(EVENT, onChange);
    return () => {
      ctl.abort();
      window.removeEventListener(EVENT, onChange);
    };
  }, []);

  useEffect(() => {
    if (!enabled || !key || !audio) return undefined;
    const once = !!pid && recorded(audio);       // B5.3: begun once in the room (voiceOnce.ts)
    // the table shows what is not heard: it is told what becomes of the line (spoken.ts), by the window that plays it
    const tell = (v: Voice) => { if (pid && playsHere(where, settings.current.output)) tellVoice(pid, key, v); };
    if (once && begun(pid, key)) { void loaded.current.then(() => tell(voiceVolume(settings.current) ? 'said' : 'silent')); return; }
    const a = new Audio(voiceSrc(audio));
    a.preload = 'auto';
    a.loop = false;
    a.dataset.voice = audio;
    current.current = a;
    told.current = tell;
    a.addEventListener('playing', () => tell(a.volume ? 'sounds' : 'silent'));
    const token = ++speechToken;
    let waiting = false;
    let done = false;
    const unlock = () => {
      waiting = false;
      for (const g of GESTURES) window.removeEventListener(g, unlock);
      void start();
    };
    const stale = () => done || token !== speechToken;       // a newer line was asked for meanwhile
    async function start() {
      if (stale()) return;
      const v = voiceVolume(settings.current);
      if (v === 0) return tell('silent');           // muted: nothing plays, the text stays
      if (!playsHere(where, settings.current.output)) return;   // C-FTS-05: the other window plays the sound
      if (once && !await beginAlone(pid, key!)) { done = true; tell('said'); return; }      // another window says it
      if (stale()) { if (once) forget(pid, key!); return; }
      a.volume = voiceVolume(settings.current);
      speaking = a;
      a.play().catch(() => {
        if (once && a.paused && !a.currentTime) forget(pid, key!);       // it has not been begun
        if (speaking === a) speaking = null;
        if (!done) tell('silent');
        if (done || waiting) return;               // autoplay refused: wait for the next gesture
        waiting = true;
        for (const g of GESTURES) window.addEventListener(g, unlock);
      });
    }
    a.addEventListener('ended', () => { done = true; tell(voiceVolume(settings.current) ? 'said' : 'silent'); if (speaking === a) speaking = null; });
    a.addEventListener('error', () => { if (once && !done) forget(pid, key); if (!done) tell('silent'); done = true; if (speaking === a) speaking = null; });   // missing file: silence, no wait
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
  }, [key, audio, enabled, where, pid]);
}
