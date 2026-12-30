/**
 * B5.4: who says when. One director per page hears what the page shows (the open line, the place, the deeds, the journal) and what the
 * server says of the windows of this computer, and gives the engine its moments. It sounds only in the window the server has named.
 *
 * - A line sounds once in a game: what the server has written down as told (`said`) is silent here, whichever window told it.
 * - The moments of a picture are counted from its beginning on this very screen, those of the words from the recording, the rest from the
 *   line. What has to fall together with the picture goes out with the frame that shows it, so a slow frame takes its sound along.
 * - A line that is closed ends at once: its voice goes out in a moment, what has not sounded yet never does.
 * - A game that is opened or loaded has only the air of its place: no old steps, words, blows or tunes.
 * - The menu of the session holds both clocks (hold.ts).
 */
import type { SceneHost } from '../scene/host';
import type { GameView, LogEntry, StageCue } from '../types';
import type { Shown } from './bus';
import { soundsOf } from './deeds';
import type { Engine, Played, Spoken } from './engine';
import { Takes } from './mix';
import type { Common, Layer, Levels, LineSound, Say, SoundView, SoundWord, Track } from './types';

/** The line this page shows now, whoever says it. */
export interface LineNow { play: string; key: string; audio?: string | null; say?: Say; sounds?: LineSound[]; cues?: StageCue[]; text?: string }
export interface Desk {
  now(): number;
  later(fn: () => void, ms: number): number;
  never(id: number): void;
  /** to the server, on the connection of this page */
  send(m: { type: 'sound'; can: boolean; take?: boolean } | { type: 'said'; play: string }): void;
  /** what becomes of the voice of a line (the words on the table wait for it, spoken.ts) */
  tell(key: string, voice: 'sounds' | 'said' | 'silent'): void;
}

/** How long the words wait for their picture, ms; how much earlier a sound is handed to the output; how long a frame may be late. */
const SHOW_WAIT = 1200, AHEAD = 70, FRAME_LATE = 110;
/** The page is seen this much after its frame was laid: about one refresh. */
const SCREEN = 16;
/** Before a blow the pictures may rest for so long, ms: the frame before the last one is the one that sends the sound. */
const CLEAR = 45;
const LEAVE_VOICE = 50, LEAVE_SOUND = 350, STORY_FIRST = 260;
const FAR = /^(mill\.running\/behind|end\.fin8\/farAnswer|end\.fin9\/behind)$/;
const READING = 62;                       // ms a letter, when nobody reads aloud

interface Item { s: LineSound; done: boolean; timer: number }
interface Run {
  line: LineNow; t0: number; quiet: boolean; begun: boolean; shows: Map<string, number>; voiceAt: number | null; endAt: number | null; items: Item[]; contacts: { item: Item; due: number }[];
  voice: Spoken | null; asked: boolean; /** and when each is heard */ played: { p: Played; due: number }[]; timers: Set<number>; over: boolean;
}

export class Director {
  private word: SoundWord = { type: 'sound', mine: false, taken: false, said: [] };
  private said = new Set<string>();
  private common: Common | null = null;
  private view: GameView | null = null;
  private sound: SoundView | null = null;
  private scope = '';
  private game = '';
  private epoch = 0;
  /** this place was opened by a load, or it is the first one this page sees */
  private loaded = true;
  private wanted: LineNow | null = null;
  private run: Run | null = null;
  private host: SceneHost | null = null;
  private unhost: () => void = () => undefined;
  private readonly takes = new Takes();
  private onceDone = new Set<string>();
  private tunes = new Set<string>();
  private bedsOff = '';
  private signs = new Set<string>();
  private states = new Map<string, { layers: Layer[] }>();
  private beats = new Map<string, number>();
  private fight = false;
  private turn: string | null = null;
  private top: number | null = null;
  private deeds = new Set<number>();
  private lag = 0;
  private frozen: number | null = null;
  private due = new Map<number, { at: number; fn: () => void; timer: number }>();
  private ids = 0;
  private voiced = true;
  private storyAt = -1e9;
  private active = false;

