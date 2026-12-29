/** B5: the open look of a map in the words of the pictures: which of its people and things this screen shows, and where. */
import type { SceneFigure, SceneState } from '../api';

export const shortId = (id: string): string => id.slice(id.lastIndexOf('.') + 1);

export class Look {
  readonly s: SceneState;
  private readonly people = new Map<string, SceneFigure>();
  private readonly looks: ReadonlySet<string>;
  constructor(s: SceneState) {
    this.s = s;
    this.looks = new Set(s.scene.look);
    for (const n of s.npcs) if (n.alive && this.seen(n.x, n.y)) this.people.set(shortId(n.id), n);
  }
  seen(x: number, y: number): boolean {
    const e = this.s.explored;
    return !e.length || e[y]?.[x] === '1';
  }
  has(id: string): boolean { return this.people.has(id); }
  get(id: string): SceneFigure | undefined { return this.people.get(id); }
  ids(): Iterable<string> { return this.people.keys(); }
  on(look: string): boolean { return this.looks.has(look); }
  /** ids of the scene's own figures behind the short names */
  full(names: Iterable<string>): string[] {
    const out: string[] = [];
    for (const k of names) { const n = this.people.get(k); if (n) out.push(n.id); }
    return out;
  }
}
