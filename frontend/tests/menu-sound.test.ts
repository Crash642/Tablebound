import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createMenuSound, type MenuSoundDeps } from '../src/app/menu/menuSound';
import { ambienceVolume, effectVolume, entersDirectly, mayAnswer, openDelay, trackVolume, type Heard, type MenuAudioSettings } from '../src/app/menu/soundRules';
import { claimMenu, releaseMenu } from '../src/app/menu/menuData';
import { onWindowChange, windowMounted, windowUnmounted, type WindowChange } from '../src/app/menu/windows';

/**
 * The menu's sound without a browser: the rules (soundRules.ts), the one owner with a fake audio context (menuSound.ts)
 * and the flow of windows (windows.ts). What the real browser does with them is in e2e/tests-play/menu-sound.spec.ts.
 */

// ------------------------------------------------------------------ rules

describe('volumes follow the one mixer', () => {
  it('answers are «Эффекты», the fire and the lake «Атмосфера», the track «Музыка»; mute silences all', () => {
    const a: MenuAudioSettings = { master: 0.5, music: 0.4, ambience: 1, sfx: 0.8 };
    expect([trackVolume(a), effectVolume(a), ambienceVolume(a)].map((v) => +v.toFixed(3))).toEqual([0.2, 0.4, 0.36]);
    expect([trackVolume, effectVolume, ambienceVolume].map((f) => f({ ...a, muted: true }))).toEqual([0, 0, 0]);
    expect(ambienceVolume({ ...a, ambience: 0 })).toBe(0);            // the bed can be turned off alone
    expect(effectVolume({ ...a, ambience: 0 })).toBeCloseTo(0.4);
  });
});

describe('fast actions collapse', () => {
  const play = (events: [number, Parameters<typeof mayAnswer>[0]][]) => {
    const heard: Heard = {}, out: string[] = [];
    for (const [t, cue] of events) if (mayAnswer(cue, t, heard)) { heard[cue] = t; out.push(`${cue}@${t}`); }
    return out;
  };
  it('the pointer running over the whole menu is not a trill', () => {
    expect(play([0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3].map((t) => [t, 'focus']))).toEqual(['focus@0', 'focus@0.25']);
  });
  it('a window opened and closed at once gives one touch of the page; a rustle never follows a click', () => {
    expect(play([[0, 'press'], [0.1, 'open'], [0.2, 'close'], [0.22, 'focus'], [0.6, 'focus']])).toEqual(['press@0', 'open@0.1', 'focus@0.6']);
  });
  it('the greeting\'s own knock stands for the press that allowed it, and for its window', () => {
    expect(play([[0, 'intro'], [0.02, 'press'], [0.12, 'open'], [0.5, 'focus'], [1, 'press']])).toEqual(['intro@0', 'press@1']);
  });
  it('the page waits for the clasp of the press that opened it', () => {
    expect(openDelay(10, {})).toBe(0);
    expect(openDelay(10, { press: 10 })).toBeCloseTo(0.09);
    expect(openDelay(10.07, { press: 10 })).toBeCloseTo(0.02);
    expect(openDelay(11, { press: 10 })).toBe(0);
  });
});

describe('which «Continue» really enters a game', () => {
  it('a solo or no-GM save of a campaign with both ways first asks who controls the heroes', () => {
    const saved = (mode?: string, status: string | undefined = 'finished') => ({ mode, status });
    expect(entersDirectly(saved('solo'), ['gm', 'no_gm', 'solo'])).toBe(false);
    expect(entersDirectly(saved('no_gm'), ['no_gm', 'solo'])).toBe(false);
    expect(entersDirectly(saved('solo'), ['solo'])).toBe(true);
    expect(entersDirectly(saved('gm'), ['gm', 'no_gm', 'solo'])).toBe(true);
    expect(entersDirectly(saved('solo'), undefined)).toBe(false);     // unknown campaign: no phrase on a guess
    expect(entersDirectly({}, undefined)).toBe(false);
  });
  it('a live game is joined at once', () => {
    expect(entersDirectly({ mode: 'solo', status: 'active' }, ['no_gm', 'solo'])).toBe(true);
  });
});

// ------------------------------------------------------------------ the owner, with a fake audio context

