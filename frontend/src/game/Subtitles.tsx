/**
 * The teller's words on the shared screens (the field of the computer and the table / projector window): subtitles at the
 * lower edge, two lines at a time, so that what the words are about stays in sight on the map above them. A longer text
 * turns its pages by itself at the pace of the voice and stays on the last one; the whole of it is on the phones and in the
 * panel of the computer. Nothing waits for a page: only the players' own «Continue» closes the pause.
 *
 * The strip measures itself by the box it lies in, not by the window: on a calibrated table that box is the plane of the
 * table (CalibratedTable.tsx), and the text is turned and straightened together with the board.
 *
 * It hides no figure while there is room for it elsewhere: a hero in the lowest row has the strip beside them, and only a
 * full lower edge sends it to the upper one (`stripPlace`). The board never moves. The place is chosen when the teller begins
 * and holds until they have finished, whoever comes or goes meanwhile; the next telling on this map keeps it if it is free.
 *
 * B5.2: the ground on which this very line is played counts as taken too (`busy.ts`, measured on the shows themselves): the
 * words do not lie on what they tell. The computer may keep them at one edge, change the letters and the ground behind them;
 * the change is seen at once, in the middle of a phrase as well. A page ends where a sentence ends, or where a long one takes
 * breath (`pagesOf`), not in the middle of a thought.
 */
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from 'react';
import { useT } from '../i18n';
import { boardOf, figuresIn, mapIn } from './boardPlace';
import { onHold } from './hold';
import { busyOf, keyOf } from './scene/busy';
import type { GameView } from './types';

/** Lines on the screen at once: `.pf-event-lines` in game.css shows exactly so many. */
export const LINES = 2;
/** Letters a second: the pace of the prepared voices of the game (13–15). */
const PACE = 14;

/** The pace of a line whose recording is known: `s` seconds for the whole text (a slip in the data is not believed). */
export const paceOf = (letters: number, s?: number): number => (s && s > 0 ? Math.min(20, Math.max(9, letters / s)) : PACE);

/** How long a page (0, 1, …) stays, ms: as long as its own lines are read aloud, and never a flash. */
export function pageMs(letters: number, lines: number, page: number, pace = PACE): number {
  const all = Math.max(1, lines), own = Math.max(1, Math.min(LINES, all - page * LINES));
  return Math.max(2600, Math.round((letters * (own / all) / pace) * 1000));
}

