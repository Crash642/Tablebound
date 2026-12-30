/**
 * §11 board effects: a short mark over the cell where something happened — a red number on damage, a green one
 * on healing, a cross when someone falls. Derived from two consecutive views (no extra server data), so every
 * screen shows only what its own view already shows: a hidden enemy or a closed fog cell never gets a mark.
 * The marks sit in a DOM layer above the canvas (the canvas is not redrawn for them), ignore the pointer and
 * leave when their CSS animation ends; with `prefers-reduced-motion` they do not move, only fade.
 * B5.2: in «The Seventh Spoon» the deed itself is seen first (strikes.ts, strikeDraw.ts): the arrow flies, the blade passes, the
 * herbs go up; the number comes when it arrives, then a short word: a miss, a state that came or went. With reduced
 * motion only the numbers and the words.
 * U3: on a page with the shared dice (rollStage.ts) the views arrive as far as the dice were shown, so a mark appears
 * with its roll; and while a roll stands on the map, the figure that rolls and the one it is aimed at are framed.
 */
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useT } from '../i18n';
import { boardOf, mapIn, type MapPlace } from './boardPlace';
import { reduced } from './rolls';
import { useRollStage, useStageCut } from './rollStage';
import { tellDeeds, type Shown } from './sound/bus';
import { drawStrike, loadStrikes, rehearseStrikes } from './strikeDraw';
import { arrives, deedsOf, lasts, missed, type Strike, type WordKind } from './strikes';
import type { CharView, GameView, LogEntry } from './types';

interface Fx { key: string; x: number; y: number; kind: 'hit' | 'heal' | 'down'; text: string; wait: number }
interface Said { key: string; x: number; y: number; kind: WordKind; text: string; wait: number; line: number }
interface Playing { s: Strike; at: number }
const NONE: LogEntry[] = [];
const PAUSE_MS = 160;          // between two deeds that came together
const newest = (v: GameView, logs: LogEntry[]) => Math.max(0, ...logs.map((e) => e.seq), ...(v.chronicle ?? []).map((e) => e.seq));

function marks(prev: GameView, next: GameView): Fx[] {
  if (!prev.scene || prev.scene.id !== next.scene?.id) return [];
  const seq = next.logs.length ? next.logs[next.logs.length - 1].seq : 0;
  const all = (v: GameView): CharView[] => [...v.heroes, ...v.enemies, ...v.npcs];
  const before = new Map(all(prev).map((c) => [c.id, c]));
  const out: Fx[] = [];
  for (const c of all(next)) {
    const b = before.get(c.id);
    if (!b || c.hidden || c.pos.x == null || c.pos.y == null || c.pos.scene !== next.scene?.id) continue;
    const d = c.hp - b.hp;
    const fell = b.alive && !c.alive;
    if (!d && !fell) continue;
    out.push({ key: `${c.id}@${seq}:${b.hp}>${c.hp}`, x: c.pos.x, y: c.pos.y, kind: fell ? 'down' : d < 0 ? 'hit' : 'heal',
      text: fell ? (d < 0 ? `−${-d} ✕` : '✕') : d > 0 ? `+${d}` : `−${-d}`, wait: 0 });
  }
  return out;
}

/** The same marks in the plane of a calibrated table: the board there is painted off the screen, and its own marks with it. */
export function PlaneFx({ view, logs }: { view: GameView; logs?: LogEntry[] }) {
  const layer = useRef<HTMLDivElement>(null), [at, setAt] = useState<MapPlace | null>(null);
  useLayoutEffect(() => {
    const el = layer.current, board = el && boardOf(el);
    if (!el || !board) return undefined;
    const look = () => setAt((was) => { const now = mapIn(el); return JSON.stringify(now) === JSON.stringify(was) ? was : now; });
    look();
    const size = new ResizeObserver(look), moved = new MutationObserver(look);
    size.observe(el);
    moved.observe(board, { attributes: true, attributeFilter: ['data-z', 'data-ox', 'data-oy'] });
    return () => { size.disconnect(); moved.disconnect(); };
  }, [view.scene?.id]);
  return <div className="board-fx" ref={layer} data-testid="table-plane-fx">{at && <BoardFx view={view} logs={logs} z={1} ox={at.x} oy={at.y} cell={at.cell} />}</div>;
}

