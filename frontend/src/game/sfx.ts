/**
 * 0.3.0 rework §8 — short game sound effects under the «Эффекты» volume (master × sfx, mute = silent). No audio
 * file ships for them: every sound is synthesised on the spot with the Web Audio API (a few oscillators and a burst
 * of noise), so there is nothing to license and nothing to download. They follow the server-confirmed results only
 * (the log of the playthrough), never a guess, and never repeat history: what was in the log when the page opened
 * stays silent. Speech has its own channel (useNarrationVoice); an effect never stops or delays a spoken line.
 */
import { useEffect, useRef } from 'react';
import { useShownLogs } from './rollStage';
import type { LogEntry } from './types';

interface SfxAudio { master?: number; sfx?: number; muted?: boolean; output?: AudioOutput }

/** Settings → Audio → «Устройство вывода»: the game's sound (voice and effects) plays in exactly one window. */
export type AudioOutput = 'game_window' | 'projector_window';
export type SoundWindow = 'game' | 'table';
export function playsHere(where: SoundWindow, output: AudioOutput | undefined): boolean {
  return where === 'table' ? output === 'projector_window' : output !== 'projector_window';
}
/** The saved settings as the audio hooks keep them: the audio block plus the output window. */
export async function loadSoundSettings(signal: AbortSignal): Promise<SfxAudio & { voice?: number }> {
  const r = await fetch('/api/settings', { signal });
  if (!r.ok) return {};
  const s = (await r.json()) as { audio?: SfxAudio & { voice?: number }; hardware?: { audio_output?: AudioOutput } };
  return { ...(s.audio ?? {}), output: s.hardware?.audio_output };
}

export type Sfx = 'roll' | 'success' | 'fail' | 'hit' | 'heal' | 'item' | 'quest' | 'quest_fail' | 'death' | 'trap' | 'victory' | 'defeat' | 'scene';

const EVENT = 'tb-audio-settings';
const GESTURES = ['pointerdown', 'keydown', 'touchend'] as const;

export function sfxVolume(a: SfxAudio): number {
  return a.muted ? 0 : Math.max(0, Math.min(1, (a.master ?? 0.8) * (a.sfx ?? 0.7)));
}

/** Which effect a log line deserves (null = none); several lines of one beat give at most one sound each. */
export function sfxFor(e: LogEntry): Sfx | null {
  const d = e.data;
  switch (e.kind) {
    case 'check': return d.crit ? 'success' : d.fumble ? 'fail' : d.success ? 'roll' : 'fail';
    case 'damage': return 'hit';
    case 'heal': return d.amount === 0 ? null : 'heal';          // the song reached somebody whole: nothing was healed
    case 'item_gained': case 'item_taken': return 'item';   // item_taken: the public line a shared window sees
    case 'quest_done': case 'quest_rewarded': return 'quest';
    case 'quest_failed': return 'quest_fail';
    case 'death': return 'death';
    case 'trap_triggered': return 'trap';
    case 'outcome': return d.outcome === 'defeat' ? 'defeat' : 'victory';
    case 'scene_entered': return 'scene';
    default: return null;
  }
}

let ctx: AudioContext | null = null;
function audio(): AudioContext | null {
  if (ctx) return ctx;
  const C = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!C) return null;
  try { ctx = new C(); } catch { return null; }
  return ctx;
}

function tone(c: AudioContext, out: GainNode, at: number, freq: number, dur: number, type: OscillatorType, vol: number, slide = 0) {
  const o = c.createOscillator();
  const g = c.createGain();
  o.type = type;
  o.frequency.setValueAtTime(freq, at);
  if (slide) o.frequency.exponentialRampToValueAtTime(Math.max(30, freq * slide), at + dur);
  g.gain.setValueAtTime(0.0001, at);
  g.gain.exponentialRampToValueAtTime(vol, at + 0.012);
  g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
  o.connect(g).connect(out);
  o.start(at);
  o.stop(at + dur + 0.02);
}

function noise(c: AudioContext, out: GainNode, at: number, dur: number, vol: number, hp = 800) {
  const len = Math.max(1, Math.round(c.sampleRate * dur));
  const buf = c.createBuffer(1, len, c.sampleRate);
  const ch = buf.getChannelData(0);
  for (let i = 0; i < len; i++) ch[i] = (Math.random() * 2 - 1) * (1 - i / len);
  const s = c.createBufferSource();
  s.buffer = buf;
  const f = c.createBiquadFilter();
  f.type = 'highpass';
  f.frequency.value = hp;
  const g = c.createGain();
  g.gain.value = vol;
  s.connect(f).connect(g).connect(out);
  s.start(at);
}

