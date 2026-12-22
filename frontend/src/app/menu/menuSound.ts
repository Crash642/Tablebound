/**
 * The sound of the main menu: ONE owner with one life cycle for everything the menu can sound — the greeting, the short
 * answers, the quiet bed of fire, lake and air, and the owner's optional track. Everything is local: eight short files
 * of our own synthesis are bundled with the client, nothing is fetched from outside, nothing is decoded while muted.
 *
 * The order of things:
 *  - the computer's settings are read BEFORE the first sound; without an answer (or on a phone, where they are refused)
 *    the menu stays silent; every later change acts at once (event `tb-audio-settings`);
 *  - a browser may refuse sound until a gesture: the files are prepared silently and the first allowed gesture starts
 *    them. We never try to get around that rule;
 *  - it sounds only while the book is on screen in the window that is visible, and in one window of the browser at a
 *    time (Web Locks); the table and projector views have no book, a settings window opened from a game never greets;
 *  - the greeting sounds once per launch and is skipped when a game is already starting;
 *  - StrictMode's double mount, a refresh of the saves and windows over the book change nothing: the owner outlives
 *    them; leaving for a game or the Workshop fades everything out, closes the audio context and drops the files;
 *  - any failure of the audio means silence, never an exception in a click.
 */
import { loadSoundSettings, playsHere } from '../../game/sfx';
import airUrl from './sound/air.ogg?no-inline';
import closeUrl from './sound/close.ogg?no-inline';
import fireUrl from './sound/fire.ogg?no-inline';
import focusUrl from './sound/focus.ogg?no-inline';
import introUrl from './sound/intro.ogg?no-inline';
import openUrl from './sound/open.ogg?no-inline';
import pressUrl from './sound/press.ogg?no-inline';
import startUrl from './sound/start.ogg?no-inline';
import { ambienceVolume, effectVolume, mayAnswer, openDelay, replaces, trackVolume, type Bed, type Cue, type Heard, type MenuAudioSettings } from './soundRules';
import { LOOP_PAD, LOOP_PERIOD } from './variant';

const FILES: Record<Cue | Bed, string> = { intro: introUrl, press: pressUrl, open: openUrl, close: closeUrl, focus: focusUrl, start: startUrl, fire: fireUrl, air: airUrl };
const FIRST: (Cue | Bed)[] = ['intro', 'press', 'open', 'close', 'focus', 'start'];
const BEDS: Bed[] = ['fire', 'air'];

/** idle: not on screen or the settings are unknown; waiting: the browser wants a gesture; silent: turned off, hidden or
 * another window sounds; on: sounding; failed: no audio here */
export type MenuSoundState = 'idle' | 'waiting' | 'silent' | 'on' | 'failed';
/** The owner's optional track (`/audio/menu-ambient.ogg`), as `data-menu-audio` has always reported it. */
export type MenuTrackState = 'checking' | 'absent' | 'playing' | 'blocked' | 'silent';

export interface MenuSoundDeps {
  now(): number;                                                            // seconds
  context(): AudioContext;
  decode(name: Cue | Bed, signal: AbortSignal): Promise<AudioBuffer>;
  settings(signal: AbortSignal): Promise<MenuAudioSettings | null>;          // null: refused or no answer
  trackPresent(signal: AbortSignal): Promise<boolean>;
  track(): HTMLAudioElement;
  /** calls `granted` when it is this window's turn to sound; returns how to give the turn back */
  turn(granted: () => void): () => void;
}

interface Voice { cue: Cue; src: AudioBufferSourceNode; gain: GainNode }