  private readonly engine: Engine;
  private readonly desk: Desk;

  constructor(engine: Engine, desk: Desk) { this.engine = engine; this.desk = desk; }

  // ------------------------------------------------------------------ the clock of the story: it stands while the session is held
  private now(): number { return this.frozen ?? this.desk.now() - this.lag; }
  private wall(t: number): number { return t + this.lag; }
  private later(fn: () => void, at: number): number {
    const id = ++this.ids, x = { at, fn, timer: 0 };
    this.due.set(id, x);
    if (this.frozen === null) this.arm(id, x);
    return id;
  }
  private arm(id: number, x: { at: number; fn: () => void; timer: number }): void {
    x.timer = this.desk.later(() => { this.due.delete(id); x.fn(); }, Math.max(0, x.at - this.now()));
  }
  private never(id: number): void { const x = this.due.get(id); if (x) { this.desk.never(x.timer); this.due.delete(id); } }
  hold(on: boolean): void {
    if (on === (this.frozen !== null)) return;
    if (on) {
      this.frozen = this.now();
      for (const x of this.due.values()) this.desk.never(x.timer);
      void this.engine.hold(true);
      return;
    }
    this.lag = this.desk.now() - this.frozen!;
    this.frozen = null;
    for (const [id, x] of this.due) this.arm(id, x);
    void this.engine.hold(false);
    this.follow();
  }

  // ------------------------------------------------------------------ what the page tells
  setCommon(c: Common | null): void { this.common = c?.pack ? c : null; if (c?.duck) this.engine.setDuck(c.duck); }
  setLevels(l: Levels): void { this.engine.setLevels(l); }
  setScene(h: SceneHost | null): void {
    this.unhost();
    this.host = h;
    this.unhost = h ? h.listen({ begin: (a, start) => this.begins(a.play, a.id, start - this.lag), paint: () => this.painted() }) : () => undefined;
  }
  hear(w: SoundWord): void {
    const was = this.word.mine;
    this.word = w;
    this.said = new Set([...w.said, ...(was && w.mine ? this.said : [])]);
    if (w.mine && !was) this.take();
    else if (!w.mine && was) this.give();
  }
  /** A game was loaded into the same page: the server has said anew what is told. */
  private take(): void {
    this.active = true;
    if (this.loaded && this.wanted && !this.said.has(this.wanted.play)) this.loaded = false;      // it begins here and now
    if (this.loaded) this.settle();
    this.follow();
  }
  private give(): void {
    this.leave();
    this.active = false;
    this.engine.setBeds([]);
    this.engine.setMusic(null, { fade: 80 });
    for (const id of this.beats.values()) this.never(id);
    this.beats.clear();
    this.loaded = true;                                   // coming back it takes up the air alone
  }
  /** What stands here now has been heard, or is not heard any more. */
  private settle(): void {
    const s = this.sound;
    if (s?.music && s.music.end === undefined) this.tunes.add(s.music.of ?? s.music.key);
    this.signs = new Set((s?.signs ?? []).map((x) => x.id));
    this.states = new Map((s?.states ?? []).map((x) => [x.name, x]));
    this.fight = !!this.view?.combat;
    this.turn = this.view?.turn.active ?? null;
  }

