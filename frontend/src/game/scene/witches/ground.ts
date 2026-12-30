/** B5: the map of a scene with everything that lives on it, straight from above, in its own cells, under the grid and the fog. */
import type { SceneInit, SceneLayer, SceneState, Surface } from '../api';
import { openBank, type Bank, type Images } from './bank';
import { create } from './engine/six';
import { ageOf, gestureOf, isOver, type Gesture } from './gesture';
import type { Link } from './link';
import { Look } from './look';
import { mapOf, type StoryMap } from './maps';
import { fairPainter } from './paint/fair';
import { fieldPainter } from './paint/field';
import { grovePainter } from './paint/grove';
import { drawKeysSmall } from './paint/keys';
import { pace } from './pace';
import { canvas, H, partTime, W, type Drawn, type Moment, type Painter } from './paint/painter';
import { roomsPainter } from './paint/rooms';
import { partOf } from './shows';
import { CONTRACT, FOOTING, handOver, hasSlot, openSlots, type Slots } from './slots';

/** Gestures without a picture of their own: the open look alone shows what came of them. */
const SILENT = new Set(['enemy.gone', 'mill.clear', 'mill.ease', 'mill.gone']);
const IDLE_FPS = 30, RISE_MS = 320;

/** The spoon meets the rim, ms after the beginning of a strike: the small ones and the large one alike. */
const BLOW_MS = 460;
/** Which bank a map is drawn from. */
export const bankOf = (map: StoryMap): ['fair' | 'rooms' | 'field' | 'grove', string] =>
  map === 'fair' ? ['fair', 'fair/fair'] : map === 'wood' ? ['grove', 'grove/wood'] : map === 'hill' || map === 'mill' ? ['field', `field/${map}`] : ['rooms', `rooms/${map}`];

/** What of a hand-over lies on a map. */
const PLACES: Partial<Record<StoryMap, string[]>> = { fair: ['fair.sunset'], court: ['court.fedor'], hill: ['hill.kat', 'hill.ritual'], dawn: ['dawn.cast'] };

function painterOf(map: StoryMap, c: HTMLCanvasElement, bank: Bank, still: boolean, slots: Slots, boards: Bank | null): Painter {
  if (map === 'fair') return fairPainter(c, bank, still, slots);
  if (map === 'wood') return grovePainter(c, bank, still);
  if (map === 'hill' || map === 'mill') return fieldPainter(map, c, bank, still, slots, boards?.images.plank);
  return roomsPainter(map, c, bank, still, slots);
}

