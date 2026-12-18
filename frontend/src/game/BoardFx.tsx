/**
 * §11 board effects: a short mark over the cell where something happened — a red number on damage, a green one
 * on healing, a cross when someone falls. Derived from two consecutive views (no extra server data), so every
 * screen shows only what its own view already shows: a hidden enemy or a closed fog cell never gets a mark.
 * The marks sit in a DOM layer above the canvas (the canvas is not redrawn for them), ignore the pointer and
 * leave when their CSS animation ends; with `prefers-reduced-motion` they do not move, only fade.
 */
import { useState } from 'react';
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
    out.push({ key: `${c.id}@${seq}`, x: c.pos.x, y: c.pos.y, kind: fell ? 'down' : d < 0 ? 'hit' : 'heal',
      text: fell ? (d < 0 ? `−${-d} ✕` : '✕') : d > 0 ? `+${d}` : `−${-d}` });
  }
  return out;
}

export function BoardFx({ view, z, ox, oy, cell }: { view: GameView; z: number; ox: number; oy: number; cell: number }) {
  const [prev, setPrev] = useState<GameView>(view);
  const [fx, setFx] = useState<Fx[]>([]);
  if (view !== prev) {                       // the React pattern for "compare with the previous render"
    setPrev(view);
    const add = marks(prev, view);
    if (add.length) setFx((f) => [...f.filter((e) => !add.some((a) => a.key === e.key)), ...add].slice(-12));
  }
  if (!fx.length) return null;
  const size = cell * z;
  return (
    <div className="board-fx" aria-hidden="true" data-testid="board-fx">
      {fx.map((e) => (
        <span key={e.key} className={`board-fx-mark is-${e.kind}`} data-kind={e.kind}
          style={{ left: ox + (e.x + 0.5) * size, top: oy + (e.y + 0.5) * size, fontSize: Math.max(14, Math.min(34, size * 0.42)) }}
          onAnimationEnd={() => setFx((f) => f.filter((x) => x.key !== e.key))}>{e.text}</span>
      ))}
    </div>
  );
}
