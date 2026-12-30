/** B5.4: the arithmetic of the mixer. Pure. */
export const db = (x: number): number => 10 ** (x / 20);

/** FNV-1a, 32 bits, over UTF-8. */
export function fnv1a32(s: string): number {
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(s)) h = Math.imul(h ^ b, 0x01000193) >>> 0;
  return h;
}

/** Which recording of several: said by the event itself, so a packet that comes twice finds the same one, never the one that
 * sounded last under this key. No dice of the game are touched. */
export class Takes {
  private readonly last = new Map<string, number>();
  private readonly of = new Map<string, number>();
  pick(event: string, key: string, n: number): number {
    if (n < 2) return 0;
    const name = `${event}|${key}`, had = this.of.get(name);
    if (had !== undefined) return had;
    let i = fnv1a32(name) % n;
    if (this.last.get(key) === i) i = (i + 1) % n;
    this.last.set(key, i);
    this.of.set(name, i);
    if (this.of.size > 600) this.of.delete(this.of.keys().next().value!);
    return i;
  }
}

/** The middle one: a clock that is read a few times is steadier than one that is read once. */
export function median(x: readonly number[]): number {
  const s = [...x].sort((a, b) => a - b), m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

/** A mono recording as a WAV file (PCM16): the checks listen to what the game itself has put out. */
export function wavOf(pcm: Float32Array, rate: number): Uint8Array {
  const out = new Uint8Array(44 + pcm.length * 2), v = new DataView(out.buffer);
  const word = (at: number, s: string) => [...s].forEach((c, i) => v.setUint8(at + i, c.charCodeAt(0)));
  word(0, 'RIFF'); v.setUint32(4, 36 + pcm.length * 2, true); word(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); word(36, 'data'); v.setUint32(40, pcm.length * 2, true);
  for (let i = 0; i < pcm.length; i++) v.setInt16(44 + i * 2, Math.round(Math.max(-1, Math.min(1, pcm[i])) * 32767), true);
  return out;
}