class Param { value = 1; cancelScheduledValues() {} setValueAtTime(v: number) { this.value = v; } linearRampToValueAtTime(v: number) { this.value = v; } }
class Node0 { gain = new Param(); pan = new Param(); connect(n: unknown) { return n; } disconnect() {} }
class Source extends Node0 {
  buffer: { name: string } | null = null; loop = false; loopStart = 0; loopEnd = 0; playbackRate = new Param(); onended: (() => void) | null = null;
  started = false; stopped = false;
  constructor(readonly ctx: Ctx) { super(); }
  start() { this.started = true; this.ctx.sources.push(this); }
  stop() { this.stopped = true; }
}
class Ctx {
  state = 'suspended'; currentTime = 0; destination = {}; onstatechange: (() => void) | null = null; sources: Source[] = []; resumed = 0;
  constructor(readonly allowed: { now: boolean }) {}
  createGain() { return new Node0(); }
  createStereoPanner() { return new Node0(); }
  createBufferSource() { return new Source(this); }
  private to(s: string) { this.state = s; this.onstatechange?.(); }
  resume() { this.resumed++; if (this.allowed.now && this.state === 'suspended') queueMicrotask(() => this.to('running')); return Promise.resolve(); }
  suspend() { this.to('suspended'); return Promise.resolve(); }
  close() { this.state = 'closed'; return Promise.resolve(); }
}

const listeners = new Map<string, Set<() => void>>();
const gesture = (type = 'pointerdown') => [...(listeners.get(type) ?? [])].forEach((f) => f());
const alive = () => [...listeners.values()].reduce((n, s) => n + s.size, 0);
const flush = async (ms = 0) => { await vi.advanceTimersByTimeAsync(ms); };

class Track { volume = 1; paused = true; play() { this.paused = false; return Promise.resolve(); } pause() { this.paused = true; } removeAttribute() {} }

function menu(over: { settings?: MenuAudioSettings | null; allowed?: boolean; turn?: 'mine' | 'other'; broken?: boolean; track?: Track } = {}) {
  const allowed = { now: over.allowed ?? true }, made: Ctx[] = [], decoded: string[] = [];
  let turns = 0;
  const deps: MenuSoundDeps = {
    now: () => Date.now() / 1000,
    context: () => { if (over.broken) throw new Error('no device'); const c = new Ctx(allowed); made.push(c); return c as unknown as AudioContext; },
    decode: async (name) => { decoded.push(name); return { name } as unknown as AudioBuffer; },
    settings: async () => (over.settings === undefined ? { master: 0.8, sfx: 0.8, ambience: 0.6, music: 0.6, muted: false } : over.settings),
    trackPresent: async () => !!over.track,
    track: () => over.track as unknown as HTMLAudioElement,
    turn: (granted) => { turns++; if (over.turn !== 'other') queueMicrotask(granted); return () => { turns--; }; },
  };
  const sound = createMenuSound(deps);
  const names = () => made.flatMap((c) => c.sources).map((s) => s.buffer!.name);
  const beds = () => made.flatMap((c) => c.sources).filter((s) => s.loop && !s.stopped).map((s) => s.buffer!.name);
  return { sound, made, decoded, allowed, names, beds, turns: () => turns };
}
const enter = async (m: ReturnType<typeof menu>) => {
  const leave = m.sound.attach();
  await flush();
  m.sound.home();
  await flush();
  m.sound.greet(true);
  await flush();
  return leave;
};