/** Play one effect now at `volume` (0..1). Returns false when the browser has no audio or it is still locked. */
export function playSfx(kind: Sfx, volume: number): boolean {
  const c = audio();
  if (!c || volume <= 0 || c.state !== 'running') return false;
  const out = c.createGain();
  out.gain.value = volume * 0.5;
  out.connect(c.destination);
  const t = c.currentTime + 0.01;
  switch (kind) {
    case 'roll': for (let i = 0; i < 4; i++) noise(c, out, t + i * 0.06, 0.04, 0.5, 2000); tone(c, out, t + 0.26, 660, 0.18, 'triangle', 0.35); break;
    case 'success': for (let i = 0; i < 4; i++) noise(c, out, t + i * 0.06, 0.04, 0.5, 2000); [660, 880, 1320].forEach((f, i) => tone(c, out, t + 0.26 + i * 0.08, f, 0.22, 'triangle', 0.35)); break;
    case 'fail': for (let i = 0; i < 4; i++) noise(c, out, t + i * 0.06, 0.04, 0.5, 2000); tone(c, out, t + 0.26, 330, 0.3, 'sawtooth', 0.18, 0.6); break;
    case 'hit': noise(c, out, t, 0.12, 0.9, 300); tone(c, out, t, 140, 0.2, 'sine', 0.6, 0.5); break;
    case 'heal': [523, 659, 784].forEach((f, i) => tone(c, out, t + i * 0.09, f, 0.35, 'sine', 0.3)); break;
    case 'item': tone(c, out, t, 988, 0.09, 'square', 0.15); tone(c, out, t + 0.08, 1319, 0.16, 'square', 0.15); break;
    case 'quest': [523, 659, 784, 1047].forEach((f, i) => tone(c, out, t + i * 0.11, f, 0.5, 'triangle', 0.3)); break;
    case 'quest_fail': tone(c, out, t, 392, 0.35, 'triangle', 0.3, 0.8); tone(c, out, t + 0.3, 311, 0.5, 'triangle', 0.3, 0.8); break;
    case 'death': tone(c, out, t, 220, 1.1, 'sawtooth', 0.22, 0.45); noise(c, out, t, 0.3, 0.4, 150); break;
    case 'trap': noise(c, out, t, 0.08, 0.9, 1200); tone(c, out, t + 0.04, 880, 0.25, 'square', 0.15, 0.4); break;
    case 'victory': [392, 523, 659, 784].forEach((f, i) => tone(c, out, t + i * 0.16, f, 0.7, 'triangle', 0.32)); break;
    case 'defeat': [392, 330, 262, 196].forEach((f, i) => tone(c, out, t + i * 0.22, f, 0.8, 'sine', 0.3)); break;
    case 'scene': noise(c, out, t, 0.6, 0.25, 400); tone(c, out, t + 0.1, 196, 0.8, 'sine', 0.2, 1.5); break;
  }
  return true;
}

/** The effects of new log lines on this screen, at master × sfx; nothing for the history present at load. */
export function useGameSfx(all: LogEntry[], enabled: boolean, where: SoundWindow = 'game'): void {
  const logs = useShownLogs(all);     // U3: in a window with the shared dice a result is heard when they land, not before
  const settings = useRef<SfxAudio>({});
  const seen = useRef<number | null>(null);
  useEffect(() => {
    const ctl = new AbortController();
    void loadSoundSettings(ctl.signal).then((s) => { settings.current = { ...s, ...settings.current }; }).catch(() => undefined);
    const onChange = (e: Event) => { settings.current = { ...settings.current, ...(e as CustomEvent<SfxAudio>).detail }; };
    // a browser starts audio only after a user gesture: the first one unlocks the context (never earlier)
    const unlock = () => { void audio()?.resume().catch(() => undefined); };
    window.addEventListener(EVENT, onChange);
    for (const g of GESTURES) window.addEventListener(g, unlock, { passive: true });
    return () => {
      ctl.abort();
      window.removeEventListener(EVENT, onChange);
      for (const g of GESTURES) window.removeEventListener(g, unlock);
    };
  }, []);
  const top = logs.reduce((m, e) => Math.max(m, e.seq), 0);
  useEffect(() => {
    if (seen.current === null) { seen.current = top; return; }
    const fresh = logs.filter((e) => e.seq > (seen.current ?? 0));
    seen.current = Math.max(seen.current, top);
    if (!enabled || !playsHere(where, settings.current.output)) return;
    const kinds = [...new Set(fresh.map(sfxFor).filter((k): k is Sfx => k !== null))].slice(0, 3);
    const v = sfxVolume(settings.current);
    kinds.forEach((k, i) => window.setTimeout(() => {
      const played = playSfx(k, v);
      document.documentElement.dataset.lastSfx = `${k}:${played ? 'played' : 'silent'}`;   // observable for tests only
    }, i * 260));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [top]);
}