/** The deeds that have come since the board was opened, each once, one after another; `told` counts them for the checks. */
function useDeeds(view: GameView, logs: LogEntry[], on: boolean) {
  const cut = useStageCut(logs), t = useT();
  const seen = useRef({ id: view.id, scene: view.scene?.id, top: newest(view, logs), high: 0, done: new Set<number>(), end: 0, last: new Map<string, CharView>() });
  const [live, setLive] = useState<Playing[]>([]), [said, setSaid] = useState<Said[]>([]), waits = useRef<{ x: number; y: number; at: number }[]>([]);
  useLayoutEffect(() => {
    const m = seen.current, high = newest(view, logs);
    const note = () => { for (const c of [...view.heroes, ...view.enemies, ...view.npcs]) if (!c.hidden && c.pos.x != null) m.last.set(c.id, c); else m.last.delete(c.id); };
    // another game, another map or a log that starts over: what is there now has been seen
    if (m.id !== view.id || m.scene !== view.scene?.id || high < m.high) {
      Object.assign(m, { id: view.id, scene: view.scene?.id, top: high, high, end: 0 }); m.done.clear(); m.last.clear(); note();
      setLive([]); setSaid([]);
      return;
    }
    m.high = high;
    if (!on) return;
    note();
    const now = performance.now(), play: Playing[] = [], words: Said[] = [], heard: Shown[] = [];
    const deeds = deedsOf(view, logs, m.top, cut, m.last), old = missed(deeds, m.done);
    for (const d of deeds) {
      if (!old.has(d.seq) && !m.done.has(-d.seq) && !d.strikes.length && !d.words.length) heard.push({ deed: d, at: now, arrive: 0 });
      if (old.has(d.seq) || (!d.strikes.length && !d.words.length)) { m.done.add(d.seq).add(-d.seq); for (const w of d.words) m.done.add(-w.seq); continue; }
      const fresh = d.strikes.filter((s) => !m.done.has(s.seq)), strikes = m.done.has(d.seq) ? [] : fresh;
      const at = strikes.length ? Math.max(now, m.end + PAUSE_MS) : Math.max(now, m.end - 400);
      for (const s of strikes) play.push({ s, at });
      const arrive = strikes.length ? Math.max(...strikes.map(arrives)) : 0;
      if (strikes.length) { m.end = at + Math.max(...strikes.map(lasts)); waits.current = [...waits.current.filter((w) => w.at > now), ...strikes.map((s) => ({ ...s.to, at: at + arrives(s) }))]; }
      const lines = new Map<string, number>();
      for (const w of d.words) {
        const key = `${w.seq}:${w.kind}`;
        if (m.done.has(-w.seq)) continue;
        m.done.add(-w.seq);
        const cell = `${w.at.x},${w.at.y}`, line = lines.get(cell) ?? 0, name = w.name ?? (w.effect ? view.names?.[w.effect]?.name : undefined);
        lines.set(cell, line + 1);
        words.push({ key, x: w.at.x, y: w.at.y, kind: w.kind, line, wait: (reduced() ? 0 : at - now + arrive) + (w.kind === 'miss' ? 0 : 160),
          text: w.kind === 'miss' ? t('strike.miss') : w.kind === 'held' ? t('strike.held') : w.kind === 'gone' ? (name ? t('strike.gone', { name }) : t('strike.gone_any')) : name ?? t(w.kind === 'good' ? 'strike.good' : 'strike.ill') });
      }
      if (!m.done.has(d.seq)) heard.push({ deed: d, at: reduced() ? now : at, arrive: reduced() ? 0 : arrive });
      m.done.add(d.seq).add(-d.seq);
    }
    tellDeeds(heard);           // B5.4: what is seen is heard, and nothing else
    if (play.length && !reduced()) setLive((l) => [...l, ...play].slice(-16));
    if (words.length) setSaid((l) => [...l, ...words].slice(-12));
  }, [view, logs, cut, on, t]);
  return { live, said, waits, over: (p: Playing[]) => setLive((l) => l.filter((x) => !p.includes(x))), quiet: (key: string) => setSaid((l) => l.filter((x) => x.key !== key)) };
}