  /** `view`: as far as this screen has told it (its dice have landed). `line`: null while nothing is said or the dice are in the air. */
  update(view: GameView, line: LineNow | null, logs: LogEntry[], o: { epoch: number; voiced: boolean }): void {
    const s = view.sound ?? null, scope = JSON.stringify([view.id, view.scene?.id ?? null, view.table?.entry ?? null, o.epoch]);
    this.voiced = o.voiced;
    if (this.game !== view.id || this.epoch !== o.epoch) {
      this.leave();
      this.said = new Set(this.game === view.id || !this.game ? this.word.said : []);
      this.loaded = true;
      this.top = null;
      this.deeds.clear();
    } else if (scope !== this.scope) {
      const had = JSON.parse(this.scope || '[]') as unknown[];
      this.loaded = had[1] === (view.scene?.id ?? null);          // the same place entered anew without another one between: a load
      if (this.active) { this.leave(); this.engine.setMusic(null); }
    }
    const fresh = scope !== this.scope;
    this.game = view.id; this.epoch = o.epoch; this.scope = scope; this.view = view; this.sound = s; this.wanted = line;
    if (fresh) {
      this.onceDone.clear(); this.tunes.clear(); this.bedsOff = ''; this.signs.clear(); this.states.clear(); this.fight = false; this.turn = null;
      if (this.loaded && line && !this.said.has(line.play) && this.active) this.loaded = false;
      if (this.loaded) this.settle();
      else this.signs = new Set((s?.signs ?? []).map((x) => x.id));
    }
    this.journal(logs, fresh && this.loaded);
    this.follow();
  }

  // ------------------------------------------------------------------ one line
  private follow(): void {
    if (!this.active || this.frozen !== null || !this.view) return;
    const line = this.wanted;
    if (this.run && this.run.line.play !== line?.play) this.leave();
    if (line && !this.run) this.enter(line);
    this.air();
  }

  private enter(line: LineNow): void {
    const t0 = this.now(), quiet = this.said.has(line.play);
    const run: Run = this.run = { line, t0, quiet, begun: false, shows: new Map(), voiceAt: null, endAt: null, contacts: [], voice: null, asked: false, played: [], timers: new Set(), over: false,
      items: quiet ? [] : (line.sounds ?? []).map((s) => ({ s, done: false, timer: 0 })) };
    if (quiet) { this.desk.tell(line.key, 'said'); return; }
    this.said.add(line.play);
    this.desk.send({ type: 'said', play: line.play });
    if (line.sounds?.some((s) => s.layers?.length || s.music)) this.storyAt = t0;
    if (line.audio && this.voiced) void this.engine.load(line.audio);
    for (const { s } of run.items) for (const y of s.layers ?? []) if (y.use?.length) void this.engine.load(this.choose(s.name, y, line.play).a);
    this.count(run, 'line', t0);
    const shows = this.pictures(line);
    for (const id of shows) { const at = this.host!.startOf(line.play, id); if (at !== undefined) this.begins(line.play, id, at - this.lag); }
    if (!shows.length) this.speak(run, t0);
    else if (!run.asked) this.after(run, t0 + SHOW_WAIT, () => this.speak(run, this.now()));
  }
  /** The pictures of this line that this screen is going to show. */
  private pictures(line: LineNow): string[] {
    return this.host && !this.host.still ? (line.cues ?? []).filter((c) => c.fx).map((c) => c.id) : [];
  }
  private after(run: Run, at: number, fn: () => void): void { const id = this.later(() => { run.timers.delete(id); if (!run.over) fn(); }, at); run.timers.add(id); }

  /** An action of the pictures has begun on this screen (`start`: ms of the clock of the story). */
  private begins(play: string, id: string, start: number): void {
    const run = this.run;
    if (!run || run.line.play !== play || run.quiet || run.shows.has(id)) return;
    run.shows.set(id, start);
    this.count(run, 'show', start, id);
    this.speak(run, start);
  }

