/**
 * B5.4: the one sound output of a page. Buses: the voice (one line at a time), the music and the air of a place (both step back under the
 * voice), what is done, what is done far away; behind all of them one limiter. A moment is given as a moment of the page's clock: the engine
 * asks the browser when a sample leaves the computer and begins so much earlier. Nothing here knows the game.
 */
import { imageSrc } from '../api';
import { AHEAD, limiterSource } from './limiter';
import { db, median } from './mix';
import type { Bus, Levels, Take, Track } from './types';

export const RATE = 24000;
/** what should have been heard longer ago than this is not heard at all, ms */
export const LATE = 250;
const KEEP_BYTES = 48e6;
const QUIET = 1e-4;
/** the output counts its time in steps of 128 samples */
const QUANTUM = 128 / RATE;

export interface Note { t: number; what: 'play' | 'skip' | 'voice' | 'voice_end' | 'bed' | 'bed_end' | 'music' | 'music_end' | 'fade' | 'state'; name: string; key?: string; a?: string; /** the moment it was meant for, the moment it is heard, ms of the page's clock */ due?: number; heard?: number; gain?: number; why?: string }
export interface Played { stop(ms: number): void }
export interface Spoken extends Played { /** when its first sample is heard */ start: number; end: Promise<boolean>; double(at: number): void }
interface Loop { g: GainNode; src: AudioBufferSourceNode | null; track: Track; off: boolean }
interface Tune { g: GainNode; src: AudioBufferSourceNode | null; key: string; loop: boolean; until: number; name: string }

export class Engine {
  readonly notes: Note[] = [];
  private ctx: AudioContext | null = null;
  private bus: Record<Bus, GainNode> | null = null;
  private under: { music: GainNode; ambience: GainNode } | null = null;
  private master: GainNode | null = null;
  private limiter: AudioWorkletNode | null = null;
  private ready: Promise<void> = Promise.resolve();
  private readonly buffers = new Map<string, Promise<AudioBuffer | null>>();
  private readonly sizes = new Map<string, number>();
  private readonly beds = new Map<string, Loop>();
  private tune: Tune | null = null;
  private clock: number[] = [];
  private levels: Levels = {};
  private duck = { music_db: -8, ambience_db: -4.5, attack_ms: 85, release_ms: 640 };
  private speaking = 0;
  private held = false;
  private deep = false;
  private pcm: { from: number; pcm: Float32Array }[] | null = null;
  onState: () => void = () => undefined;

  // ------------------------------------------------------------------ the output
  /** Opens the output (a browser lets it sound only after a hand has touched the page). */
  open(): void {
    if (this.ctx) { if (this.ctx.state === 'suspended' && !this.held) void this.ctx.resume().catch(() => undefined); return; }
    const C = typeof window === 'undefined' ? undefined : window.AudioContext;
    if (!C) return;
    let c: AudioContext;
    try { c = new C({ sampleRate: RATE, latencyHint: 'interactive' }); } catch { return; }
    this.ctx = c;
    const gain = (to: AudioNode, v = 1) => { const g = c.createGain(); g.gain.value = v; g.connect(to); return g; };
    const out = c.createGain();
    out.channelCount = 1; out.channelCountMode = 'explicit';
    this.master = gain(out);
    const music = gain(this.master), ambience = gain(this.master), wall = c.createBiquadFilter();
    wall.type = 'lowpass'; wall.frequency.value = 2400; wall.connect(this.master);
    this.under = { music, ambience };
    this.bus = { voice: gain(this.master), music: gain(music), ambience: gain(ambience), sfx: gain(this.master), far: gain(wall) };
    this.setLevels(this.levels);
    c.onstatechange = () => { this.clock = []; this.note({ what: 'state', name: c.state }); this.onState(); };
    this.ready = (async () => {
      const url = URL.createObjectURL(new Blob([limiterSource()], { type: 'text/javascript' }));
      try {
        await c.audioWorklet.addModule(url);
        this.limiter = new AudioWorkletNode(c, 'tb-limiter', { numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [1], channelCount: 1, channelCountMode: 'explicit' });
        this.limiter.port.onmessage = ({ data }) => { if (data.pcm) this.pcm?.push(data); };
        out.connect(this.limiter).connect(c.destination);
      } catch (e) {                       // no worklet: quieter, so that nothing clips
        console.warn('limiter', e);
        out.gain.value = .5;
        out.connect(c.destination);
      } finally { URL.revokeObjectURL(url); }
    })();
    void c.resume().catch(() => undefined);
  }
  get able(): boolean { return this.held || this.ctx?.state === 'running'; }
  /** The voice is not turned down to nothing. */
  get audible(): boolean { return !this.levels.muted && (this.levels.master ?? .8) > 0 && (this.levels.voice ?? .8) > 0; }
  /** What is begun now is heard so much later, ms: as this very output has it, not as it says of itself. */
  get latency(): number {
    const c = this.ctx;
    if (!c) return 0;
    this.at(performance.now());
    return Math.max(0, (c.currentTime + .002 + QUANTUM + AHEAD / RATE) * 1000 + median(this.clock) - performance.now());
  }

