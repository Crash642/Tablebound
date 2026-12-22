/**
 * The mounted book ↔ the one owner of the menu's sound (menuSound.ts). The hook only says «on screen», passes on the
 * live settings and the window's visibility, and reports the owner's optional track as `data-menu-audio`.
 *
 * D0-10: no licensed music ships with the app. When the owner puts a file at `/audio/menu-ambient.ogg`
 * (frontend/public/audio, outside Git) it loops at master × music; otherwise the state is `absent`, nothing is faked and
 * nothing is asked from outside. Mute / master / music act live, also while a slider is dragged: 0 or mute pauses it,
 * raising it from 0 starts it. The answers of the menu follow «Эффекты», the fire and the lake «Атмосфера».
 */
import { useEffect, useSyncExternalStore } from 'react';
import { menuSound, type MenuSoundState, type MenuTrackState } from './menuSound';
import { trackVolume, type MenuAudioSettings } from './soundRules';

export { MENU_AUDIO_SLOT, menuAudioPresent } from './menuSound';
export type MenuAudioState = MenuTrackState;
export type AudioSettings = MenuAudioSettings;
export const menuVolume = trackVolume;

const EVENT = 'tb-audio-settings';

/** Settings → the mounted menu: the current (possibly unsaved, while dragging) audio settings. */
export function publishAudio(a: AudioSettings): void {
  window.dispatchEvent(new CustomEvent<AudioSettings>(EVENT, { detail: a }));
}

export function useMenuAudio(): { track: MenuAudioState; sound: MenuSoundState } {
  const track = useSyncExternalStore(menuSound.watch, menuSound.trackState);
  const sound = useSyncExternalStore(menuSound.watch, menuSound.state);
  useEffect(() => {
    const onSettings = (e: Event) => menuSound.settings((e as CustomEvent<AudioSettings>).detail);
    const onVisible = () => menuSound.visible(document.visibilityState !== 'hidden');
    onVisible();
    window.addEventListener(EVENT, onSettings);
    document.addEventListener('visibilitychange', onVisible);
    const leave = menuSound.attach();
    return () => {
      leave();
      window.removeEventListener(EVENT, onSettings);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, []);
  return { track, sound };
}