  private speak(run: Run, from: number): void {
    if (run.asked) return;
    run.asked = true;
    const { line } = run, lead = Math.max(0, ...run.items.map((x) => x.s.lead ?? 0)), at = Math.max(from, run.t0) + lead;
    if (!this.pictures(line).length) this.count(run, 'show', Math.max(from, run.t0));
    const silent = () => {
      this.count(run, 'voice', at);
      this.after(run, at + Math.max(1500, (line.text?.length ?? 0) * READING), () => { run.endAt = this.now(); this.count(run, 'after', run.endAt); });
    };
    if (!line.audio || !this.voiced) { if (line.audio) this.desk.tell(line.key, 'silent'); silent(); return; }
    const deep = run.items.some((x) => x.s.layers?.some((y) => y.key === 'equalVoice'));
    void this.engine.speak(line.audio, { due: this.wall(at), gain: line.say?.gain ?? 0, key: line.play, deep }).then((v) => {
      if (run.over) { v?.stop(LEAVE_VOICE); return; }
      if (!v) { this.desk.tell(line.key, 'silent'); silent(); return; }
      run.voice = v;
      this.desk.tell(line.key, this.engine.audible ? 'sounds' : 'silent');
      run.voiceAt = v.start - this.lag;
      this.count(run, 'voice', run.voiceAt);
      void v.end.then((whole) => {
        if (!whole || run.over) return;
        this.desk.tell(line.key, this.engine.audible ? 'said' : 'silent');
        run.endAt = this.now();
        this.count(run, 'after', run.endAt);
      });
    });
  }

  /** The zero of these sounds is known: each gets its moment. */
  private count(run: Run, since: LineSound['from'], zero: number, cue?: string): void {
    for (const x of run.items) {
      const { s } = x;
      if (x.done || x.timer || s.from !== since || (since === 'show' && cue !== undefined && s.cue !== undefined && s.cue !== cue)) continue;
      const due = zero + s.at;
      if (s.contact && since === 'show' && cue !== undefined) {
        run.contacts.push({ item: x, due });
        this.after(run, due + FRAME_LATE, () => this.fire(run, x, this.now()));        // no frame comes: it is heard all the same
        continue;
      }
      x.timer = -1;
      this.after(run, due - AHEAD, () => this.fire(run, x, due));
    }
  }
  /** A frame of the board has been laid. What it shows is heard when it is seen. */
  private painted(): void {
    const now = this.now(), gap = now - this.frame, run = this.run;
    this.frame = now;
    if (gap > 4 && gap < 60) this.gap += (gap - this.gap) * .25;
    if (!run?.contacts.length) return;
    // the output needs its time: the sound leaves a frame or more before the one that will show the contact, for the moment of that one
    const reach = now + this.engine.latency + Math.max(this.gap, CLEAR);
    for (const c of run.contacts.splice(0)) {
      // the frame of a blow comes with the first refresh after its moment, whatever the pace of the pictures is
      const shown = this.host?.aims(this.wall(c.due)) && c.due > now ? c.due + SCREEN / 4 : now + Math.max(0, Math.ceil((c.due - now) / this.gap - .1)) * this.gap;
      if (c.due <= reach) this.fire(run, c.item, shown + SCREEN / 2); else run.contacts.push(c);
    }
  }
  /** the last frame of the pictures and the usual time between two */
  private frame = -1e9;
  private gap = 17;