  setLevels(l: Levels): void {
    this.levels = l;
    if (!this.ctx || !this.bus || !this.master) return;
    const t = this.ctx.currentTime, set = (g: GainNode, v: number) => g.gain.setTargetAtTime(Math.max(0, Math.min(2, v)), t, .03);
    if (!this.held) set(this.master, l.muted ? 0 : l.master ?? .8);
    // the set was mixed as a whole: the sliders stand at their usual places when it sounds as it was mixed
    set(this.bus.voice, (l.voice ?? .8) / .8);
    set(this.bus.music, (l.music ?? .6) / .6 * MIX.music);
    set(this.bus.ambience, (l.ambience ?? .6) / .6 * MIX.ambience);
    set(this.bus.sfx, (l.sfx ?? .8) / .8);
    set(this.bus.far, (l.sfx ?? .8) / .8);
  }
  setDuck(d: { music_db: number; ambience_db: number; attack_ms: number; release_ms: number }): void { this.duck = d; }

  /** The whole output stands still and goes on from the same sample. */
  async hold(on: boolean): Promise<void> {
    if (!this.ctx || !this.master || this.held === on) return;
    this.held = on;
    const c = this.ctx, g = this.master.gain, full = this.levels.muted ? 0 : this.levels.master ?? .8;
    this.note({ what: 'state', name: on ? 'pause' : 'resume' });
    if (on) {
      g.cancelScheduledValues(c.currentTime);
      g.setValueAtTime(g.value, c.currentTime);
      g.linearRampToValueAtTime(0, c.currentTime + .08);
      await new Promise((r) => setTimeout(r, 90));
      if (this.held) await c.suspend().catch(() => undefined);
    } else {
      await c.resume().catch(() => undefined);
      this.clock = [];
      g.cancelScheduledValues(c.currentTime);
      g.setValueAtTime(0, c.currentTime);
      g.linearRampToValueAtTime(full, c.currentTime + .08);
    }
  }

  // ------------------------------------------------------------------ the clock
  /** The time of the output at which a sample has to begin to be heard at `wall` (ms of the page's clock). */
  private at(wall: number): number {
    const c = this.ctx!, now = performance.now(), s = c.getOutputTimestamp?.();
    const off = s?.performanceTime && s.contextTime ? s.performanceTime - s.contextTime * 1000 : now + (c.baseLatency + (c.outputLatency || 0)) * 1000 - c.currentTime * 1000;
    this.clock = [...this.clock, off].slice(-9);
    return (wall - median(this.clock)) / 1000 - AHEAD / RATE;
  }
  /** When what begins at this time of the output is heard. */
  private heard(t: number): number { return Math.round(((t + AHEAD / RATE) * 1000 + median(this.clock)) * 10) / 10; }

