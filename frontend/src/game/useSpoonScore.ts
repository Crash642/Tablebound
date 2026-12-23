import { spoonMix } from './SpoonMix';
import { useEffect, useRef } from 'react';
import { imageSrc } from './api';
import { loadSoundSettings, playsHere, type SoundWindow } from './sfx';
import type { GameView } from './types';

const beds: Record<string, string> = {
  fair: 'birds', house: 'fire', wood: 'wind', slope: 'wind', hill: 'fire', court: 'wind', mill: 'water', dawn: 'birds',
};
const cues: Record<string, string> = {
  c1l0047: 'seam', c2l0219: 'seam', c2l0323: 'hatch', c3l0395: 'lock', c3l0439: 'flight',
  c4l0461: 'leaves', c5l0785: 'signal', c6l1011: 'seven', c6l1013: 'iron1', c6l1017: 'iron4',
  c6l1027: 'iron7', c8l1505: 'wheel', c8l1543: 'chain',
};

type Settings = Awaited<ReturnType<typeof loadSoundSettings>> & { music?: number; ambience?: number };
const gestures = ['pointerdown', 'keydown', 'touchend'];

// Session memory is per window. Remember only actual starts, never a rejected autoplay.
export function played(id: string, channel: string, key: string, remember = false) {
  try {
    const slot = 'tb.spoon.' + channel + '.' + id;
    if (remember) sessionStorage.setItem(slot, key);
    return sessionStorage.getItem(slot) === key;
  } catch { return false; }
}

function useLayer(track: string | undefined, bus: 'music' | 'bed' | 'cue', where: SoundWindow,
                  duck: boolean, id: string, event = '') {
  const gain = useRef<(quiet: boolean) => void>(() => {});
  useEffect(() => {
    if (!track || (event && played(id, bus, event))) return;
    const loop = bus !== 'cue';
    const a = new Audio(imageSrc('sp.s.' + track));
    a.loop = loop;
    a.volume = 0;
    const ctl = new AbortController();
    let settings: Settings = {};
    let ready = false, live = true, waiting = false, started = false, quiet = false;
    let timer = 0;

    function ramp(target: number, duration: number, stop = false) {
      window.clearInterval(timer);
      const initial = a.volume;
      const start = performance.now();
      timer = window.setInterval(() => {
        const t = Math.min(1, (performance.now() - start) / duration);
        a.volume = Math.min(1, Math.max(0, initial + t * (target - initial)));
        if (t >= 1) {
          window.clearInterval(timer);
          if (stop) { a.pause(); a.removeAttribute('src'); }
        }
      }, 45);
    }

    function sync() {
      if (!ready || !live) return;
      const routed = playsHere(where, settings.output) && !settings.muted;
      const level = (settings.master ?? .8) * (bus === 'music' ? settings.music ?? .7 : bus === 'bed' ? settings.ambience ?? .6 : settings.sfx ?? .8);
      if (!routed || !level) {
        window.clearInterval(timer);
        a.volume = 0;
        a.pause();
        return;
      }
      if (!loop && started) return;
      const target = level * (loop ? (quiet ? .32 : .72) : .59);
      if (loop) ramp(target, started ? 270 : 1300);
      else a.volume = Math.min(1, target);
      if (!a.paused || waiting) return;
      waiting = true;
      void a.play().then(() => {
        if (!live) { a.pause(); return; }
        started = true;
        if (event) played(id, bus, event, true);
      }).catch(() => {
        if (live) for (const g of gestures) window.addEventListener(g, unlock);
      }).finally(() => { waiting = false; });
    }
    function unlock() {
      for (const g of gestures) window.removeEventListener(g, unlock);
      sync();
    }
    function changed(e: Event) {
      settings = { ...settings, ...(e as CustomEvent<Settings>).detail };
      sync();
    }
    gain.current = (value) => { quiet = value; sync(); };
    window.addEventListener('tb-audio-settings', changed);
    void loadSoundSettings(ctl.signal).then((s) => {
      settings = { ...s, ...settings };
      ready = true;
      sync();
    }).catch(() => {});
    return () => {
      live = false;
      ctl.abort();
      window.removeEventListener('tb-audio-settings', changed);
      for (const g of gestures) window.removeEventListener(g, unlock);
      if (a.paused || !started) { window.clearInterval(timer); a.pause(); a.removeAttribute('src'); }
      else ramp(0, loop ? 650 : 100, true);
    };
  }, [track, bus, where, id, event]);
  useEffect(() => { gain.current(duck); }, [track, duck, event, id]);
}

// Public scene and confirmed lines only. Personal phones never mount this mixer.
export function useSpoonScore(view: GameView | null | undefined, where: SoundWindow) {
  const scene = view?.started && (!view.outcome || view.pause) && view.scene?.image?.startsWith('sp.map.') ? view.scene : null;
  const dialog = view?.world?.dialogue;
  const line = view?.pause ? view.pause.audio : !dialog?.private ? dialog?.audio : null;
  const key = line?.startsWith('sp.v.') ? line.slice(5) : '';
  const event = key ? (view?.pause?.id ?? dialog?.session + '/' + dialog?.step) + '/' + key : '';
  const id = view?.id ?? '';
  const [music, bed, cue] = spoonMix(view, key,
    scene ? view?.combat ? 'battle' : scene.score ?? scene.id : undefined,
    scene ? beds[scene.id] : undefined, scene ? cues[key] : undefined);
  useLayer(music, 'music', where, !!key, id);
  useLayer(bed, 'bed', where, !!key, id);
  useLayer(cue, 'cue', where, false, id, event);
}