  private fire(run: Run, x: Item, due: number): void {
    if (x.done || run.over) return;
    x.done = true;
    const { s } = x;
    if (s.once) { if (this.onceDone.has(s.name)) return; this.onceDone.add(s.name); }
    this.sounds(s, due, run.line.play, run);
  }
  private sounds(s: Pick<LineSound, 'name' | 'layers' | 'music' | 'stop'>, due: number, event: string, run: Run | null): void {
    if (s.stop) {
      if (s.stop === 'music') this.engine.setMusic(null);
      else if (s.stop === 'fx') for (const x of run?.played ?? []) x.p.stop(200);
      else { this.bedsOff = this.bedsKey(); this.engine.setBeds([]); }
      this.engine.note({ what: 'fade', name: s.name });
      return;
    }
    if (s.music) { if (!this.view?.combat) this.engine.setMusic(s.music, { due: this.wall(due), name: s.name }); return; }
    this.layers(s.name, s.layers ?? [], due, event, { run });
  }
  /** One phase: its layers, each with its own delay. The air of a place is not laid here: the place does it (`air`). */
  private layers(name: string, list: Layer[], due: number, event: string, o: { run?: Run | null; gain?: number; until?: number; still?: boolean } = {}): void {
    for (const y of list) {
      if (y.bus === 'control') { if (y.key === 'double') o.run?.voice?.double(this.wall(due)); continue; }
      if (y.bus === 'ambience' || !y.use?.length) continue;
      const take = this.choose(name, y, event);
      if (y.bus === 'music') { if (!this.view?.combat || name.startsWith('common.')) this.engine.setMusic({ key: y.key, a: take.a, s: take.s, fade: 560, gain: y.gain }, { due: this.wall(due), name }); continue; }
      const p = this.engine.play(take, { due: this.wall(due + (y.delay ?? 0)), gain: (y.gain ?? 0) + (o.gain ?? 0), bus: FAR.test(name) ? 'far' : 'sfx', name, key: y.key, ...(o.until !== undefined ? { until: o.until } : {}) });
      o.run?.played.push({ p, due: due + (y.delay ?? 0) });
    }
  }
  private choose(name: string, y: Layer, event: string) { return y.use![this.takes.pick([this.game, event, ...name.split('/'), ''].join('|'), y.key, y.use!.length)]; }

  private leave(): void {
    const run = this.run;
    this.run = null;
    if (!run) return;
    run.over = true;
    for (const id of run.timers) this.never(id);
    run.voice?.stop(LEAVE_VOICE);
    // what has been handed over and is not heard yet is taken back whole, what is heard goes out
    const now = this.now();
    for (const x of run.played) x.p.stop(x.due > now ? 0 : LEAVE_SOUND);
    run.contacts = [];
    // what the line leaves behind it (its last tune, the end of the feast) comes although nobody has waited for the last word
    if (!run.quiet && this.active) for (const x of run.items) if (!x.done && x.s.stay) { x.done = true; this.sounds(x.s, this.now() + 300, run.line.play, null); }
  }

  // ------------------------------------------------------------------ the place
  private bedsKey(): string { return `${this.scope}:${(this.sound?.beds ?? []).map((b) => b.key).join()}`; }
  private air(): void {
    const s = this.sound, v = this.view!;
    if (!s || s.silent || !v.started) { this.engine.setBeds([]); this.engine.setMusic(null); return; }
    this.engine.setBeds(this.bedsOff === this.bedsKey() ? [] : s.beds ?? []);
    if (this.bedsOff !== this.bedsKey()) this.bedsOff = '';
    this.battle(s, v);
    if (!v.combat) this.tune(s);
    this.standing(s);
  }
  private tune(s: SoundView): void {
    const m = s.music, playing = this.engine.music;
    if (s.hush || (playing && this.looped && m?.key !== playing)) { this.looped = false; this.engine.setMusic(null); }
    if (!m) return;
    const of = m.of ?? m.key;
    if (m.end !== undefined) { this.looped = true; this.engine.setMusic(m); }
    else if (!this.tunes.has(of)) { this.tunes.add(of); this.looped = false; this.engine.setMusic(m); }
  }
  private looped = false;

  private battle(s: SoundView, v: GameView): void {
    if (v.combat === this.fight) return;
    this.fight = v.combat;
    const kind = s.fight === 'training' ? 'training' : s.fight ?? 'combat';
    if (v.combat) { this.wasTraining = kind === 'training'; if (kind !== 'training') { this.engine.setMusic(null); this.one('common.enter', kind, this.now(), `fight:${v.round}:${this.top ?? 0}`); } }
    else if (!this.wasTraining) this.engine.setMusic(null, { fade: 1100 });
  }
  private wasTraining = false;