  // ------------------------------------------------------------------ recordings
  load(a: string): Promise<AudioBuffer | null> {
    const had = this.buffers.get(a);
    if (had) { this.buffers.delete(a); this.buffers.set(a, had); return had; }
    const c = this.ctx;
    if (!c) return Promise.resolve(null);
    const p = (async () => {
      const r = await fetch(imageSrc(a));
      if (!r.ok) throw new Error(String(r.status));
      return c.decodeAudioData(await r.arrayBuffer());
    })().then((b) => { this.sizes.set(a, b.length * 4 * b.numberOfChannels); this.spare(); return b; }, (e: unknown) => {
      // a file that is not there or not whole: silence, and the game goes on; it is asked for again with the next event
      this.buffers.delete(a);
      this.note({ what: 'skip', name: 'load', a, why: String((e as Error).message ?? e) });
      return null;
    });
    this.buffers.set(a, p);
    return p;
  }
  private spare(): void {
    let sum = [...this.sizes.values()].reduce((x, y) => x + y, 0);
    for (const a of [...this.buffers.keys()]) {
      if (sum <= KEEP_BYTES) return;
      const size = this.sizes.get(a);
      if (size === undefined || [...this.beds.values()].some((b) => b.track.a === a)) continue;
      this.buffers.delete(a); this.sizes.delete(a);
      sum -= size;
    }
  }

  // ------------------------------------------------------------------ one sound
  /** `due`: when its attack is to be heard, ms of the page's clock. */
  play(take: Take, o: { due: number; gain?: number; bus?: Bus; name: string; key: string; /** cut here, ms after `due` */ until?: number }): Played {
    let g: GainNode | null = null, src: AudioBufferSourceNode | null = null, off = false;
    const said = { name: o.name, key: o.key, a: take.a, due: Math.round(o.due * 10) / 10, gain: o.gain ?? 0 };
    void Promise.all([this.load(take.a), this.ready]).then(([b]) => {
      const c = this.ctx;
      if (off) { this.note({ ...said, what: 'skip', why: 'cancelled' }); return; }
      if (!b || !c || !this.bus) { this.note({ ...said, what: 'skip', why: 'no sound' }); return; }
      const on = take.on / 1000, want = this.at(o.due) - on, first = c.currentTime + .002, t = Math.max(want, first);
      if (t - want > LATE / 1000) { this.note({ ...said, what: 'skip', why: `late ${Math.round((t - want) * 1000)}` }); return; }
      // a little late: the silence before the attack is what is left out
      const skip = Math.min(on, t - want);
      g = c.createGain();
      g.gain.value = db(o.gain ?? 0);
      g.connect(this.bus[o.bus ?? 'sfx']);
      src = c.createBufferSource();
      src.buffer = b;
      src.connect(g);
      src.start(t, skip);
      if (o.until !== undefined) { const end = t + on - skip + o.until / 1000; g.gain.setValueAtTime(g.gain.value, Math.max(t, end - .04)); g.gain.linearRampToValueAtTime(0, end); src.stop(end + .01); }
      this.note({ ...said, what: 'play', heard: this.heard(t + on - skip) });
    });
    return { stop: (ms) => { off = true; if (g && src) this.fade(g, src, ms); } };
  }
  private fade(g: GainNode, src: AudioBufferSourceNode, ms: number): void {
    const c = this.ctx!, t = c.currentTime;
    if (ms <= 0) { g.gain.cancelScheduledValues(t); g.gain.setValueAtTime(0, t); try { src.stop(); } catch { /* it is over */ } return; }
    g.gain.cancelScheduledValues(t);
    g.gain.setValueAtTime(Math.max(QUIET, g.gain.value), t);
    g.gain.exponentialRampToValueAtTime(QUIET, t + ms / 1000);
    try { src.stop(t + ms / 1000 + .02); } catch { /* it has not begun or is over */ }
  }

