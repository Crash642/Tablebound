/**
 * B5.4: a real pause. While the menu of the session is open on this computer the pictures and the sound stand still together, in every
 * window of the game, and go on from the same moment. The server hears nothing of it: nobody's turn waits for it.
 */
type Fn = (on: boolean) => void;
interface Word { pid: string; on: boolean }
/** The window with the menu says so again and again; one that has been closed says nothing any more, and the others go on. */
const EVERY = 1000, GONE = 3200;

const ears = new Map<string, Set<Fn>>(), mine = new Map<string, number>(), far = new Map<string, number>();
let line: BroadcastChannel | null = null;
const held = (pid: string) => mine.has(pid) || far.has(pid);
const tell = (pid: string, was: boolean) => { const on = held(pid); if (on !== was) for (const f of ears.get(pid) ?? []) f(on); };

function open(): BroadcastChannel | null {
  if (line || typeof BroadcastChannel === 'undefined') return line;
  line = new BroadcastChannel('tb-b54-hold');
  line.onmessage = ({ data }: MessageEvent<Word>) => {
    if (!data?.pid) return;
    const was = held(data.pid);
    clearTimeout(far.get(data.pid));
    far.delete(data.pid);
    if (data.on) far.set(data.pid, setTimeout(() => { const b = held(data.pid); far.delete(data.pid); tell(data.pid, b); }, GONE) as unknown as number);
    tell(data.pid, was);
  };
  return line;
}

/** Holds the game of this name until the answer is called. */
export function hold(pid: string): () => void {
  const was = held(pid), say = (on: boolean) => open()?.postMessage({ pid, on } satisfies Word);
  if (!mine.has(pid)) mine.set(pid, setInterval(() => say(true), EVERY) as unknown as number);
  say(true);
  tell(pid, was);
  return () => {
    const b = held(pid);
    clearInterval(mine.get(pid));
    mine.delete(pid);
    say(false);
    tell(pid, b);
  };
}
/** `fn` hears of every change, and at once if the game is held now. */
export function onHold(pid: string, fn: Fn): () => void {
  open();
  const set = ears.get(pid) ?? new Set<Fn>();
  ears.set(pid, set.add(fn));
  if (held(pid)) fn(true);
  return () => { set.delete(fn); };
}
