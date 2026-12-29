/**
 * Where the map lies under a layer of the page that is as large as the board (the words, the dice, the marks of a roll).
 * On the ordinary screens the layer covers the board itself. On a calibrated table it lies in the plane of the table
 * (`.g-table-plane` of CalibratedTable.tsx) while the board is painted off the screen: both boxes are the same rectangle of the
 * table, so the place is read before any correction, and the plane straightens and turns the layer once, with the board.
 */
import type { CharView, GameView } from './types';

export interface MapPlace { cell: number; x: number; y: number }
export interface FigureBox { id: string; alive: boolean; x: number; y: number; w: number; h: number }

export function boardOf(layer: HTMLElement): HTMLElement | null {
  return (layer.closest<HTMLElement>('.g-table-plane') ?? layer).parentElement?.querySelector<HTMLElement>('.board[data-z]') ?? null;
}

/** The side of a cell and the corner of the map in the layer's own px; null = there is no map under it. */
export function mapIn(layer: HTMLElement): MapPlace | null {
  const board = boardOf(layer);
  if (!board) return null;
  const cell = Number(board.dataset.z) * 48, x = Number(board.dataset.ox), y = Number(board.dataset.oy);
  if (layer.closest('.g-table-plane')) {
    const k = board.clientWidth ? layer.clientWidth / board.clientWidth : 1;
    return { cell: cell * k, x: x * k, y: y * k };
  }
  const a = layer.getBoundingClientRect(), b = board.getBoundingClientRect();
  return b.right <= a.left || b.left >= a.right ? null : { cell, x: x + b.left - a.left, y: y + b.top - a.top };
}

/** Everyone this screen shows on the map, real figures on the table too, each as the box of its cell. */
export function figuresIn(view: GameView, at: MapPlace): FigureBox[] {
  return [...view.heroes, ...view.enemies, ...view.npcs]
    .filter((c: CharView) => !c.hidden && c.pos.x != null && c.pos.y != null && c.pos.scene === view.scene?.id)
    .map((c) => ({ id: c.id, alive: c.alive, x: at.x + c.pos.x! * at.cell, y: at.y + c.pos.y! * at.cell, w: at.cell, h: at.cell }));
}
