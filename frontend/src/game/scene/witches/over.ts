/**
 * B5: the pictures of the story over the whole board: over the grid and the fog, under everything the page puts above
 * them (words, questions, dice, buttons). One picture at a time and only of a line that is open now.
 *
 * - Its frame is a function of the time since the signal: a slow screen skips frames and never falls behind the words.
 * - A story, an epilogue and the wooden house wait for the reader on their last frame; every other picture gives the board
 *   back. A deed the game asks for gives it back at once, a choice of answers does not let a picture wait.
 * - Two shots that follow each other show no board between them: the first one stays under the opening of the second.
 * - Opened by a load, a line shows only the frame it waits on. Nothing is told twice.
 */
import type { SceneInit, SceneLayer, SceneState } from '../api';
import { openBank, type Bank, type Images } from './bank';
import { fieldRenderer8 } from './engine/field';
import { grove9 } from './engine/grove';
import { settings9, smooth } from './engine/pose';
import { rooms9 } from './engine/rooms';
import { create } from './engine/six';
import type { Gesture } from './gesture';
import { bankOf } from './ground';
import type { Link } from './link';
import { Look } from './look';
import { mapOf, type StoryMap } from './maps';
import { poseOf } from './paint/field';
import { groveAsk } from './paint/grove';
import { drawKeys } from './paint/keys';
import { pace } from './pace';
import { canvas, H, W, type Moment } from './paint/painter';
import { roomAsk, type Room } from './paint/rooms';
import { OVER, partOf, SHOWS, type Part } from './shows';
import { DETAILS, hasSlot, openSlots, type Slots } from './slots';
import { openScene, type Near, type OwnKind, type OwnScene } from './stage';

type G = CanvasRenderingContext2D;
/** Draws the moment `t` of a show on a clear field. True = it closes the field. */
type Draw = (g: G, t: number, m: Moment, x: Gesture) => boolean;
interface Shot {
  part: Part;
  x: Gesture;
  draw: Draw;
  /** seconds of the show: where it begins and where it stands still (or ends) */
  from: number;
  end: number;
  waits: boolean;
  /** opened by a load: only the frame it waits on */
  still: boolean;
  /** comes up out of the board, or out of a picture that had no time to come up, by itself */
  fade: boolean;
  /** an ending is over: from its last large picture to the accepted closing one */
  last: boolean;
  /** the shot before it, until this one closes the field */
  under: HTMLCanvasElement | null;
}

const s = (a: number, b: number, t: number) => smooth((t - a) / (b - a));
const IN = .22, OUT = .3, UNDER = 1, CLOSING = .55;
/** The next line begins a frame or two after the last one has gone (the windows of one computer agree on the moment): so long the
 *  picture stays where it is. Dice may fly between the lines: then it goes, ms. */
const KEPT = 400;
/** B5.2: moments of a picture at which it is drawn once before the map is seen, and the longest this may take, ms. */
const REHEARSED = [.12, .5, .88], REHEARSE_MS = 700;
/** The scenes with a clock of their own: where a part of them begins, how fast it goes, its last moment. */
const OWN: Readonly<Record<string, { kind: OwnKind; at: number; rate: number; last: number }>> = {
  flight: { kind: 'flight', at: 0, rate: 1, last: 6.72 }, wheel: { kind: 'mill', at: 0, rate: 1, last: 9 },
  strike7a: { kind: 'hill', at: 0, rate: 1, last: 5.28 }, strike7b: { kind: 'hill', at: 5.38, rate: 1.05, last: 9.37 },
};
/** What of a hand-over lies over the board of a map. */
const PLACES: Partial<Record<StoryMap, string[]>> = { house: ['house.sparks'], mill: ['mill.keys.first', 'mill.keys.direct', 'mill.keys.via', 'mill.door'], ...(DETAILS.includes('knock') ? { dawn: ['dawn.cast'] } : {}) };
const KINDS: Partial<Record<StoryMap, OwnKind>> = { house: 'flight', hill: 'hill', mill: 'mill' };
/** The wheel when the water already runs to it; the sky of the flight card, from its first spark on. */
const GATE_OPEN = 1.4, SKY = 4.86;
const FORD = [[22, 10], [22, 11], [23, 10], [23, 11]];