beforeEach(() => {
  vi.useFakeTimers();
  listeners.clear();
  vi.stubGlobal('window', {
    setTimeout: (f: () => void, ms?: number) => setTimeout(f, ms), clearTimeout: (id?: number) => clearTimeout(id),
    setInterval: (f: () => void, ms?: number) => setInterval(f, ms), clearInterval: (id?: number) => clearInterval(id),
    addEventListener: (t: string, f: () => void) => { (listeners.get(t) ?? listeners.set(t, new Set()).get(t)!).add(f); },
    removeEventListener: (t: string, f: () => void) => { listeners.get(t)?.delete(f); },
  });
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

describe('one owner, one life cycle', () => {
  it('greets once and lays one bed; StrictMode, a second attach and a second greeting add nothing', async () => {
    const m = menu();
    const leave = await enter(m);
    leave();                                                      // StrictMode: off and on again in the same tick
    m.sound.attach();
    await flush(50);
    m.sound.greet(true);
    await flush(50);
    expect(m.names().filter((n) => n === 'intro')).toHaveLength(1);
    expect(m.beds().sort()).toEqual(['air', 'fire']);
    expect(m.made).toHaveLength(1);
    expect(m.decoded.length, 'every file decoded once').toBe(8);
    expect(m.sound.state()).toBe('on');
  });

  it('settings come first: no answer or mute means no audio context and nothing decoded', async () => {
    for (const settings of [null, { master: 0.8, sfx: 0.8, ambience: 0.6, muted: true }, { master: 0, sfx: 1, ambience: 1 }]) {
      const m = menu({ settings });
      await enter(m);
      m.sound.cue('press');
      await flush(100);
      expect([m.made.length, m.decoded.length]).toEqual([0, 0]);
    }
  });

  it('unmuting starts the bed without the greeting; muting puts the context to sleep', async () => {
    const m = menu({ settings: { master: 0.8, sfx: 0.8, ambience: 0.6, muted: true } });
    await enter(m);
    m.sound.settings({ muted: false });
    await flush(20);
    expect(m.beds()).toHaveLength(2);
    m.sound.settings({ muted: true });
    await flush(400);
    expect(m.made[0].state).toBe('suspended');
    expect(m.sound.state()).toBe('silent');
  });

  it('ambience at zero leaves the answers; the bed comes back once, not twice', async () => {
    const m = menu();
    await enter(m);
    m.sound.settings({ master: 0.8, sfx: 0.8, ambience: 0 });
    await flush(600);
    expect(m.beds()).toEqual([]);
    m.sound.cue('press');
    expect(m.names()).toContain('press');
    m.sound.settings({ ambience: 0.5 });
    m.sound.settings({ ambience: 0.6 });
    await flush(20);
    expect(m.beds()).toHaveLength(2);
  });

  it('a refused autoplay: prepared silently, then the first gesture greets, and its press is not a second knock', async () => {
    const m = menu({ allowed: false });
    await enter(m);
    expect(m.sound.state()).toBe('waiting');
    expect(m.decoded.length).toBe(8);
    expect(m.names()).toEqual([]);
    m.allowed.now = true;
    gesture();
    m.sound.cue('press');
    await flush(20);
    expect(m.names().filter((n) => !['fire', 'air'].includes(n))).toEqual(['intro']);
    expect(alive(), 'the gesture listeners are gone').toBe(0);
  });

  it('a first gesture that already starts a game: no greeting, the phrase of the start only', async () => {
    const m = menu({ allowed: false });
    await enter(m);
    m.allowed.now = true;
    m.sound.skipGreeting();
    gesture();
    await flush(5);
    m.sound.launch();
    await flush(20);
    expect(m.names().filter((n) => !['fire', 'air'].includes(n))).toEqual(['start']);
  });

  it('a gesture long after a window was opened does not greet over it', async () => {
    const m = menu({ allowed: false });
    await enter(m);
    m.sound.window('open');
    await flush(1000);
    m.allowed.now = true;
    gesture();
    await flush(20);
    expect(m.names()).not.toContain('intro');
    expect(m.beds()).toHaveLength(2);
  });

  it('hidden: asleep and the turn given back; visible again: the same bed, no greeting', async () => {
    const m = menu();
    await enter(m);
    m.sound.visible(false);
    await flush(400);
    expect(m.made[0].state).toBe('suspended');
    expect(m.turns()).toBe(0);
    m.sound.visible(true);
    await flush(50);
    expect(m.made[0].state).toBe('running');
    expect(m.beds()).toHaveLength(2);
    expect(m.names().filter((n) => n === 'intro')).toHaveLength(1);
  });

  it('a start that fails brings the bed back and never repeats the phrase', async () => {
    const m = menu();
    await enter(m);
    await flush(2000);
    m.sound.launch();
    m.sound.launch();
    await flush(600);
    expect(m.beds()).toEqual([]);
    m.sound.launchFailed();
    await flush(50);
    expect(m.beds()).toHaveLength(2);
    expect(m.names().filter((n) => n === 'start')).toHaveLength(1);
  });

  it('the optional track leaves with the bed: it fades, and it is back at its level when the game did not start', async () => {
    const track = new Track();
    const m = menu({ track });
    const leave = await enter(m);
    expect([track.paused, +track.volume.toFixed(2)]).toEqual([false, 0.48]);
    m.sound.launch();
    await flush(200);
    expect(track.paused).toBe(false);
    expect(track.volume).toBeLessThan(0.3);
    await flush(300);
    expect(track.paused).toBe(true);
    m.sound.launchFailed();
    await flush(20);
    expect([track.paused, +track.volume.toFixed(2)]).toEqual([false, 0.48]);
    leave();
    await flush(150);
    expect(track.paused).toBe(false);
    await flush(600);
    expect(track.paused).toBe(true);
    expect(m.sound.trackState()).toBe('checking');
  });

  it('leaving closes the context, drops the files, gives the turn back; coming back lays a bed without greeting', async () => {
    const m = menu();
    const leave = await enter(m);
    leave();
    await flush(1500);
    expect(m.made[0].state).toBe('closed');
    expect(m.sound.inspect()).toMatchObject({ context: null, buffers: 0, beds: 0, voices: [] });
    expect([m.turns(), alive()]).toEqual([0, 0]);
    m.sound.attach();
    await flush(50);
    expect(m.names().filter((n) => n === 'intro')).toHaveLength(1);
    expect(m.beds()).toHaveLength(2);
  });

  it('only the window whose turn it is sounds', async () => {
    const m = menu({ turn: 'other' });
    await enter(m);
    m.sound.cue('press');
    await flush(100);
    expect(m.made).toHaveLength(0);
    expect(m.sound.state()).toBe('silent');
  });

  it('no audio device: the menu stays usable and says «failed»', async () => {
    const m = menu({ broken: true });
    await enter(m);
    expect(() => { m.sound.cue('press'); m.sound.launch(); m.sound.visible(false); m.sound.visible(true); }).not.toThrow();
    expect(m.sound.state()).toBe('failed');
  });

  it('after a failure the book opened again tries once more', async () => {
    const over = { broken: true };
    const m = menu(over);
    const leave = await enter(m);
    leave();
    await flush(50);
    over.broken = false;
    m.sound.attach();
    await flush(50);
    expect([m.sound.state(), m.beds().length]).toEqual(['on', 2]);
  });

  it('the settings window of a running game is not the menu: it never sounds', async () => {
    const m = menu();
    m.sound.attach();
    await flush(50);                                               // home() was never called: `/` was not shown here
    m.sound.cue('press');
    expect(m.made).toHaveLength(0);
  });
});

// ------------------------------------------------------------------ the flow of windows

describe('a step is one change', () => {
  const book = {}, route = {};
  const seen: WindowChange[] = [];
  let off = () => {};
  beforeEach(() => { seen.length = 0; claimMenu(book, false); off = onWindowChange((c) => seen.push(c)); });
  afterEach(() => { off(); releaseMenu(route); releaseMenu(book); });

  it('open, step and close, whatever the order inside one commit', async () => {
    windowMounted();
    await flush();
    windowUnmounted(); windowMounted();                              // the next step replaces the window
    await flush();
    windowMounted(); windowUnmounted();                              // StrictMode's rehearsal while a window is open
    await flush();
    windowUnmounted();
    await flush();
    windowMounted(); windowUnmounted();                              // opened and gone before anything was painted
    await flush();
    expect(seen).toEqual(['open', 'step', 'step', 'close']);
  });

  it('a window that is still loading behind the veil belongs to the flow: no close and open again', async () => {
    windowMounted();                                                 // the list of the saves
    await flush();
    windowUnmounted(); claimMenu(route, true);                       // «Continue»: the game's route, its veil
    await flush(200);
    expect(seen).toEqual(['open']);
    windowMounted();                                                 // who controls the heroes
    await flush();
    expect(seen).toEqual(['open', 'step']);
    windowUnmounted(); releaseMenu(route);                           // back to the bare book
    await flush();
    expect(seen).toEqual(['open', 'step', 'close']);
  });

  it('the veil gone without a window: closed once; the book gone (the game): nothing to answer', async () => {
    windowMounted();
    await flush();
    windowUnmounted(); claimMenu(route, true);
    await flush();
    releaseMenu(route);
    await flush();
    expect(seen).toEqual(['open', 'close']);
    windowMounted();
    await flush();
    windowUnmounted(); releaseMenu(book);
    await flush();
    expect(seen).toEqual(['open', 'close', 'open']);
  });
});
