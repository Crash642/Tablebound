/**
 * D0: the menu's quiet ambience under the general «Музыка» volume (no separate slider). No licensed track
 * ships with the app: this is an honest slot — when the owner puts a file at `/audio/menu-ambient.ogg`
 * (frontend/public/audio, outside Git) it loops at master × music; otherwise nothing plays and nothing is
 * faked. The audio stops when the menu unmounts (no leak into the game screens).
 */
import { useEffect, useState } from 'react';

export const MENU_AUDIO_SLOT = '/audio/menu-ambient.ogg';

export type MenuAudioState = 'checking' | 'absent' | 'playing' | 'blocked' | 'silent';

interface AudioSettings { master?: number; music?: number; muted?: boolean }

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
    let resume: (() => void) | null = null;
    void (async () => {
      if (!(await menuAudioPresent(ctl.signal))) {
        if (!ctl.signal.aborted) setState('absent');
        return;
      }
      let a: AudioSettings = {};
      try {
        const r = await fetch('/api/settings', { signal: ctl.signal });
        if (r.ok) a = ((await r.json()) as { audio?: AudioSettings }).audio ?? {};
      } catch {
        /* defaults */
      }
      if (ctl.signal.aborted) return;
      const volume = a.muted ? 0 : Math.max(0, Math.min(1, (a.master ?? 0.8) * (a.music ?? 0.6)));
      if (volume === 0) {
        setState('silent');
        return;
      }
      audio = new Audio(MENU_AUDIO_SLOT);
      audio.loop = true;
      audio.volume = volume;
      const play = () => audio?.play().then(() => setState('playing'), () => setState('blocked'));
      await play();
      // a browser may refuse autoplay until the first click/key: start then, once
      resume = () => {
        void play();
        if (resume) {
          window.removeEventListener('pointerdown', resume);
          window.removeEventListener('keydown', resume);
        }
      };
      window.addEventListener('pointerdown', resume, { once: true });
      window.addEventListener('keydown', resume, { once: true });
    })();
    return () => {
      ctl.abort();
      if (resume) {
        window.removeEventListener('pointerdown', resume);
        window.removeEventListener('keydown', resume);
      }
      if (audio) {
        audio.pause();
        audio.src = '';
      }
      audio = null;
    };
  }, []);
  return state;
}