export function createMenuSound(deps: MenuSoundDeps) {
  let ctx: AudioContext | null = null;
  let out: GainNode | null = null, effects: GainNode | null = null, ambience: GainNode | null = null;
  let buffers = new Map<Cue | Bed, AudioBuffer>();
  let loading: AbortController | null = null;
  let bed: { gain: GainNode; srcs: AudioBufferSourceNode[] } | null = null;
  let voices: Voice[] = [];
  let heard: Heard = {};
  let late: { cue: Cue; at: number } | null = null;

  let attached = false, visible = true, home = false, windowAt: number | null = null, launchedAt: number | null = null;
  let greeting: 'due' | 'asked' | 'done' = 'due';
  let known: MenuAudioSettings | null = null, live: MenuAudioSettings = {};
  let giveTurn: (() => void) | null = null, myTurn = false;
  let life: AbortController | null = null;
  let broken = false;            // no device, no codec: silence until the book is opened again, never a retry in a loop
  let leaving: number | undefined, sleeping: number | undefined, preview: number | undefined;

  let track: HTMLAudioElement | null = null, trackHere = false, trackLevel = 0;
  let state: MenuSoundState = 'idle', trackState: MenuTrackState = 'checking';
  const watchers = new Set<() => void>();
  let onCue: ((cue: Cue) => void) | null = null;

  const tell = (s: MenuSoundState, t: MenuTrackState = trackState) => {
    if (s === state && t === trackState) return;
    state = s;
    trackState = t;
    watchers.forEach((f) => f());
  };
  const safe = <A extends unknown[]>(f: (...a: A) => void) => (...a: A) => {
    if (broken) return;
    try { f(...a); } catch { broken = true; dispose(); tell('failed'); }
  };
  const mix = (): MenuAudioSettings | null => (known || live.master !== undefined ? { ...known, ...live } : null);

  function ramp(node: GainNode, to: number, seconds: number) {
    const t = ctx!.currentTime, g = node.gain;
    const from = g.value;
    g.cancelScheduledValues(t);
    g.setValueAtTime(from, t);
    g.linearRampToValueAtTime(to, t + seconds);
  }

  // ---------------------------------------------------------------- the owner's optional track (an <audio>, as before)
  let fading: number | undefined;
  const stopFade = () => { window.clearInterval(fading); fading = undefined; };
  function fadeTrack(seconds: number) {
    const el = track;
    if (!el || el.paused || fading !== undefined) return;
    const from = el.volume, at = deps.now();
    fading = window.setInterval(() => {
      const left = 1 - (deps.now() - at) / seconds;
      if (left > 0) el.volume = from * left; else { stopFade(); el.pause(); }
    }, 30);
  }
  function applyTrack() {
    if (!trackHere) return;
    const a = mix(), volume = a ? trackVolume(a) : 0;
    if (!attached || !visible || !myTurn || volume === 0 || launchedAt !== null) {
      if (launchedAt !== null && attached && visible && volume > 0) fadeTrack(0.4);   // a game starts: with the bed, not cut
      else { stopFade(); track?.pause(); }
      if (attached) tell(state, 'silent');
      return;
    }
    stopFade();
    track ??= deps.track();
    trackLevel = volume;
    track.volume = volume;
    if (!track.paused) return tell(state, 'playing');
    const el = track;
    el.play().then(() => { if (track === el && !el.paused) tell(state, 'playing'); },
      () => { if (track === el && attached) { tell(state, 'blocked'); listen(true); } });
  }

  // ---------------------------------------------------------------- a gesture allows the sound
  const GESTURES = ['pointerdown', 'touchend', 'click', 'keydown'] as const;
  let listening = false;
  const onGesture = safe(() => {
    if (ctx && ctx.state !== 'running' && wanted()) void ctx.resume().catch(() => undefined);
    if (trackState === 'blocked') applyTrack();
    if (trackState !== 'blocked' && (!ctx || ctx.state === 'running')) listen(false);
  });
  function listen(on: boolean) {
    if (on === listening) return;
    listening = on;
    for (const g of GESTURES) if (on) window.addEventListener(g, onGesture, { capture: true, passive: true }); else window.removeEventListener(g, onGesture, true);
  }

  // ---------------------------------------------------------------- what should sound now
  function wanted(): boolean {
    const a = mix();
    return attached && visible && home && !!a && playsHere('game', a.output) && (effectVolume(a) > 0 || ambienceVolume(a) > 0);
  }

  const update = safe(() => {
    if (attached && visible && mix()) askTurn();
    applyTrack();
    if (!wanted()) return hush(attached && home && mix() ? 'silent' : 'idle');
    prepare();
    if (!myTurn) return hush('silent');
    if (!ctx) {
      ctx = deps.context();
      ctx.onstatechange = update;
      out = ctx.createGain(); effects = ctx.createGain(); ambience = ctx.createGain();
      out.gain.value = 0;
      effects.connect(out); ambience.connect(out); out.connect(ctx.destination);
      const a = mix()!;
      effects.gain.value = effectVolume(a); ambience.gain.value = ambienceVolume(a);
    }
    window.clearTimeout(sleeping);
    sleeping = undefined;
    if (ctx.state !== 'running') {
      tell('waiting');
      listen(true);
      void ctx.resume().catch(() => undefined);      // allowed already, or it waits for the gesture
      return;
    }
    if (trackState !== 'blocked') listen(false);
    const a = mix()!;
    ramp(out!, 1, 0.12);
    ramp(effects!, effectVolume(a), 0.05);
    ramp(ambience!, ambienceVolume(a), 0.12);
    tell('on');
    if (greeting === 'asked' && buffers.has('intro')) greet();
    if (late && deps.now() - late.at < 0.25) { const l = late; late = null; cue(l.cue); }
    late = null;
    applyBed();
  });

  function applyBed() {
    const a = mix();
    const on = !!a && state === 'on' && launchedAt === null && greeting !== 'due' && ambienceVolume(a) > 0 && BEDS.every((b) => buffers.has(b));
    if (on && !bed) {
      const gain = ctx!.createGain();
      gain.gain.value = 0;
      gain.connect(ambience!);
      const srcs = BEDS.map((name) => {
        const src = ctx!.createBufferSource();
        src.buffer = buffers.get(name)!;
        src.loop = true;
        src.loopStart = LOOP_PAD;
        src.loopEnd = LOOP_PAD + LOOP_PERIOD[name];
        if (name === 'fire' && 'createStereoPanner' in ctx!) {                  // the fire is on the left of the picture
          const pan = ctx!.createStereoPanner(), lift = ctx!.createGain();
          pan.pan.value = -0.3;
          lift.gain.value = Math.SQRT2;                                         // a panned mono source is 3 dB quieter than its file
          src.connect(pan).connect(lift).connect(gain);
        } else src.connect(gain);
        src.start(0, LOOP_PAD + Math.random() * LOOP_PERIOD[name]);         // never the same first crackle
        return src;
      });
      bed = { gain, srcs };
      ramp(gain, 1, 2.6);
    } else if (!on && bed) stopBed(launchedAt === null ? 0.45 : 0.28);             // gone before the first line of the scene
  }
  function stopBed(seconds: number) {
    if (!bed || !ctx) return;
    const b = bed;
    bed = null;
    ramp(b.gain, 0, seconds);
    for (const s of b.srcs) s.stop(ctx.currentTime + seconds + 0.02);
    b.srcs[0].onended = () => b.gain.disconnect();
  }

  function hush(s: MenuSoundState) {
    tell(s);
    if (!ctx || ctx.state !== 'running' || sleeping !== undefined) return;
    ramp(out!, 0, 0.12);
    const c = ctx;
    sleeping = window.setTimeout(() => {
      sleeping = undefined;
      voices.forEach((v) => v.src.stop());
      if (c === ctx && c.state === 'running') void c.suspend().catch(() => undefined);
    }, 170);
  }

  function prepare() {
    if (loading) return;
    loading = new AbortController();
    const { signal } = loading, into = buffers;
    const get = (name: Cue | Bed) => deps.decode(name, signal).then((b) => { if (!signal.aborted) into.set(name, b); });
    // the short answers first, so the greeting does not wait for the long loops
    Promise.allSettled(FIRST.map(get)).then(() => { if (!signal.aborted) { settleReady(); update(); } return Promise.allSettled(BEDS.map(get)); })
      .then(() => { if (!signal.aborted) update(); });
  }

  // ---------------------------------------------------------------- one turn for all windows of the browser
  function askTurn() {
    if (giveTurn) return;
    giveTurn = deps.turn(() => { myTurn = true; update(); });
  }
  function endTurn() {
    giveTurn?.();
    giveTurn = null;
    myTurn = false;
  }

  // ---------------------------------------------------------------- the answers
  function play(name: Cue, delay = 0, level = 1) {
    const buffer = buffers.get(name);
    if (!ctx || !buffer) return;
    const now = ctx.currentTime;
    for (const v of voices) if (replaces(name, v.cue)) {
      ramp(v.gain, 0, v.cue === 'intro' ? 0.12 : 0.045);
      v.src.stop(now + (v.cue === 'intro' ? 0.14 : 0.06));
    }
    const src = ctx.createBufferSource(), gain = ctx.createGain();
    src.buffer = buffer;
    gain.gain.value = level;
    if (name !== 'intro' && name !== 'start') src.playbackRate.value = 1 + (Math.random() - 0.5) * 0.05;   // a hand never repeats itself exactly
    src.connect(gain).connect(effects!);
    const voice: Voice = { cue: name, src, gain };
    voices.push(voice);
    src.onended = () => { gain.disconnect(); voices = voices.filter((v) => v !== voice); };
    src.start(now + delay);
    heard = { ...heard, [name]: deps.now() };
    onCue?.(name);
  }
  const cue = safe((name: Cue, level: number = 1) => {
    const now = deps.now();
    if (!mayAnswer(name, now, heard)) return;
    const a = mix();
    if (!a || effectVolume(a) === 0) return;
    if (state === 'waiting' && ctx) { late = { cue: name, at: now }; return; }     // the gesture that allows the sound is on its way
    if (state !== 'on') return;
    play(name, name === 'open' || name === 'close' ? openDelay(now, heard) : 0, level);
  });
  function greet() {
    greeting = 'done';
    const a = mix(), now = deps.now();
    const windowed = windowAt !== null && now - windowAt > 0.4;               // the first gesture may itself open a window
    if (launchedAt === null && !windowed && a && effectVolume(a) > 0) play('intro');
  }

  // ---------------------------------------------------------------- whoever waits to know whether the greeting can sound
  let ready: (() => void)[] = [];
  function settleReady() {
    const r = ready;
    ready = [];
    r.forEach((f) => f());
  }

  function dispose() {
    window.clearTimeout(leaving); window.clearTimeout(sleeping); window.clearTimeout(preview);
    leaving = sleeping = preview = undefined;
    listen(false);
    loading?.abort();
    loading = null;
    buffers = new Map();
    voices = [];
    bed = null;
    late = null;
    const c = ctx;
    ctx = out = effects = ambience = null;
    if (c) {
      c.onstatechange = null;
      if (c.state !== 'closed') void c.close().catch(() => undefined);
    }
    stopFade();
    if (track) {
      track.pause();
      track.removeAttribute('src');
      track = null;
    }
    trackHere = false;
    endTurn();
    settleReady();
  }

  const attach = () => {
    window.clearTimeout(leaving);
    const back = leaving !== undefined && !!life;      // StrictMode, or back before the tail had faded
    leaving = undefined;
    attached = true;
    launchedAt = null;
    if (back) { update(); return detach; }
    life = new AbortController();
    const { signal } = life;
    broken = false;
    known = null;
    live = {};
    heard = {};
    tell('idle', 'checking');
    void deps.settings(signal).catch(() => null).then((s) => { if (!signal.aborted) { known = s; update(); if (!wanted()) settleReady(); } });
    void deps.trackPresent(signal).catch(() => false).then((there) => {
      if (signal.aborted) return;
      trackHere = there;
      if (there) update(); else tell(state, 'absent');
    });
    return detach;
  };
  const detach = () => {
    attached = false;
    // not at once: StrictMode mounts again in the same tick, and a phrase of a real start may finish its last note
    window.clearTimeout(leaving);
    leaving = window.setTimeout(() => {
      const c = !broken && ctx?.state === 'running' ? ctx : null;
      if (!c && (!track || track.paused)) return end();
      listen(false);
      fadeTrack(0.3);
      // the last note of the phrase lands 0.37 s after the press; it may ring on for a moment under the scene
      const rest = launchedAt === null ? 0 : Math.max(0, 0.45 - (deps.now() - launchedAt));
      if (c) {
        stopBed(0.16);
        const g = out!.gain, t = c.currentTime;
        g.cancelScheduledValues(t);
        g.setValueAtTime(g.value, t + rest);
        g.linearRampToValueAtTime(0, t + rest + (launchedAt === null ? 0.18 : 0.4));
      }
      leaving = window.setTimeout(end, (rest + 0.5) * 1000);
    }, 0);
  };
  function end() {
    life?.abort();
    life = null;
    windowAt = launchedAt = null;
    broken = false;                    // the next time the book opens it may try again
    dispose();
    tell('idle', 'checking');
  }

  return {
    /** The book is on screen; the returned function takes it off. */
    attach,
    state: () => state,
    trackState: () => trackState,
    watch(f: () => void): () => void { watchers.add(f); return () => watchers.delete(f); },
    onCue(f: ((cue: Cue) => void) | null) { onCue = f; },
    /** Settings → Звук, live. */
    settings: safe((patch: MenuAudioSettings) => {
      const before = mix();
      live = { ...live, ...patch };
      const after = mix()!;
      update();
      // moving the slider of the effects is answered by the effect itself, once, when the hand rests
      if (before && effectVolume(before) !== effectVolume(after) && !after.muted && !before.muted && before.sfx !== after.sfx) {
        window.clearTimeout(preview);
        preview = window.setTimeout(() => { heard = {}; cue('press'); }, 180);
      }
    }),
    visible(v: boolean) { if (v !== visible) { visible = v; if (!v) { late = null; endTurn(); } update(); } },
    /** The bare menu (`/`) has been on screen in this window: a settings window opened from a game never gets here. */
    home() { if (!home) { home = true; update(); } },
    /** A window over the book opened, changed or closed. */
    window(change: 'open' | 'step' | 'close') {
      if (change === 'open') windowAt = deps.now();
      if (change === 'close') windowAt = null;
    },
    cue,
    /** Resolves when it is known whether the greeting can sound right now (or cannot: muted, blocked, no answer). */
    greetingReady: () => new Promise<void>((r) => { if (state === 'on' && buffers.has('intro')) r(); else ready.push(r); }),
    /** Once per launch: now if the sound is allowed, else with the first allowed gesture; `false` = never (a reload). */
    greet(now: boolean) {
      if (greeting !== 'due') return;
      greeting = now ? 'asked' : 'done';
      update();
    },
    /** The gesture that may allow the sound already starts a game. */
    skipGreeting() { if (greeting !== 'done') greeting = 'done'; },
    /** A game really starts: the phrase resolves, the bed leaves before the scene speaks. */
    launch() {
      if (launchedAt !== null) return;
      greeting = 'done';
      cue('start');
      launchedAt = deps.now();
      update();
    },
    /** It did not start: the bed comes back, the phrase does not. */
    launchFailed() { if (launchedAt !== null) { launchedAt = null; update(); } },
    launching: () => launchedAt !== null,
    /** Tests and measurements: what is alive right now. */
    inspect: () => ({ state, trackState, context: ctx?.state ?? null, voices: voices.map((v) => v.cue), beds: bed ? bed.srcs.length : 0, buffers: buffers.size, trackLevel, myTurn }),
  };
}
export type MenuSound = ReturnType<typeof createMenuSound>;