  /** What goes on, comes and goes with a state of the place, and what a thing or a figure in sight does. */
  private standing(s: SoundView): void {
    const now = new Map((s.states ?? []).map((x) => [x.name, x])), open = new Set(this.run?.items.map((x) => x.s.name) ?? []);
    for (const x of s.states ?? []) {
      if (x.does === 'enter' && !this.states.has(x.name) && !open.has(x.name)) this.layers(x.name, x.layers, this.now(), `state:${this.scope}`, { gain: x.gain });
      if (x.does === 'loop' && x.every && !this.beats.has(x.name)) this.beat(x.name);
    }
    for (const [name, x] of this.states) if (!now.has(name) && (x as { does?: string }).does === 'leave') this.layers(name, x.layers, this.now(), `state:${this.scope}`);
    for (const [name, id] of this.beats) if (!now.has(name)) { this.never(id); this.beats.delete(name); }
    this.states = now;
    const seen = new Set((s.signs ?? []).map((x) => x.id)), was = new Set([...this.signs].map((x) => x.split(':')[0]));
    for (const x of s.signs ?? []) if (!this.signs.has(x.id) && !open.has(x.name)) {
      const state = !/^slope\.patrol/.test(x.name);
      if (state || was.has(x.id.split(':')[0])) this.layers(x.name, x.layers, this.now() + 40, `sign:${this.scope}:${x.id}`);
    }
    // a figure that has walked behind something is remembered where it was seen last
    this.signs = new Set([...seen, ...[...this.signs].filter((x) => ![...seen].some((y) => y.split(':')[0] === x.split(':')[0]))]);
  }
  /** The wheel: one beat a quarter of a turn, by the clock the picture turns by. */
  private beat(name: string): void {
    const x = this.sound?.states?.find((y) => y.name === name);
    if (!x?.every) return;
    const t = this.now(), n = Math.floor((t + AHEAD + 20 - (x.shift ?? 0)) / x.every) + 1, at = n * x.every + (x.shift ?? 0);
    this.beats.set(name, this.later(() => {
      const code = name.split('/')[0], own = this.run?.items.some((y) => y.s.name.startsWith(`${code}/`) && !this.run!.quiet);
      if (!own) this.layers(name, x.layers, at, `beat:${n}`, { gain: x.gain });
      this.beat(name);
    }, at - AHEAD));
  }

  // ------------------------------------------------------------------ what the table does itself: the common sounds
  private one(code: string, phase: string, due: number, event: string, o: { gain?: number; until?: number } = {}): boolean {
    const list = this.common?.codes?.[code]?.[phase];
    if (!list) return false;
    this.layers(`${code}/${phase}`, list, due, event, o);
    return true;
  }
  private ground = (id: string): string => this.sound?.ground?.[id] ?? 'soil';
  /** The story comes first: beside its own sound a common one of the same moment is left out. */
  private aside(fn: () => void): void { this.later(() => { if (this.active && this.now() - this.storyAt > STORY_FIRST) fn(); }, this.now() + 90); }

  /** The deeds the board of this page shows, with their moments. */
  tellDeeds(list: Shown[]): void {
    if (!this.active || !this.view || !this.common) return;
    for (const { deed, at, arrive } of list) {
      if (this.deeds.has(deed.seq)) continue;
      this.deeds.add(deed.seq);
      const t0 = Math.max(at - this.lag, this.now());
      for (const b of soundsOf(deed, this.view, arrive, this.ground)) this.one(b.code, b.phase, t0 + b.at + (b.contact ? SCREEN : 0), `deed:${this.epoch}:${deed.seq}:${b.actor}`, { gain: b.gain });
    }
  }
  refused(): void { if (this.active) this.one('common.invalid', 'rejected', this.now(), `no:${Math.round(this.now())}`); }
  /** The dice begin to fly on the shared map (`n` of them): the sound ends when they lie. */
  dice(seq: number, n: number, ms: number): void {
    if (this.active && this.view?.dice_mode !== 'physical') this.one('common.digital', n > 1 ? 'multiple' : 'single', this.now(), `dice:${this.epoch}:${seq}`, n > 1 ? { until: ms } : {});
  }

