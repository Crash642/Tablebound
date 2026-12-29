/** B5: a figure of a scene may be drawn beside the cell the rules know it in. Who presses the figure means the figure. */
export interface Spot {
  id: string;
  /** the cell of the rules */
  cell: readonly [number, number];
  /** what is drawn, in cells: left, top, right, bottom */
  box: readonly [number, number, number, number];
}

/** The cell a press at the point (x, y), in cells, is about. A cell with a figure, a thing or a way out of its own stays what it is. */
export function aimed(spots: readonly Spot[] | undefined, x: number, y: number, own: (cx: number, cy: number) => boolean): { x: number; y: number } {
  const cx = Math.floor(x), cy = Math.floor(y);
  if (spots?.length && !own(cx, cy)) for (const { cell, box: [l, t, r, b] } of spots) if (x >= l && x <= r && y >= t && y <= b) return { x: cell[0], y: cell[1] };
  return { x: cx, y: cy };
}
/** The ways out whose cell a drawn figure stands in: their sign keeps to the corners. */
export const crowded = (spots: readonly Spot[] | undefined, cx: number, cy: number): boolean =>
  !!spots?.some(({ box: [l, t, r, b] }) => l < cx + .75 && r > cx + .1 && t < cy + .85 && b > cy + .1);
