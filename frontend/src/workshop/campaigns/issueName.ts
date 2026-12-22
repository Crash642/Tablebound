/** What an issue of the check is about, by its human name: the texts carry codes («t3», «world_object.obval_soli.vzb4»). */
import type { Campaign, Issue, MapDef, Scene } from '../../api/types';

export function issueName(c: Campaign, i: Issue, cardName: (id: string) => string | undefined, mapOf: (s: Scene) => MapDef | undefined): string | null {
  const ref = i.ref;
  if (!ref) return null;
  const scenes = c.scenes ?? [];
  const sceneName = (id: string) => scenes.find((s) => s.id === id)?.name || id;
  const tr = (c.transitions ?? []).find((x) => x.id === ref);
  if (tr) return `${sceneName(tr.from_scene)} → ${sceneName(tr.to_scene)}`;
  for (const s of i.scene ? scenes.filter((x) => x.id === i.scene) : scenes) {
    const placed = [...(s.placements ?? []), ...(mapOf(s)?.objects ?? [])].find((p) => p.id === ref);
    if (placed) return cardName(placed.ref) ?? null;
    const point = (s.narrative ?? []).find((n) => n.id === ref);
    if (point) return point.name || null;
    if (s.id === ref) return s.name || null;
  }
  return cardName(ref) ?? null;
}

/** The text with the code replaced by the name; `rest`: a name the text had no place for (shown beside it). */
export function named(text: string, ref: string | null | undefined, name: string | null): { text: string; rest: string | null } {
  if (!ref || !name) return { text, rest: null };
  const code = new RegExp(`(?<![\\w.])'?${ref.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}'?(?!\\w|\\.\\w)`, 'g');
  const out = text.replace(code, () => `«${name}»`);
  return { text: out, rest: out === text && !text.includes(name) ? name : null };
}