export function groundLayer(init: SceneInit, link: Link): SceneLayer | null {
  const map = mapOf(init.map);
  if (!map) return null;
  const [raster, g] = canvas(), still = init.still, field = map === 'hill' || map === 'mill';
  const banks: { close(): void }[] = [];
  let painter: Painter | null = null, six: { render(q: Parameters<ReturnType<typeof create>['render']>[0]): unknown; sheet: HTMLCanvasElement } | null = null;
  let look: Look | null = null, going: Gesture[] = [], closed = false, drawn: Drawn = { figures: [], things: [] }, clock = 0, pristine = false, hurried = false, born = 0, images: Images = {};
  const played = new Set<string>();
  link.dark = still ? 0 : 1;

  const start = async () => {
    const [engine, use] = bankOf(map);
    // the boards under a hero at the pot, as long as the hand-over has none of its own
    const mine = map === 'hill' && CONTRACT > 1 && !FOOTING && hasSlot('hill.ritual');
    const [bank, slots, small, boards] = await Promise.all([openBank(engine, use), openSlots(PLACES[map] ?? [], !still), field ? openBank('six', `six/${map}`) : null, mine ? openBank('rooms', 'rooms/boards') : null]);
    images = bank.images;
    banks.push(bank, slots, ...(small ? [small] : []), ...(boards ? [boards] : []));
    if (closed) { for (const b of banks.splice(0)) b.close(); return; }
    painter = painterOf(map, raster, bank, still, slots, boards);
    // no large scene of this map tells the price of a frame when it opens; the sunset over the whole yard does
    if (map === 'fair' && !still) pace.price(slots.price('fair.sunset'));
    if (small) {
      const [sheet] = canvas();
      six = { sheet, render: create(sheet, small.images).render };
    }
    paint(clock);
  };

  function paint(now: number): void {
    if (!painter || !look) return;
    clock = now;
    going = going.filter((x) => !isOver(x, now));
    const m: Moment = { look, now, T: still ? 0 : now / 1000, going, quiet: link.over, still, coming: init.coming };
    const were = drawn.figures.join() + (drawn.spots?.length ?? 0);
    drawn = painter.draw(m);
    if (pristine && drawn.figures.join() + (drawn.spots?.length ?? 0) !== were) init.redraw();      // the board draws the others again
    for (const x of going) {
      if (x.part?.show.mode === 'board' && x.part.id.startsWith('six/') && six) {
        const { show } = x.part, t = partTime(x, now);
        six.render({ scene: map!, effect: x.part.id.slice(4), time: m.T, progress: t / show.d, active: true, span: show.d, settings: { fx: true, lens: false }, visible: [...look.ids()] });
        g.drawImage(six.sheet, 0, 0);
      }
      if (x.fx === 'mill.serve' && !link.over) {
        const l = look, at = (k: unknown): [number, number][] => { const n = typeof k === 'string' ? l.get(k) : undefined; return n ? [[(n.x + .5) * 56, (n.y + .5) * 56]] : []; };
        const { from, via, to, phase } = x.params;
        if (phase === 'given' || phase === 'passed') drawKeysSmall(g, images, ageOf(x, now), x.d, [...at(from), ...at(via), ...at(to)]);
      }
    }
    // the map comes up out of the dark, not with a jump
    if (!born) born = now;
    const dim = still || !now ? 0 : 1 - Math.min(1, (now - born) / RISE_MS);
    link.dark = dim;
    if (dim > 0) {
      g.fillStyle = `rgba(11,15,18,${dim})`;
      g.fillRect(0, 0, W, H);
    }
    pristine = true;
  }

  /** a show of the map runs: it is drawn as often as the card can keep up with */
  const hurries = (now: number): boolean => going.some((x) => !x.stays || ageOf(x, now) < x.d);

  return {
    order: 'ground',
    ready: start(),
    get fps() { return clock - born < RISE_MS || hurries(clock) ? pace.fps : IDLE_FPS; },
    get least() { return pace.least; },
    get beats() { return going.filter((x) => x.fx === 'hill.strike').map((x) => x.start + BLOW_MS); },
    get covers() { return { map: pristine, figures: pristine ? drawn.figures : [], things: pristine ? drawn.things : [], spots: pristine ? drawn.spots : undefined }; },
    get thin() { return pristine ? drawn.thin : undefined; },
    resize(_: Surface) { /* the raster is laid over the whole map: its size on the screen does not matter */ },
    state(s: SceneState) {
      const next = new Look(s), was = look;
      look = next;
      if (was && painter && !still) going.push(...(painter.change?.(was, next, clock) ?? []));
      if (painter) paint(clock);
    },
    play(a, before) {
      const id = `${a.play}/${a.id}`, part = partOf(a);
      if (still || played.has(id)) return false;
      if (!part && !SILENT.has(a.fx) && !(field && /^(hill|mill|enemy)\./.test(a.fx))) return false;
      if (part && part.show.map !== map) return false;
      played.add(id);
      if (SILENT.has(a.fx)) return true;
      const x = gestureOf(a, part, before, link.over);
      if (x.d > 0) going.push(x);
      return true;
    },
    stop(open) {
      // gestures of the map itself (a step, a pit) belong to no line; one that has begun is never heard after its line
      going = going.filter((x) => !x.play || open.includes(x.play));
    },
    frame({ now }) {
      if (!painter || !look) return null;
      // B5.3: the late frames of a show of the map count as well: the sunset is one, and no large scene has told the price here
      const hurry = hurries(now);
      if (hurry && hurried) pace.seen(now); else if (hurry) pace.begin(now);
      hurried = hurry;
      if (!link.solid || !pristine) paint(now); else clock = now;
      return raster;
    },
    // under a picture that closes the field it stands still; it goes on with the frame that opens the field again
    moving: () => !still && !!painter && !link.solid,
    about: () => ({ ...handOver, open: [...handOver.open.keys()] }),
    dispose() {
      closed = true;
      link.dark = 0;
      painter?.dispose?.();
      painter = six = null;
      for (const b of banks.splice(0)) b.close();
      raster.width = raster.height = 0;
    },
  };
}