  // ------------------------------------------------------------------ the voice
  /** One line. Its start is known at once, whether it can be heard or not. */
  async speak(a: string, o: { due: number; gain: number; key: string; deep?: boolean }): Promise<Spoken | null> {
    const [b] = await Promise.all([this.load(a), this.ready]);
    const c = this.ctx;
    if (!b || !c || !this.bus) { this.note({ what: 'skip', name: 'voice', key: o.key, a, why: 'no sound' }); return null; }
    const t = Math.max(this.at(o.due), c.currentTime + .002), g = c.createGain(), src = c.createBufferSource();
    g.gain.value = db(o.gain);
    src.buffer = b;
    src.connect(g).connect(this.bus.voice);
    src.start(t);
    this.press(1, !!o.deep, t);
    let over = false, end: (whole: boolean) => void = () => undefined;
    const done = new Promise<boolean>((r) => { end = r; });
    const finish = (whole: boolean) => { if (over) return; over = true; this.press(-1, false, c.currentTime); this.note({ what: 'voice_end', name: 'voice', key: o.key, a, why: whole ? 'whole' : 'left' }); end(whole); };
    src.onended = () => finish(true);
    const start = this.heard(t);
    this.note({ what: 'voice', name: 'voice', key: o.key, a, due: Math.round(o.due * 10) / 10, heard: start, gain: o.gain });
    return {
      start, end: done,
      stop: (ms) => { if (!over) { finish(false); this.fade(g, src, ms); } },
      // Мара shows herself: a second one says the same, a little behind
      double: (at) => { const d = c.createDelay(.1), x = c.createGain(); d.delayTime.value = .047; x.gain.value = 0; x.gain.setValueAtTime(0, Math.max(c.currentTime, this.at(at))); x.gain.linearRampToValueAtTime(db(-12), Math.max(c.currentTime, this.at(at)) + .02); g.connect(d).connect(x).connect(this.bus!.voice); },
    };
  }
  private press(d: number, deep: boolean, t: number): void {
    this.speaking = Math.max(0, this.speaking + d);
    this.deep = this.speaking > 0 && (deep || (this.deep && d < 0));
    const on = this.speaking > 0, len = (on ? this.duck.attack_ms : this.duck.release_ms) / 1000;
    for (const [g, x] of [[this.under!.music, this.duck.music_db], [this.under!.ambience, this.deep ? Math.min(-8, this.duck.ambience_db) : this.duck.ambience_db]] as const) {
      g.gain.cancelScheduledValues(t);
      g.gain.setValueAtTime(g.gain.value, t);
      g.gain.linearRampToValueAtTime(on ? db(x) : 1, t + len);
    }
  }

  // ------------------------------------------------------------------ the air of a place
  setBeds(list: readonly Track[]): void {
    for (const [key, b] of this.beds) if (!list.some((x) => x.key === key)) {
      b.off = true;
      this.beds.delete(key);
      if (b.src) this.fade(b.g, b.src, b.track.fade);
      this.note({ what: 'bed_end', name: 'bed', key, a: b.track.a });
    }
    for (const track of list) if (!this.beds.has(track.key) && this.ctx && this.bus) {
      const c = this.ctx, b: Loop = { g: c.createGain(), src: null, track, off: false };
      this.beds.set(track.key, b);
      void Promise.all([this.load(track.a), this.ready]).then(([buf]) => {
        if (b.off) return;
        if (!buf) { this.beds.delete(track.key); return; }
        const t = c.currentTime + .01;
        b.src = c.createBufferSource();
        b.src.buffer = buf;
        b.src.loop = true;
        b.src.loopStart = 0;
        b.src.loopEnd = (track.end ?? buf.length) / RATE;
        b.g.gain.setValueAtTime(0, t);
        b.g.gain.linearRampToValueAtTime(1, t + track.fade / 1000);
        b.src.connect(b.g).connect(this.bus!.ambience);
        b.src.start(t);
        this.note({ what: 'bed', name: 'bed', key: track.key, a: track.a, heard: this.heardNow(t) });
      });
    }
  }
  private heardNow(t: number): number { if (!this.clock.length) this.at(performance.now()); return this.heard(t); }