/** One page: what is read on it, where that begins in the whole text, and of a phrase longer than a page which of its lines. */
export interface Page { text: string; from: number; shift: number; lines: number }
/** The end of a sentence (what goes on after a reply — «Стой! — кричит он» — is the same one), and where a long one takes breath. */
const BREAKS = [/(?<=[.!?…][»"”)]*)\s+(?!\p{Ll}|[—–-]\s*\p{Ll})|\n+/gu, /(?<=[,;:]|\s[—–])\s+/gu];

/** The text by pages of `LINES` lines, as many whole sentences on each as it holds; `linesOf`: how many lines a text takes here. */
export function pagesOf(text: string, linesOf: (part: string) => number): Page[] {
  const out: Page[] = [];
  const lay = (from: number, to: number, breaks: RegExp[]) => {
    const parts: [number, number][] = [], lines = (a: number, b: number) => linesOf(text.slice(a, b));
    let a = from, open: [number, number, number] | null = null;
    for (const m of text.slice(from, to).matchAll(breaks[0])) { if (from + m.index > a) parts.push([a, from + m.index]); a = from + m.index + m[0].length; }
    if (a < to) parts.push([a, to]);
    const close = () => { if (open) out.push({ text: text.slice(open[0], open[1]), from: open[0], shift: 0, lines: open[2] }); open = null; };
    for (const [x, y] of parts) {
      const both: number = open ? lines(open[0], y) : Infinity;
      if (open && both <= LINES) { open = [open[0], y, both]; continue; }
      close();
      const own = lines(x, y);
      if (own <= LINES) open = [x, y, own];
      else if (breaks.length > 1) lay(x, y, breaks.slice(1));
      // no place to breathe at all: its lines go by two at a time
      else for (let k = 0, n = Math.ceil(own / LINES); k < n; k++) out.push({ text: text.slice(x, y), from: x + Math.floor((y - x) * k / n), shift: k, lines: own });
    }
    close();
  };
  lay(0, text.length, BREAKS);
  return out.length ? out : [{ text, from: 0, shift: 0, lines: 1 }];
}

/** Where the strip lies: at which edge and between which shares of the width (its text stands in the middle of them). */
export interface StripPlace { edge: 'bottom' | 'top'; x0: number; x1: number }
/** Letters' heights: the widest strip, the narrowest that still reads well, the narrowest at all, and how high two lines are
 * (`.pf-event` in game.css) */
const WIDE = 46, FAIR = 20, LEAST = 12, TALL = 3.4;

type Taken = readonly { x: number; y: number; w: number; h: number }[];
/** `edge`: only there (the owner said so); `busy`: where the line is played, given up before a figure is. */
export function stripPlace(box: { w: number; h: number; em: number }, figures: Taken, was: StripPlace | null = null, { edge = null, busy = [] }: { edge?: StripPlace['edge'] | null; busy?: Taken } = {}): StripPlace {
  if (busy.length) {
    const p = placeAt(box, [...figures, ...busy], was, edge);
    if (p.free) return p.place;
  }
  return placeAt(box, figures, was, edge).place;
}

function placeAt(box: { w: number; h: number; em: number }, figures: Taken, was: StripPlace | null, only: StripPlace['edge'] | null): { place: StripPlace; free: boolean } {
  const { w, h, em } = box, full = Math.min(WIDE * em, .94 * w), high = TALL * em + .01 * h, side = .01 * w;
  const middle = (edge: StripPlace['edge']): StripPlace => ({ edge, x0: .5 - full / w / 2, x1: .5 + full / w / 2 });
  /** the free stretches of an edge, px */
  const free = (edge: StripPlace['edge']) => {
    const at = figures.filter((f) => (edge === 'bottom' ? f.y + f.h > h - high : f.y < high)).map((f) => [f.x - f.w * .12, f.x + f.w * 1.12] as const).sort((a, b) => a[0] - b[0]);
    const out: [number, number][] = [];
    let from = side;
    for (const [a, b] of at) { if (a > from) out.push([from, Math.min(a, w - side)]); from = Math.max(from, b); }
    if (from < w - side) out.push([from, w - side]);
    return out;
  };
  const fits = (p: StripPlace) => free(p.edge).some(([a, b]) => a <= p.x0 * w + .5 && b >= p.x1 * w - .5);
  const edges = only ? [only] : ['bottom', 'top'] as const, found = (place: StripPlace) => ({ place, free: true });
  if (was && (!only || was.edge === only) && fits(was)) return found(was);
  /** the widest stretch of an edge, as near to the middle as it lets the strip be */
  const beside = (edge: StripPlace['edge']) => {
    const [a, b] = free(edge).reduce((m, x) => (x[1] - x[0] > m[1] - m[0] ? x : m), [0, 0] as [number, number]), room = Math.min(full, b - a), x = Math.min(Math.max(a, (w - room) / 2), b - room);
    return { room, place: { edge, x0: x / w, x1: (x + room) / w } };
  };
  for (const edge of edges) {
    if (fits(middle(edge))) return found(middle(edge));
    const b = beside(edge);
    if (b.room >= Math.min(FAIR * em, full)) return found(b.place);
  }
  // a crowd at both edges: the widest gap there is, or the usual place over somebody
  const [low, up] = [beside('bottom'), beside('top')], best = only ? (only === 'top' ? up : low) : up.room > low.room * 1.3 ? up : low;
  return { place: best.room >= LEAST * em ? best.place : middle(only ?? 'bottom'), free: false };
}
const USUAL: StripPlace = { edge: 'bottom', x0: 0, x1: 1 };

/** The words of a big event: a narration, the question of a transition, the end of the game. A talk has none here. */
export function eventText(view: GameView, t: (k: string, p?: Record<string, string | number>) => string): string | null {
  const p = view.pause;
  if (p) return p.text || view.world?.narrative?.text || (p.kind === 'transition' && p.to_scene_name ? t('play.pause.to_scene', { name: p.to_scene_name }) : t(`play.pause.${p.kind}`));
  return view.outcome ? t(`play.outcome.${view.outcome}`) : null;
}

/** How the owner wants the words on the table: the mode, the letters (1 = usual) and the ground behind them (0–1). */
export interface Words { mode: 'auto' | 'hide' | 'top' | 'bottom'; size: number; back: number }
export const wordsOf = (d: GameView['display']): Words => ({
  mode: d?.projector_text === false ? 'hide' : d?.projector_text_mode ?? 'auto', size: (d?.projector_text_size ?? 100) / 100, back: (d?.projector_text_back ?? 72) / 100,
});

/** `on`: nothing is said now (the dice are in the air, or the owner keeps the words off this screen). */
export function FieldEvent({ view, testId, on = true, words }: { view: GameView; testId: string; on?: boolean; words?: Words }) {
  const edge = words?.mode === 'top' || words?.mode === 'bottom' ? words.mode : null, size = words?.size ?? 1, line = `${view.pause?.text_id} ${keyOf(view)}`;
  const t = useT(), text = on ? eventText(view, t) : null;
  const layer = useRef<HTMLDivElement>(null), kept = useRef<{ key: string; scene?: string; place: StripPlace; telling: boolean } | null>(null);
  const [place, setPlace] = useState(USUAL);
  useLayoutEffect(() => {
    const el = layer.current;
    if (!el || !text) {
      if (kept.current) kept.current.telling = false;
      return undefined;
    }
    const look = () => {
      const at = mapIn(el), strip = el.querySelector('.pf-event'), w = el.clientWidth, h = el.clientHeight, k = kept.current, scene = view.scene?.id;
      if (!at || !strip || !w || !h) return;
      const key = JSON.stringify([scene, at, w, h, edge, size, line]);
      if (k?.telling && k.key === key) return;
      const next = stripPlace({ w, h, em: parseFloat(getComputedStyle(strip).fontSize) }, figuresIn(view, at), k?.scene === scene ? k?.place : null, { edge, busy: busyOf(view, at) });
      kept.current = { key, scene, place: next, telling: true };
      setPlace(next);
    };
    look();
    // a window or a table of another size is another map to stand on
    const sizes = new ResizeObserver(look), moved = new MutationObserver(look);
    sizes.observe(el);
    // the words of a new place may be here before its map is: they are laid out when it comes
    let soon = 0;
    const meet = () => {
      const board = boardOf(el);
      if (!board) { soon = window.setTimeout(meet, 60); return; }
      moved.observe(board, { attributes: true, attributeFilter: ['data-z', 'data-ox', 'data-oy'] });
      look();
    };
    meet();
    return () => { window.clearTimeout(soon); sizes.disconnect(); moved.disconnect(); };
  }, [view, text, edge, size, line]);
  if (!text) return null;
  return (
    <div className="pf-sub" ref={layer} data-edge={place.edge} data-mode={words?.mode} style={{ '--at': (place.x0 + place.x1) / 2, '--room': place.x1 - place.x0, '--letters': size, '--back': words?.back ?? .82 } as CSSProperties}>
      <Strip key={`${view.pause?.id ?? view.outcome}:${text}`} text={text} testId={testId} pid={view.id} seconds={view.pause?.say?.s} />
    </div>
  );
}

function Strip({ text, testId, pid, seconds }: { text: string; testId: string; pid: string; seconds?: number }) {
  const ruler = useRef<HTMLParagraphElement>(null);
  const [pages, setPages] = useState<Page[]>(() => [{ text, from: 0, shift: 0, lines: 1 }]), [at, setAt] = useState(0);
  useLayoutEffect(() => {
    const el = ruler.current;
    if (!el) return undefined;
    // the layout's own sizes: the correction of the projector does not change them
    const lay = () => {
      const line = parseFloat(getComputedStyle(el).lineHeight);
      const next = pagesOf(text, (part) => { el.textContent = part; return Math.max(1, Math.round(el.offsetHeight / line)); });
      el.textContent = text;
      setPages((was) => (JSON.stringify(was) === JSON.stringify(next) ? was : next));
    };
    lay();
    const ro = new ResizeObserver(lay);
    ro.observe(el);
    return () => ro.disconnect();
  }, [text]);
  // other letters or another width in the middle of a phrase: the page with the same words goes on
  const now = Math.max(0, pages.filter((p) => p.from <= at).length - 1), page = pages[now];
  useEffect(() => {
    if (now >= pages.length - 1) return undefined;
    let left = pageMs(page.text.length, page.lines, page.shift, paceOf(text.length, seconds)), from = 0, id = 0;
    // the menu of the session holds the picture and the voice: the words wait with them
    const go = (held: boolean) => {
      if (held === !id) return;
      window.clearTimeout(id);
      id = 0;
      if (held) left -= performance.now() - from;
      else { from = performance.now(); id = window.setTimeout(() => setAt(pages[now + 1].from), Math.max(0, left)); }
    };
    go(false);
    const off = onHold(pid, go);
    return () => { off(); window.clearTimeout(id); };
  }, [now, page, pages, pid, seconds, text]);
  return (
    <>
      <div className="pf-event" data-testid={`${testId}-event`} data-page={now + 1} data-pages={pages.length} role="status">
        <div className="pf-event-lines"><p style={{ '--page': page.shift } as CSSProperties}>{page.text}</p></div>
      </div>
      <div className="pf-ruler" aria-hidden="true"><p ref={ruler} /></div>
    </>
  );
}