/** The moment of the show a line waits on; null = it does not wait and the board comes back. */
export function holdOf({ show, to, line }: Part, choice: boolean): number | null {
  const last = Math.min(to, show.holds?.[line ?? 0] ?? show.hold ?? to);
  if (show.mode === 'plan') return last;
  return choice || show.hold === 0 || (show.mode !== 'story' && show.mode !== 'ending') ? null : last;
}
/** Only the thing put in last is shown with its hand: the rest of the wooden house already stands. */
const beginOf = (part: Part): number => (part.id === 'BE06/0' && part.order ? part.show.d * (.09 + (part.order.length - 1) * .18) : part.from);
/** A shot cut out of a longer one has no edges of its own; neither has a shot that waited. */
const softIn = ({ id, from, show }: Part): boolean => (show.draw === 'keys' && hasSlot(show.slot)) || id === 'strike7b' || from > 0 || show.draw === 'damper' || show.mode === 'plan' || show.mode === 'ending';
const softOut = ({ id, to, show }: Part): boolean => (show.draw === 'keys' && hasSlot(show.slot)) || id.startsWith('strike7') || to < show.d;

export function overLayer(init: SceneInit, link: Link): SceneLayer | null {
  const map = mapOf(init.map);
  if (!map || init.audience !== 'public') return null;
  const [out, g] = canvas(), more: HTMLCanvasElement[] = [out], banks: Bank[] = [], played = new Set<string>();
  const sheet = (): [HTMLCanvasElement, G] => { const c = canvas(); more.push(c[0]); return c; };
  let look: Look | null = null, shot: Shot | null = null, left: { shot: Shot; at: number; next: readonly string[]; laid?: boolean } | null = null, closed = false, ready = false, shown = false, fresh = false, clock = 0, lit = 0;
  let engine: Draw | null = null, six: Draw | null = null, own: OwnScene | null = null, slots: Slots | null = null, images: Images = {}, plate: [HTMLCanvasElement, G] | null = null, near: Near | null = null, full = false, width = init.surface.w;

  /** The hand at the gate of an ending, with its arm: of the hand-over; undefined = the painting knocks with its own fist. */
  const hand: Knock = (to, variant, age) => { slots!.lay(to, 'dawn.cast', { variant, age, now: clock, detail: 'knock' }); };
  const knock = (): Knock | undefined => (slots?.has('dawn.cast') ? hand : undefined);

  const start = async () => {
    const [name, use] = bankOf(map), kind = KINDS[map];
    const wait = [
      map === 'fair' ? null : openBank(name, use).then((b) => { banks.push(b); images = b.images; engine = engineOf(map, sheet()[0], b.images, (a) => { lit = Math.max(lit, a); }, knock); }),
      map === 'fair' || map === 'hill' || map === 'mill' ? openBank('six', `six/${map}`).then((b) => { banks.push(b); six = sixOf(map, sheet()[0], b.images, sheet); }) : null,
      kind ? openScene(kind, () => width).then((x) => { own = x; }) : null,
      openSlots(PLACES[map] ?? [], !init.still).then((x) => { slots = x; }),
    ];
    const got = await Promise.allSettled(wait), bad = got.find((x) => x.status === 'rejected');
    if (closed) return free();
    if (bad) throw (bad as PromiseRejectedResult).reason;
    if (!init.still) await rehearse();
    if (closed) return free();
    ready = link.over = true;
  };
  /**
   * The graphics card builds its programs at the first drawing of a picture. A browser that had never seen it did so in the
   * middle of the story and stood still for up to a quarter of a second. Now the pictures this map can bring are drawn once
   * on a spare sheet while the map is still dark: of an ending its own lines, elsewhere every large picture of the map. The
   * scenes with a clock of their own (`stage.ts`) and the shows of a hand-over (`slots.ts`) do the same for themselves.
   */
  async function rehearse(): Promise<void> {
    if (!look) return;
    const told = (look.s.lines ?? []).flatMap((l) => l.cues.map(partOf)).find((x) => x?.show.mode === 'ending');
    const list = map === 'dawn' ? (told ? Array.from({ length: told.show.lines ?? 0 }, (_, line) => partOf({ fx: 'sp.dawn', params: { show: told.id, line } })) : [])
      : Object.entries(SHOWS).filter(([id, x]) => x.map === map && OVER.has(x.mode) && !(id in OWN) && !hasSlot(x.slot)).map(([show]) => partOf({ fx: 'sp.show', params: { show } }));
    const [c, q] = canvas(), until = performance.now() + REHEARSE_MS, m: Moment = { look, now: 0, T: 0, going: [], quiet: false, still: false };
    try {
      for (const k of REHEARSED) for (const part of list) {
        const paint = part && drawOf(part);
        if (closed || performance.now() > until) return;
        if (!paint) continue;
        const { from, to } = part;
        q.clearRect(0, 0, W, H);
        try { paint(q, from + (to - from) * k, m, { fx: '', params: {}, play: '', start: 0, d: to - from, part, before: null, stays: false }); } catch { /* it says so when it is asked for */ }
        (await createImageBitmap(c, 0, 0, 1, 1)).close();      // the drawing is really done now, and nothing is read back
      }
    } finally {
      c.width = c.height = 0;
      lit = 0;
      near = null;
      full = false;
    }
  }
  function free(): void {
    own?.close();
    own = null;
    slots?.close();
    slots = null;
    for (const b of banks.splice(0)) b.close();
    engine = six = null;
    for (const c of more.splice(0)) c.width = c.height = 0;
  }

  const scene: Draw = (to, t, m, x) => {
    const o = OWN[x.part!.id], before = x.before?.scene.look ?? m.look.s.scene.look;
    // on the way by force the water runs to the wheel already: no gate is opened that stands open
    const at = o.kind === 'mill' && !before.includes('drained') ? GATE_OPEN : o.at, u = Math.min(o.last, at + t * o.rate);
    if (!own!.put(to, u)) return false;
    // one camera for the board and for the picture that grows out of it; the board stands still meanwhile, it only comes closer
    if (!m.still && !x.stays) near = own!.near(u);
    full = !near && own!.full(u);
    return !!near || own!.solid(u);
  };
  const roofs: Draw = (to, t, m, x) => {
    const roof = images.roof, k = roof.width / 1024;                   // the sky is open with the first frame, only the sparks run
    to.drawImage(roof, 0, 60 * k, 1024 * k, 731.4 * k, 0, 0, W, H);
    engine!(to, SKY + t, m, { ...x, part: { ...x.part!, id: 'HA11/0' } });
    return true;
  };
  const keys: Draw = (to, t, _m, x) => { drawKeys(to, images, x.part!.id, t, x.part!.show.d); return false; };
  /** the picture of the hand-over closes the whole field; without it, or when it fails, the own one */
  const brought = (mine: Draw): Draw => (to, t, m, x) => slots!.lay(to, x.part!.show.slot!, { age: t * 1000, now: m.now }) ? true : mine(to, t, m, x);
  const drawOf = ({ id, show }: Part): Draw | null => (id in OWN ? scene : show.draw === 'roofs' ? brought(roofs) : show.draw === 'keys' ? brought(keys) : id === 'honey' || id.startsWith('six/') ? six : engine);

  /** Its picture has not closed the field yet. */
  const thin = (a: Shot): boolean => !a.under && (lit < .98 || clock - a.x.start < IN * 1000);
  /** The picture of a line as it stands when it has been told, without its coming up. */
  function whole(q: G, a: Pick<Shot, 'part' | 'draw' | 'x'>, t: number): void {
    const keep = lit;
    // twice: with the first drawing of a line its painting only learns which of its pictures follow one another
    for (let i = 0; i < 2; i++) {
      q.clearRect(0, 0, W, H);
      a.draw(q, t, { look: look!, now: clock, T: init.still ? 0 : clock / 1000, going: [], quiet: false, still: init.still }, a.x);
    }
    lit = keep;
  }
  function open(part: Part, x: Gesture, choice: boolean, still: boolean): void {
    const draw = drawOf(part), hold = holdOf(part, choice);
    if (!draw) return;
    const ending = part.show.mode === 'ending', later = ending && !still && (part.line ?? 0) > 0;
    let under: HTMLCanvasElement | null = null, fade = !shown && !still && softIn(part);
    if (shown && !still || later) {
      const [c, q] = canvas(), prior = shot ?? left?.shot, was = shown && ending && prior?.part.show.mode === 'ending' && !prior.still ? prior : null;
      const laid = !shot && !!left?.laid, faint = was && !laid ? thin(was) : !shown;
      // B5.4: a line may be read away before its picture has closed the field. Then the picture of that very line is laid under
      // the next one whole: neither the field nor the tokens look through the change. Of the line to come nothing is told.
      if (was && faint) whole(q, was, was.end);
      // nothing has been shown yet (the paintings came later than the line went): a dark sheet in the shape of the picture
      else if (later && !shown) { whole(q, { part, draw, x }, hold ?? part.to); q.globalCompositeOperation = 'source-in'; q.fillStyle = '#08101c'; q.fillRect(0, 0, W, H); q.globalCompositeOperation = 'source-over'; }
      if (shown) q.drawImage(out, 0, 0);
      fade ||= later && (faint || laid);
      under = c;
    }
    shot = { part, x, draw, from: beginOf(part), end: hold ?? part.to, waits: hold !== null, still, last: part.show.mode === 'ending' && part.line === (part.show.lines ?? 0) - 1, fade, under };
  }
  /** A line that was open when this screen came: what waits on it stands there, nothing is told. The wooden house stands again
   * also after a word of the teller has come between two answers. */
  function find(now: number): void {
    fresh = false;
    for (const l of look!.s.lines ?? []) {
      if (init.coming?.(l.play)) continue;
      for (const c of l.cues) {
        const part = partOf(c);
        if (part && OVER.has(part.show.mode) && part.show.map === map && (part.show.mode === 'plan' || !played.has(`${l.play}/${c.id}`)) && holdOf(part, l.choice) !== null)
          open(part, { fx: c.fx, params: c.params, play: l.play, start: now, d: 0, part, before: null, stays: true }, l.choice, true);
      }
    }
  }

  function draw(q: Shot, now: number): boolean {
    const age = Math.max(0, (now - q.x.start) / 1000), t = q.still ? (q.last ? q.part.to : q.end) : Math.min(q.end, q.from + age), left = q.part.to - q.from - age;
    const m: Moment = { look: look!, now, T: init.still ? 0 : now / 1000, going: [], quiet: false, still: init.still };
    const a = (q.fade ? smooth(age / IN) : 1) * (q.waits || q.still || !softOut(q.part) ? 1 : smooth(left / OUT));
    lit = q.under ? 1 - s(.2, .75, age) : 0;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.globalAlpha = 1;
    g.globalCompositeOperation = 'source-over';
    g.clearRect(0, 0, W, H);
    if (q.under && age < UNDER) {
      // the pictures of an ending stand in one place: one melts into the other
      g.globalAlpha = 1 - (q.part.show.mode === 'ending' ? s(.2, .75, age) : s(.75, UNDER, age));
      g.drawImage(q.under, 0, 0);
    } else if (q.part.id === 'flight' && !q.still && age < UNDER) {
      // the room opens out of the board: the small figures of the board do not stand beside the large ones
      g.globalAlpha = .94 * s(0, .28, age);
      g.fillStyle = '#05070d';
      g.fillRect(0, 0, W, H);
    }
    g.globalAlpha = 1;
    const closing = q.last && !q.still ? s(q.end, q.end + CLOSING, q.from + age) : 0;
    if (closing >= 1) return q.draw(g, q.part.to, m, q.x);
    if (a >= 1 && closing <= 0) return q.draw(g, t, m, q.x);
    if (a <= 0) return false;
    const [c, h] = plate ??= sheet();
    h.setTransform(1, 0, 0, 1, 0, 0);
    h.clearRect(0, 0, W, H);
    q.draw(h, t, m, q.x);
    g.globalAlpha = a;
    g.drawImage(c, 0, 0);
    if (closing > 0) {
      h.setTransform(1, 0, 0, 1, 0, 0);
      h.clearRect(0, 0, W, H);
      q.draw(h, q.part.to, m, q.x);
      g.globalAlpha = closing;
      g.drawImage(c, 0, 0);
    }
    g.globalAlpha = 1;
    return false;
  }

  return {
    order: 'over',
    ready: start(),
    get fps() { return shot && (shot.still || shot.waits && shot.from + (clock - shot.x.start) / 1000 > shot.end + UNDER) ? 24 : pace.fps; },
    /** an ending stands in the middle of the road: the tokens of the heroes do not show through its lower edge */
    get hush() {
      // the paintings of an ending are still on their way, or its road comes up out of the dark: nobody stands in that dark
      const dark = ready ? link.dark ?? 0 : 1, told = dark > 0 && look?.s.lines?.some((l) => l.cues.some((c) => partOf(c)?.show.mode === 'ending'));
      return Math.max(told ? dark : 0, (shot ?? left?.shot)?.part.show.mode === 'ending' && shown ? lit : 0);
    },
    get full() { return full && link.solid; },
    get near() { return near && { x: near.x / W, y: near.y / H, k: near.k }; },
    resize(s) { width = s.w; },
    state(next: SceneState) {
      look = new Look(next);
      fresh = true;
      const line = shot && next.lines?.find((l) => l.play === shot!.x.play);
      // a deed is asked for, or answers to choose from have come: no picture waits in their way
      if (shot && (next.asks || line && shot.waits && holdOf(shot.part, line.choice) === null)) shot = null;
      if (next.asks) left = null;
    },
    play(a, before) {
      const id = `${a.play}/${a.id}`, part = partOf(a);
      if (!part || !OVER.has(part.show.mode) || part.show.map !== map || played.has(id)) return false;
      played.add(id);
      if (!look || look.s.asks) return true;
      if (part.show.need === 'ford' && (look.s.combat || !FORD.some(([x, y]) => look!.seen(x, y)))) return true;
      const choice = !!look.s.lines?.find((l) => l.play === a.play)?.choice;
      open(part, { fx: a.fx, params: a.params, play: a.play, start: a.start, d: part.to - part.from, part, before, stays: false }, choice, false);
      return true;
    },
    stop(plays) { if (shot && !plays.includes(shot.x.play)) { left = shot.waits && shown ? { shot, at: clock, next: plays } : null; shot = null; } },
    frame({ now }) {
      clock = now;
      if (!shot && left && now - left.at < KEPT && left.next.some((x) => init.coming?.(x))) {
        const { shot: a } = left;
        if (a.part.show.mode === 'ending' && !a.last && !a.still && !left.laid && thin(a)) {
          g.setTransform(1, 0, 0, 1, 0, 0);
          g.globalAlpha = 1;
          whole(g, a, a.end);                 // the words of the next line are on the screen already
          lit = 1;
          left.laid = true;
        }
        return out;
      }
      near = null;
      full = false;
      if (!ready || !look) return null;
      if (!shot && fresh && !look.s.asks) find(now);
      fresh = false;
      if (shot && !shot.waits && !shot.still && shot.from + (now - shot.x.start) / 1000 >= shot.part.to) shot = null;
      left = null;
      if (!shot) { shown = link.solid = false; return null; }
      if (now - shot.x.start > UNDER * 1000) shot.under = null;
      if (!shot.still) pace.seen(now);
      link.solid = draw(shot, now);
      shown = true;
      return out;
    },
    moving: () => (!!shot || !!left) && !init.still,
    dispose() {
      closed = true;
      link.over = link.solid = false;
      shot = left = look = null;
      if (ready) free();
    },
  };
}