/** The canvas of the strikes over the map: only while there is one, not faster than the eye needs. */
function StrikeCanvas({ live, over, z, ox, oy, cell }: { live: Playing[]; over: (p: Playing[]) => void; z: number; ox: number; oy: number; cell: number }) {
  const ref = useRef<HTMLCanvasElement>(null), at = useRef({ size: cell * z, ox, oy, live, over });
  useLayoutEffect(() => { at.current = { size: cell * z, ox, oy, live, over }; });
  useEffect(() => {
    const c = ref.current!, g = c.getContext('2d')!;
    let id = 0, last = -99;
    const step = () => {
      id = requestAnimationFrame(step);
      const now = performance.now(), a = at.current, px = Math.min(1.5, window.devicePixelRatio || 1), w = Math.round(c.clientWidth * px), h = Math.round(c.clientHeight * px);
      if (now - last < 14) return;
      last = now;
      if (c.width !== w || c.height !== h) { c.width = w; c.height = h; }
      g.setTransform(1, 0, 0, 1, 0, 0);
      g.clearRect(0, 0, w, h);
      g.setTransform(a.size * px, 0, 0, a.size * px, (a.ox + a.size / 2) * px, (a.oy + a.size / 2) * px);
      const done = a.live.filter((p) => !drawStrike(g, p.s, now - p.at, a.size));
      if (done.length) a.over(done);
    };
    step();
    return () => cancelAnimationFrame(id);
  }, []);
  const first = live[0]?.s;
  return <canvas ref={ref} className="board-fx-strikes" data-testid="board-strikes" data-way={first?.way} data-hit={first?.hit ? '1' : '0'} data-seq={first?.seq} />;
}

export function BoardFx({ view, logs = NONE, z, ox, oy, cell }: { view: GameView; logs?: LogEntry[]; z: number; ox: number; oy: number; cell: number }) {
  const spoon = !!view.scene?.map?.startsWith('sp.');
  const { live, said, waits, over, quiet } = useDeeds(view, logs, spoon);
  const fight = spoon && (view.combat || view.enemies.length > 0);
  useEffect(() => { if (fight || live.length) void loadStrikes(); }, [fight, live.length]);
  const px = useRef(cell * z);
  px.current = cell * z * Math.min(1.5, (typeof window !== 'undefined' && window.devicePixelRatio) || 1);
  useEffect(() => { if (spoon && !reduced()) void rehearseStrikes(px.current); }, [spoon]);
  const prev = useRef(view);
  const [fx, setFx] = useState<Fx[]>([]);
  // after the deeds of the same answer (useDeeds stands above): the number comes when its strike arrives
  useLayoutEffect(() => {
    const was = prev.current;
    if (view === was) return;
    prev.current = view;
    const now = performance.now();
    const add = marks(was, view).map((m) => ({ ...m, wait: reduced() ? 0 : Math.max(0, (waits.current.find((w) => w.x === m.x && w.y === m.y && w.at > now)?.at ?? now) - now) }));
    if (add.length) setFx((f) => [...f.filter((e) => !add.some((a) => a.key === e.key)), ...add].slice(-12));
  }, [view, waits]);
  const roll = useRollStage().slots.at(-1);
  const at = (id: string | null | undefined) => (id ? [...view.heroes, ...view.enemies, ...view.npcs].find((c) => c.id === id && !c.hidden && c.pos.x != null && c.pos.y != null && c.pos.scene === view.scene?.id) : undefined);
  const who = at(roll?.actor), whom = at(roll?.target);
  if (!fx.length && !who && !whom && !live.length && !said.length) return null;
  const size = cell * z;
  const frame = (c: CharView, target: boolean) => (
    <span className={`board-fx-who ${target ? 'is-target' : c.side === 'enemy' ? 'is-enemy' : 'is-hero'}`} data-who={c.id}
      style={{ left: ox + (c.pos.x! + 0.5) * size, top: oy + (c.pos.y! + 0.5) * size, width: size * 1.12, height: size * 1.12 }} />
  );
  return (
    <div className="board-fx" aria-hidden="true" data-testid="board-fx">
      {who && frame(who, false)}
      {whom && whom !== who && frame(whom, true)}
      {live.length > 0 && <StrikeCanvas live={live} over={over} z={z} ox={ox} oy={oy} cell={cell} />}
      {fx.map((e) => (
        <span key={e.key} className={`board-fx-mark is-${e.kind}`} data-kind={e.kind}
          style={{ left: ox + (e.x + 0.5) * size, top: oy + (e.y + 0.5) * size, fontSize: Math.max(14, Math.min(34, size * 0.42)), animationDelay: `${Math.round(e.wait)}ms` }}
          onAnimationEnd={() => setFx((f) => f.filter((x) => x.key !== e.key))}>{e.text}</span>
      ))}
      {said.map((e) => {
        const f = Math.max(12, Math.min(26, size * 0.21));
        return (
          <span key={e.key} className={`board-fx-word is-${e.kind}`} data-kind={e.kind} data-testid="board-word"
            style={{ left: ox + (e.x + 0.5) * size, top: oy + (e.y + 1) * size + e.line * f * 1.5, fontSize: f, animationDelay: `${Math.round(e.wait)}ms` }}
            onAnimationEnd={() => quiet(e.key)}>{e.text}</span>
        );
      })}
    </div>
  );
}