// ------------------------------------------------------------------ the browser's side

/** Decoded without an audio device, so preparing never opens one. */
let decoder: BaseAudioContext | null = null;
async function decode(name: Cue | Bed, signal: AbortSignal): Promise<AudioBuffer> {
  const r = await fetch(FILES[name], { signal });
  if (!r.ok) throw new Error(`${name}: ${r.status}`);
  decoder ??= new OfflineAudioContext(1, 1, 48000);
  return decoder.decodeAudioData(await r.arrayBuffer());
}

async function settings(signal: AbortSignal): Promise<MenuAudioSettings | null> {
  const s = await loadSoundSettings(signal);
  return 'output' in s ? s : null;                 // a refused request (a phone) leaves an empty object: no answer, no sound
}

/** One sounding menu per browser: the visible window that asked first; the next one follows when it hides or closes. */
function turn(granted: () => void): () => void {
  if (!navigator.locks?.request) { queueMicrotask(granted); return () => undefined; }
  const ctl = new AbortController();
  let release: (() => void) | null = null, over = false;
  navigator.locks.request('tb-menu-sound', { signal: ctl.signal }, () => new Promise<void>((done) => {
    if (over) { done(); return; }
    release = done;
    granted();
  })).catch((e: unknown) => { if (!over && !(e instanceof DOMException && e.name === 'AbortError')) granted(); });
  return () => {
    over = true;
    if (release) release(); else ctl.abort();
  };
}

export const MENU_AUDIO_SLOT = '/audio/menu-ambient.ogg';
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

export const menuSound: MenuSound = createMenuSound({
  now: () => performance.now() / 1000,
  context: () => new AudioContext({ latencyHint: 'interactive' }),
  decode, settings, turn,
  trackPresent: menuAudioPresent,
  track: () => { const a = new Audio(MENU_AUDIO_SLOT); a.loop = true; return a; },
});