/** The ten paintings of the earlier review and the drop of honey: a clear sheet with the gesture alone. */
function sixOf(map: StoryMap, sheet: HTMLCanvasElement, images: Images, more: () => [HTMLCanvasElement, G]): Draw {
  const { render } = create(sheet, images);
  let soft: [HTMLCanvasElement, G] | null = null;
  return (to, t, m, x) => {
    const { show, id } = x.part!;
    if (id !== 'honey') {
      render({ scene: map, effect: id.slice(4), time: m.T, progress: t / show.d, active: true, span: show.d, settings: { fx: true }, visible: [...m.look.ids()] });
      to.drawImage(sheet, 0, 0);
      return false;
    }
    const u = Math.min(4.7, Math.max(.7, (t * 5) / show.d)), f = s(.02, .35, t) * (1 - s(show.d - .45, show.d - .1, t));
    if (f <= 0) return false;
    render({ scene: map, id, time: u, progress: u / 5, active: true, span: 5, settings: { fx: true, lens: true } });
    // the painting with a soft edge on the darkened yard: no second yard beside it
    const [c, q] = soft ??= more();
    q.globalCompositeOperation = 'copy';
    q.drawImage(sheet, 0, 0);
    q.globalCompositeOperation = 'destination-in';
    q.save();
    q.translate(738, 545);
    q.scale(1, .7);
    const l = q.createRadialGradient(0, 0, 430, 0, 0, 745);
    for (const [at, col] of [[0, '#000'], [.62, '#000e'], [1, '#0000']] as const) l.addColorStop(at, col);
    q.fillStyle = l;
    q.fillRect(-1600, -1600, 3200, 3200);
    q.restore();
    to.save();
    to.globalAlpha = .55 * f;
    to.fillStyle = '#120a14';
    to.fillRect(0, 0, W, H);
    to.globalAlpha = f;
    to.drawImage(c, 0, 0);
    to.restore();
    return false;
  };
}

