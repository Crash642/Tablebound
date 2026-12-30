/**
 * B5: the screens of one computer (the game on the monitor, the table on the projector) begin a story together. The window
 * that begins first says when, by the clock they share; one that comes a little later takes that moment for its own and
 * enters the picture where the other already is. Only names of tellings and moments go this way, and only between windows of
 * this browser with the same address.
 */
export interface Peers {
  /** another window is there, or has been */
  readonly near: boolean;
  /** `at`: the moment by the clock of this page */
  tell(name: string, at: number): void;
  hear(fn: (name: string, at: number) => void): void;
  /** B5.3: this window lays a frame of its board at this moment: the other one, on the same card, takes its own in between */
  beat(at: number): void;
  beats(fn: (at: number) => void): void;
  close(): void;
}

type Word = { from: string; hello?: boolean; here?: boolean; name?: string; at?: number; beat?: number };

export function openPeers(): Peers | null {
  if (typeof BroadcastChannel === 'undefined') return null;
  const line = new BroadcastChannel('tb-b5-start'), me = Math.random().toString(36).slice(2), zero = performance.timeOrigin;
  let near = false, fn: ((name: string, at: number) => void) | null = null, on: ((at: number) => void) | null = null;
  const say = (w: Omit<Word, 'from'>) => line.postMessage({ from: me, ...w } satisfies Word);
  line.onmessage = ({ data }: MessageEvent<Word>) => {
    if (!data || data.from === me) return;
    near = true;
    if (data.hello) say({ here: true });
    if (data.name && typeof data.at === 'number') fn?.(data.name, data.at - zero);
    if (typeof data.beat === 'number') on?.(data.beat - zero);
  };
  say({ hello: true });
  return {
    get near() { return near; },
    tell: (name, at) => say({ name, at: at + zero }),
    hear: (f) => { fn = f; },
    beat: (at) => { if (near) say({ beat: at + zero }); },
    beats: (f) => { on = f; },
    close: () => { fn = on = null; line.close(); },
  };
}
