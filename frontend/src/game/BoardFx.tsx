/**
 * §11 board effects: a short mark over the cell where something happened — a red number on damage, a green one
 * on healing, a cross when someone falls. Derived from two consecutive views (no extra server data), so every
 * screen shows only what its own view already shows: a hidden enemy or a closed fog cell never gets a mark.
 * The marks sit in a DOM layer above the canvas (the canvas is not redrawn for them), ignore the pointer and
 * leave when their CSS animation ends; with `prefers-reduced-motion` they do not move, only fade.
 * U3: on a page with the shared dice (rollStage.ts) the views arrive as far as the dice were shown, so a mark appears
 * with its roll; and while a roll stands on the map, the figure that rolls and the one it is aimed at are framed.
 */
import { useLayoutEffect, useRef, useState } from 'react';
import { boardOf, mapIn, type MapPlace } from './boardPlace';
import { useRollStage } from './rollStage';
import type { CharView, GameView } from './types';

interface Fx { key: string; x: number; y: number; kind: 'hit' | 'heal' | 'down'; text: string }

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
      text: fell ? (d < 0 ? `−${-d} ✕` : '✕') : d > 0 ? `+${d}` : `−${-d}` });
  }
  return out;
}

/** The same marks in the plane of a calibrated table: the board there is painted off the screen, and its own marks with it. */
export function PlaneFx({ view }: { view: GameView }) {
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
  return <div className="board-fx" ref={layer} data-testid="table-plane-fx">{at && <BoardFx view={view} z={1} ox={at.x} oy={at.y} cell={at.cell} />}</div>;
}

export function BoardFx({ view, z, ox, oy, cell }: { view: GameView; z: number; ox: number; oy: number; cell: number }) {
  const [prev, setPrev] = useState<GameView>(view);
  const [fx, setFx] = useState<Fx[]>([]);
  if (view !== prev) {                       // the React pattern for "compare with the previous render"
    setPrev(view);
    const add = marks(prev, view);
    if (add.length) setFx((f) => [...f.filter((e) => !add.some((a) => a.key === e.key)), ...add].slice(-12));
  }
  const roll = useRollStage().slots.at(-1);
  const at = (id: string | null | undefined) => (id ? [...view.heroes, ...view.enemies, ...view.npcs].find((c) => c.id === id && !c.hidden && c.pos.x != null && c.pos.y != null && c.pos.scene === view.scene?.id) : undefined);
  const who = at(roll?.actor), whom = at(roll?.target);
  if (!fx.length && !who && !whom) return null;
  const size = cell * z;
  const frame = (c: CharView, target: boolean) => (
    <span className={`board-fx-who ${target ? 'is-target' : c.side === 'enemy' ? 'is-enemy' : 'is-hero'}`} data-who={c.id}
      style={{ left: ox + (c.pos.x! + 0.5) * size, top: oy + (c.pos.y! + 0.5) * size, width: size * 1.12, height: size * 1.12 }} />
  );
  return (
    <div className="board-fx" aria-hidden="true" data-testid="board-fx">
      {who && frame(who, false)}
      {whom && whom !== who && frame(whom, true)}
      {fx.map((e) => (
        <span key={e.key} className={`board-fx-mark is-${e.kind}`} data-kind={e.kind}
          style={{ left: ox + (e.x + 0.5) * size, top: oy + (e.y + 0.5) * size, fontSize: Math.max(14, Math.min(34, size * 0.42)) }}
          onAnimationEnd={() => setFx((f) => f.filter((x) => x.key !== e.key))}>{e.text}</span>
      ))}
    </div>
  );
}
