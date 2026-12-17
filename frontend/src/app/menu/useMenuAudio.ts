/**
 * D0: the menu's quiet ambience under the general «Музыка» volume (no separate slider). No licensed track
 * ships with the app: this is an honest slot — when the owner puts a file at `/audio/menu-ambient.ogg`
 * (frontend/public/audio, outside Git) it loops at master × music; otherwise nothing plays and nothing is
 * faked. The audio stops when the menu unmounts (no leak into the game screens).
 *
 * D0-10: mute / master / music act live — Settings (a modal over the mounted menu) publishes every change, also
 * while a slider is dragged; raising the volume from 0 starts the track, 0 or mute pauses it. The only request
 * besides the settings is the local presence probe of the slot (same origin, never external content); with no
 * file nothing else is requested and the state is `absent`, never `playing`.
 */
import { useEffect, useState } from 'react';

export const MENU_AUDIO_SLOT = '/audio/menu-ambient.ogg';

export type MenuAudioState = 'checking' | 'absent' | 'playing' | 'blocked' | 'silent';

export interface AudioSettings { master?: number; music?: number; muted?: boolean }

const EVENT = 'tb-audio-settings';

/** Settings → the mounted menu: the current (possibly unsaved, while dragging) audio settings. */
export function publishAudio(a: AudioSettings): void {
  window.dispatchEvent(new CustomEvent<AudioSettings>(EVENT, { detail: a }));
}

export function menuVolume(a: AudioSettings): number {
  return a.muted ? 0 : Math.max(0, Math.min(1, (a.master ?? 0.8) * (a.music ?? 0.6)));
}

export async function menuAudioPresent(signal?: AbortSignal): Promise<boolean> {
  try {
    // GET with a one-byte range (the SPA route has no HEAD); the fallback answers unknown paths with index.html,
    // so only a real audio file counts
    const r = await fetch(MENU_AUDIO_SLOT, { signal, cache: 'no-store', headers: { Range: 'bytes=0-0' } });
    const ok = (r.ok || r.status === 206) && (r.headers.get('content-type') ?? '').startsWith('audio/');
    void r.body?.cancel();
    return ok;
  } catch {
    return false;
  }
}

export function useMenuAudio(): MenuAudioState {
  const [state, setState] = useState<MenuAudioState>('checking');
  useEffect(() => {
    const ctl = new AbortController();
    let audio: HTMLAudioElement | null = null;
    let present = false;
    let current: AudioSettings = {};
    let waiting = false;

    // A browser may refuse playback until a user gesture. Which events count differs: a mouse press does,
    // a finger touching an iPhone screen does not (its touchend / click do). Every listed event retries
    // once; a refused retry re-arms the listeners, so the next event of the same tap can still start it.
    const GESTURES = ['pointerdown', 'touchend', 'click', 'keydown'] as const;
    const unlock = () => {
      waiting = false;
      for (const g of GESTURES) window.removeEventListener(g, unlock);
      apply();
    };
    const waitForGesture = () => {
      if (waiting) return;
      waiting = true;
      for (const g of GESTURES) window.addEventListener(g, unlock);
    };
    function apply() {
      if (ctl.signal.aborted || !present) return;
      const volume = menuVolume(current);
      if (volume === 0) {
        audio?.pause();
        setState('silent');
        return;
      }
      if (!audio) {
        audio = new Audio(MENU_AUDIO_SLOT);
        audio.loop = true;
      }
      audio.volume = volume;
      if (!audio.paused) {
        setState('playing');
        return;
      }
      const a = audio;
      a.play().then(() => {
        if (!ctl.signal.aborted && audio === a && !a.paused) setState('playing');
      }, () => {
        if (ctl.signal.aborted) return;
        setState('blocked');
        waitForGesture();
      });
    }
    const onChange = (e: Event) => {
      current = { ...current, ...(e as CustomEvent<AudioSettings>).detail };
      apply();
    };
    window.addEventListener(EVENT, onChange);

    void (async () => {
      if (!(await menuAudioPresent(ctl.signal))) {
        if (!ctl.signal.aborted) setState('absent');
        return;
      }
      try {
        const r = await fetch('/api/settings', { signal: ctl.signal });
        if (r.ok) current = { ...((await r.json()) as { audio?: AudioSettings }).audio ?? {}, ...current };
      } catch {
        /* defaults */
      }
      if (ctl.signal.aborted) return;
      present = true;
      apply();
    })();

    return () => {
      ctl.abort();
      window.removeEventListener(EVENT, onChange);
      for (const g of GESTURES) window.removeEventListener(g, unlock);
      if (audio) {
        audio.pause();
        audio.src = '';
      }
      audio = null;
    };
  }, []);
  return state;
}