  private journal(logs: LogEntry[], loaded: boolean): void {
    const top = logs.reduce((m, e) => Math.max(m, e.seq), 0), from = this.top;
    this.top = Math.max(top, from ?? 0);
    if (from === null || loaded || !this.active || !this.common) { for (const e of logs) this.deeds.add(e.seq); return; }
    const v = this.view!, t = this.now(), done = new Set<string>();
    const once = (k: string, fn: () => void) => { if (!done.has(k)) { done.add(k); fn(); } };
    const fresh = logs.filter((e) => e.seq > from);
    for (const e of fresh) {
      const d = e.data, id = `log:${this.epoch}:${e.seq}`, open = e.audience === undefined || e.audience === 'all' || v.mode === 'solo';
      if (!open) continue;
      if (e.kind === 'moved' || e.kind === 'enemy_moved') {
        const who = String(d.hero ?? d.enemy ?? ''), far = Array.isArray(d.path) ? d.path.length : 1, foe = e.kind === 'enemy_moved';
        if (foe && !v.enemies.some((c) => c.id === who && !c.hidden)) continue;
        // the figure stands in its new place at once: two steps are enough for any way
        this.aside(() => { const g = this.ground(who); this.one('common.step', g, this.now(), id, { gain: foe ? -5 : 0 }); if (far > 1) this.one('common.step', g, this.now() + 170, `${id}:2`, { gain: foe ? -7 : -3 }); });
      } else if (e.kind === 'check' && d.kind !== 'attack' && typeof d.success === 'boolean') {
        const talk = !!v.world?.dialogue?.private;
        if (!talk) once('check', () => this.aside(() => this.one('common.check', d.success ? 'success' : 'fail', this.now(), id)));
      } else if (e.kind === 'equipped' || e.kind === 'unequipped') once('gear', () => this.aside(() => this.one('common.gear', 'gear', this.now(), id)));
      else if (e.kind === 'item_gained' && !d.told) once('gear', () => this.aside(() => this.one('common.gear', /potion|elixir|flask|oil/.test(String(d.item)) ? 'vial' : 'bag', this.now(), id)));
      else if (e.kind === 'revived') this.one('common.rise', 'rise', t + 60, id);
      else if (e.kind === 'spar_down') this.one('common.fall', 'spar', t + 300, id);
      else if (e.kind === 'dialogue_choice' && this.vote) once('vote', () => this.one('common.vote', 'result', t, id));
    }
    const a = v.turn.active;
    if (v.combat && v.turn.side === 'heroes' && a && a !== this.turn && this.fight && fresh.some((e) => e.kind === 'turn_started')) this.aside(() => this.one('common.turn', 'active', this.now() + 250, `turn:${v.round}:${a}`));
    this.turn = a;
    const q = v.world?.dialogue?.party;
    this.vote = q?.mode === 'vote' && q.heroes.length > 1;
  }
  private vote = false;

  dispose(): void {
    this.leave();
    this.setScene(null);
    for (const x of this.due.values()) this.desk.never(x.timer);
    this.due.clear();
    this.engine.setBeds([]);
    this.engine.setMusic(null, { fade: 80 });
    this.active = false;
  }
  report() {
    const r = this.run;
    return { mine: this.word.mine, taken: this.word.taken, scope: this.scope, loaded: this.loaded, line: r && { play: r.line.play, quiet: r.quiet, voiceAt: r.voiceAt, waits: r.items.filter((x) => !x.done).map((x) => `${x.s.name}@${x.s.from}+${x.s.at}`) }, tunes: [...this.tunes], beats: [...this.beats.keys()], held: this.frozen !== null };
  }
}
export type { Track };