  // ------------------------------------------------------------------ the music: one piece at a time
  get music(): string | null { const x = this.tune; return x && (x.loop || performance.now() < x.until) ? x.key : null; }
  setMusic(track: Track | null, o: { due?: number; name?: string; fade?: number } = {}): void {
    const was = this.tune;
    if (track && was?.key === track.key && this.music) { this.musicGain(track.gain ?? 0); return; }
    if (was) {
      this.tune = null;
      if (was.src && performance.now() < was.until) { this.fade(was.g, was.src, o.fade ?? 560); this.note({ what: 'music_end', name: was.name, key: was.key }); }
    }
    if (!track || !this.ctx || !this.bus) return;
    const c = this.ctx, x: Tune = { g: c.createGain(), src: null, key: track.key, loop: track.end !== undefined, until: Infinity, name: o.name ?? 'music' };
    this.tune = x;
    void Promise.all([this.load(track.a), this.ready]).then(([buf]) => {
      if (this.tune !== x) return;
      if (!buf) { this.tune = null; return; }
      const t = Math.max(o.due === undefined ? 0 : this.at(o.due), c.currentTime + .01);
      x.src = c.createBufferSource();
      x.src.buffer = buf;
      if (x.loop) { x.src.loop = true; x.src.loopStart = 0; x.src.loopEnd = (track.end ?? buf.length) / RATE; }
      x.g.gain.setValueAtTime(x.loop ? 0 : db(track.gain ?? 0), t);
      if (x.loop) x.g.gain.linearRampToValueAtTime(db(track.gain ?? 0), t + 1.2);
      x.src.connect(x.g).connect(this.bus!.music);
      x.src.start(t);
      if (!x.loop) x.until = performance.now() + (t - c.currentTime + buf.duration) * 1000;
      this.note({ what: 'music', name: x.name, key: track.key, a: track.a, heard: this.heardNow(t), gain: track.gain ?? 0 });
    });
  }
  private musicGain(to: number): void {
    const x = this.tune, c = this.ctx;
    if (!x || !c) return;
    x.g.gain.cancelScheduledValues(c.currentTime);
    x.g.gain.setTargetAtTime(db(to), c.currentTime, .5);
  }

  // ------------------------------------------------------------------ what the checks look at
  note(n: Omit<Note, 't'>): void {
    this.notes.push({ t: Math.round(performance.now() * 10) / 10, ...n });
    if (this.notes.length > 3000) this.notes.splice(0, 500);
  }
  report() {
    return { state: this.ctx?.state ?? 'none', rate: this.ctx?.sampleRate, base: this.ctx?.baseLatency, output: this.ctx?.outputLatency, limiter: !!this.limiter, beds: [...this.beds.keys()], music: this.music, speaking: this.speaking,
      buffers: this.buffers.size, bytes: [...this.sizes.values()].reduce((a, b) => a + b, 0), under: this.under && { music: this.under.music.gain.value, ambience: this.under.ambience.gain.value } };
  }
  /** Everything the game puts out from now on, sample by sample, until `stop`. */
  record(on: boolean): Promise<{ start: number; rate: number; pcm: Float32Array } | null> {
    if (!this.limiter) return Promise.resolve(null);
    if (on) { this.pcm = []; this.limiter.port.postMessage('start'); return Promise.resolve(null); }
    this.limiter.port.postMessage('stop');
    return new Promise((r) => setTimeout(() => {
      const got = (this.pcm ?? []).sort((a, b) => a.from - b.from);
      this.pcm = null;
      if (!got.length) return r(null);
      const from = got[0].from, last = got.at(-1)!, pcm = new Float32Array(last.from + last.pcm.length - from);
      for (const x of got) pcm.set(x.pcm, x.from - from);
      this.at(performance.now());
      r({ start: Math.round((from / RATE * 1000 + median(this.clock)) * 10) / 10, rate: RATE, pcm });
    }, 120));
  }
}
/** The music and the air of the set lie so far under its voice. */
export const MIX = { music: 1, ambience: 1 };
