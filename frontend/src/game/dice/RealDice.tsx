/**
 * B5.1: the pair of real dice on the card of an open roll, in place of the drawn ones. The same roll, the same 600 ms, the same
 * server faces: this only draws them. They fly in over the card and come to rest in its row; a roll without motion (real dice of
 * the players, reduced motion) shows the last moment at once. When the pictures cannot be drawn the card is told and goes on
 * with the drawn dice.
 */
import { useLayoutEffect, useRef } from 'react';
import { CELL, lay, momentOf, type DiceLook } from './cast';
import { unpack, type Cells } from './sheets';
import './dice.css';

/** What the sheet shows around the middle of the pair, in cells (left and right, above, below): dice.css has the same numbers. */
const WIDE = 1.62, ABOVE = 1.66, BELOW = .66;
/** A landed pair whose last picture has not come after this long is not coming. */
const PATIENCE = 400;

function shade(c: CanvasRenderingContext2D, x: number, y: number, r: number, z: number, color: string): void {
  const q = c.createRadialGradient(x, y, 0, x, y, r);
  for (const [u, w] of [[0, 1], [.24, .58], [.61, .15], [1, 0]]) q.addColorStop(u, `rgba(${color},${Math.min(1, Math.max(0, z * w))})`);
  c.fillStyle = q;
  c.fillRect(x - r, y - r, r * 2, r * 2);
}

function draw(cv: HTMLCanvasElement, look: DiceLook, faces: readonly number[], moment: number, cells: Cells): boolean {
  const c = cv.getContext('2d');
  if (!c) return false;
  // as many points as are seen, never more than the pictures have
  const size = Math.max(1, Math.min(CELL, Math.round((cv.clientWidth / (2 * WIDE)) * (window.devicePixelRatio || 1))));
  const w = Math.round(size * 2 * WIDE), h = Math.round(size * (ABOVE + BELOW));
  if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
  c.setTransform(1, 0, 0, 1, 0, 0);
  c.clearRect(0, 0, w, h);
  c.setTransform(size, 0, 0, size, w / 2, size * ABOVE);
  c.imageSmoothingQuality = 'high';
  faces.forEach((f, side) => {
    const d = lay(look, side as 0 | 1, f, moment);
    c.save();
    c.translate(d.x - .02, d.floor);
    c.scale(1, .54);
    shade(c, 0, 0, .58 + .19 * d.bounce, 1.29 - .52 * d.bounce, '0,0,5');
    if (d.bounce < .3) shade(c, 0, 0, .49, 1.48 * (1 - 3 * d.bounce), '0,4,6');
    c.restore();
    c.drawImage(cells[side], d.x - .5, d.y - .5, 1, 1);
  });
  return true;
}

export function RealDice({ look, faces, from, landed, still = false, onFail }: {
  look: DiceLook; faces: number[]; from: number; landed: boolean; onFail: () => void;
  /** beside the map (rolls.tsx): only the lying pair, made ready while it still flies there and told when it has landed */
  still?: boolean }) {
  const sheet = useRef<HTMLCanvasElement>(null);
  const now = useRef({ from, landed: landed || still, draw: () => {} });
  now.current.from = from;
  now.current.landed = landed || still;
  const key = faces.join();
  useLayoutEffect(() => {
    const cv = sheet.current, pair = key.split(',').map(Number);
    if (!cv) return;
    let raf = 0, late = 0, over = false, shown = -1, size = 0;
    const fail = () => {
      if (over) return;
      over = true;
      onFail();
    };
    const step = () => {
      window.cancelAnimationFrame(raf);
      if (over) return;
      if (got.failed) return fail();
      const { landed: done, from: start } = now.current, want = momentOf(performance.now() - start, done);
      let m = want;
      while (m > 0 && !got.cells[m] && !done) m--;                 // the newest one that is already unpacked
      const cells = got.cells[m];
      if (cells && (m !== shown || cv.clientWidth !== size)) {
        shown = m;
        size = cv.clientWidth;
        if (!draw(cv, look, pair, m, cells)) return fail();
        cv.dataset.moment = String(m);
      }
      if (!done) raf = window.requestAnimationFrame(step);
      else if (!cells && !late) late = window.setTimeout(() => { if (!got.cells[want]) fail(); }, PATIENCE);
    };
    const got = unpack(look, pair, now.current.landed, () => step());
    now.current.draw = step;
    step();
    const seen = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => step());
    seen?.observe(cv);
    return () => {
      over = true;
      window.cancelAnimationFrame(raf);
      window.clearTimeout(late);
      seen?.disconnect();
      got.close();
    };
    // `onFail` only tells the card once; the pair is the same as long as the roll is
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [look, key]);
  useLayoutEffect(() => now.current.draw(), [landed]);
  return (
    <span className="real-dice" data-look={look}>
      <canvas ref={sheet} aria-hidden="true" />
      {faces.map((f, i) => <span key={i} className="die die-real" role="img" aria-label={landed ? String(f) : '?'} />)}
    </span>
  );
}
