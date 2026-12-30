/**
 * B5.1: how often a moving picture is laid. As often as the screen can show is too often for a weak card: its queue fills, a few
 * frames come at once and then none for 60 ms. An even pace it can keep looks smoother than that. The page finds out by itself:
 * by the price of a large scene when it opens, and by the gaps while something moves.
 */
const FULL = 60, EVEN = 34.6;                 // 34.6: every second frame of 60 Hz, every third of 75…90, every fifth of 144…180
const SLOW_MS = 4.5, GAP_MS = 27, LAST = 14, MANY = 4;
let fps = FULL, before = 0, late: boolean[] = [];

export const pace = {
  get fps(): number { return fps; },
  /** ms between two frames of the whole board; 0 = the card keeps up with whatever comes */
  get least(): number { return fps === FULL ? 0 : 1000 / fps; },
  /** what one frame of a large scene has cost, ms */
  price(ms: number): void { if (ms > SLOW_MS) fps = EVEN; },
  /** something begins to move after a rest: its frames are counted from here */
  begin(now: number): void { before = now; },
  /** a frame of something that moves has come */
  seen(now: number): void {
    const gap = now - before;
    before = now;
    if (fps !== FULL || gap <= 0 || gap > 250) { if (gap > 250) late = []; return; }
    late = [...late, gap > GAP_MS].slice(-LAST);
    if (late.filter(Boolean).length >= MANY) fps = EVEN;
  },
  /** for the checks */
  reset(): void { fps = FULL; before = 0; late = []; },
};