type Knock = (to: G, variant: string, age: number) => void;
/** The engine of a map on a sheet of its own: only what lies over the board. */
function engineOf(map: StoryMap, sheet: HTMLCanvasElement, images: Images, lit: (a: number) => void, knock: () => Knock | undefined): Draw {
  const base = settings9({ lit, publicOnly: true, order: [], guards: 0, heroes: 0, big: true, sheet: 'over' });
  let paint: (t: number, m: Moment, x: Gesture) => void;
  if (map === 'wood') {
    const grove = grove9(sheet, images);
    paint = (t, m, x) => { grove(groveAsk(x, m.now).e, t, { ...base, T: m.T }); };
  } else if (map === 'hill' || map === 'mill') {
    const field = fieldRenderer8(sheet, images);
    paint = (t, m, x) => {
      const { show } = x.part!, key = show.act!, was = x.before ? [...new Look(x.before).ids()] : [];
      field({ scene: map, t: m.T, key, pose: poseOf(map, m.look, was), sheet: 'over', act: { key, from: '', to: key, hit: 0, duration: show.whole ?? show.d }, local: t, touch: .46, mute: !!show.mute }, base);
    };
  } else {
    const room = rooms9(sheet, images);
    paint = (t, m, x) => {
      const ask = roomAsk(map as Room, { ...m, going: [x] });
      room(ask.e, t, { ...base, ...ask.o, sheet: 'over', knock: knock() });
    };
  }
  return (to, t, m, x) => { paint(t, m, x); to.drawImage(sheet, 0, 0); return false; };
}
