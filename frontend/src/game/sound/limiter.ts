/**
 * B5.4: the last thing before the loudspeaker. It is `AHEAD` samples late, looks as far ahead and lets nothing over the ceiling, the peaks between the
 * samples included (each quarter of a sample is looked at). What is below the ceiling passes unchanged. The same node hands over what it
 * has put out while somebody records (the checks and the review; nothing is kept otherwise).
 */
export const AHEAD = 72, TAPS = 16, LOOK = AHEAD + 1 - TAPS / 2;

/** The body of the limiter, one sample after another: the worklet runs this very text, the tests run the function. */
export function limiterCore(ceiling: number, rate: number, ahead: number, taps: number) {
  const phases: number[][] = [1, 2, 3].map((p) => {
    const c = Array.from({ length: taps }, (_, i) => { const x = i - taps / 2 + 1 - p / 4, w = .5 + .5 * Math.cos((2 * Math.PI * x) / taps); return (x ? Math.sin(Math.PI * x) / (Math.PI * x) : 1) * w; });
    const sum = c.reduce((a, b) => a + b, 0);
    return c.map((v) => v / sum);
  });
  const half = taps / 2, late = ahead + half, line = new Float32Array(late + taps), want = new Float32Array(ahead).fill(1), box = new Float32Array(ahead).fill(1);
  const back = Math.exp(-1 / (rate * .09));
  let at = 0, k = 0, sum = ahead, held = 1, least = 1;
  return (x: number): number => {
    line[at] = x;
    const n = line.length, get = (d: number) => line[(at - d + n) % n];
    // the point `half` samples ago and the three between it and the next one
    let peak = Math.abs(get(half));
    for (const c of phases) { let v = 0; for (let i = 0; i < taps; i++) v += c[i] * get(taps - 1 - i); peak = Math.max(peak, Math.abs(v)); }
    want[k] = peak > ceiling ? ceiling / peak : 1;
    // the least gain anything on its way needs; it is let go slowly and taken smoothly
    least = 1;
    for (let i = 0; i < ahead; i++) if (want[i] < least) least = want[i];
    held = least < held ? least : 1 - (1 - held) * back < least ? 1 - (1 - held) * back : least;
    sum += held - box[k];
    box[k] = held;
    k = (k + 1) % ahead;
    const y = get(late - 1) * Math.min(1, sum / ahead);
    at = (at + 1) % n;
    return y > ceiling ? ceiling : y < -ceiling ? -ceiling : y;
  };
}

/** What is promised, and what is held to: a peak between two samples is found a little low. */
export const CEILING_DB = -1.5, HELD_DB = -1.65;
export const limiterSource = (): string => `
const core = ${limiterCore.toString()};
registerProcessor('tb-limiter', class extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = core(${10 ** (HELD_DB / 20)}, sampleRate, ${LOOK}, ${TAPS});
    this.on = false; this.buf = null; this.n = 0;
    this.port.onmessage = ({ data }) => { if (data === 'start') { this.on = true; this.n = 0; } else if (data === 'stop') { this.flush(); this.on = false; this.port.postMessage({ end: true }); } };
  }
  flush() { if (this.buf && this.n) this.port.postMessage({ from: this.from, pcm: this.buf.slice(0, this.n) }); this.n = 0; }
  process(inputs, outputs) {
    const x = inputs[0][0], y = outputs[0][0];
    if (!y) return true;
    for (let i = 0; i < y.length; i++) y[i] = this.step(x ? x[i] : 0);
    if (this.on) {
      if (!this.buf) this.buf = new Float32Array(6144);
      if (!this.n) this.from = currentFrame;
      this.buf.set(y, this.n); this.n += y.length;
      if (this.n + 128 > this.buf.length) this.flush();
    }
    return true;
  }
});`;
