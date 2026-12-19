/**
 * Pure campaign-draft operations of the Workshop campaign workspace (no React): attaching a library map as a
 * scene (its optional story points are COPIED into the scene, texts into the campaign texts), story points of a
 * scene instance, placements and bindings. The library map and every scene stay independent after the copy.
 */
import type { Campaign, Cell, MapDef, NarrativePoint, Placement, Scene, Trigger } from '../../api/types';
import { localId } from '../ids';

/** The free-form campaign story («Подробный сюжет») is kept as a campaign text under this key. */
export const STORY_TEXT = 'campaign.story';

/** A text id (`^[a-z0-9_.-]{1,96}$`) for a story point of a scene, unique among `taken`. */
export function textIdFor(sceneId: string, pointId: string, taken: Iterable<string>): string {
  const used = new Set(taken);
  const base = `${sceneId}.${pointId}`.toLowerCase().replace(/[^a-z0-9_.-]/g, '_').slice(0, 90);
  if (!used.has(base)) return base;
  for (let i = 2; ; i++) if (!used.has(`${base}_${i}`)) return `${base}_${i}`;
}

/** Every id that is taken inside one scene (points, regions and objects of its map, its own placements/points/triggers). */
export function sceneIds(s: Scene, map?: MapDef): string[] {
  return [
    ...(map?.points ?? []).map((p) => p.id), ...(map?.regions ?? []).map((r) => r.id), ...(map?.objects ?? []).map((o) => o.id),
    ...(s.placements ?? []).map((p) => p.id), ...(s.narrative ?? []).map((n) => n.id), ...(s.triggers ?? []).map((x) => x.id),
  ];
}

/**
 * The library map's optional story points as narrative points of a new scene: same name / area / who / n / repeat /
 * audio, a NEW text id per point and its text for the campaign texts. Nothing is shared with the map afterwards.
 */
export function scenePointsFromMap(map: MapDef, sceneId: string, takenTextIds: Iterable<string>): { narrative: NarrativePoint[]; texts: Record<string, string> } {
  const taken = new Set(takenTextIds);
  const ids: string[] = [];
  const narrative: NarrativePoint[] = [];
  const texts: Record<string, string> = {};
  for (const sp of map.story_points ?? []) {
    const id = ids.includes(sp.id) ? localId('point', ids) : sp.id;
    ids.push(id);
    const textId = textIdFor(sceneId, id, taken);
    taken.add(textId);
    texts[textId] = sp.text ?? '';
    narrative.push({
      id, name: sp.name ?? '', area: (sp.area ?? []).map((r) => ({ ...r })), who: sp.who ?? 'any', n: sp.n ?? 1,
      repeat: !!sp.repeat, audio: sp.audio ?? null, text_id: textId,
    });
  }
  return { narrative, texts };
}

/** Attach the map (at its current version) as a new scene; the first scene becomes the start at the map's entry. */
export function withSceneFromMap(c: Campaign, m: MapDef): { campaign: Campaign; sceneId: string } {
  const sid = localId('scene', (c.scenes ?? []).map((s) => s.id));
  const first = (c.scenes ?? []).length === 0;
  const entry = (m.points ?? []).find((p) => p.kind === 'entry') ?? (m.points ?? []).find((p) => p.kind === 'spawn');
  const { narrative, texts } = scenePointsFromMap(m, sid, Object.keys(c.texts ?? {}));
  const scene: Scene = { id: sid, map_id: m.id, map_version: m.version ?? 1, name: m.name, role: first ? 'start' : 'free', placements: [], narrative, triggers: [], atmosphere: [] };
  return {
    sceneId: sid,
    campaign: {
      ...c,
      scenes: [...(c.scenes ?? []), scene],
      texts: { ...(c.texts ?? {}), ...texts },
      start_scene: first ? sid : c.start_scene,
      start_point: first && entry ? entry.id : c.start_point,
    },
  };
}

export function mapScene(c: Campaign, sid: string, fn: (s: Scene) => Scene): Campaign {
  return { ...c, scenes: (c.scenes ?? []).map((s) => (s.id === sid ? fn(s) : s)) };
}

/** A new story point on a cell of the scene (1×1 area), with an empty text of its own. */
export function addStoryPoint(c: Campaign, sid: string, cell: Cell | null, name: string, map?: MapDef): { campaign: Campaign; id: string } {
  const s = (c.scenes ?? []).find((x) => x.id === sid);
  if (!s) return { campaign: c, id: '' };
  const id = localId('point', sceneIds(s, map));
  const textId = textIdFor(sid, id, Object.keys(c.texts ?? {}));
  const point: NarrativePoint = { id, name, area: cell ? [{ x: cell.x, y: cell.y, w: 1, h: 1 }] : [], who: 'any', n: 1, text_id: textId, repeat: false, audio: null };
  const next = mapScene({ ...c, texts: { ...(c.texts ?? {}), [textId]: '' } }, sid, (x) => ({ ...x, narrative: [...(x.narrative ?? []), point] }));
  return { campaign: next, id };
}

/** Remove a story point; its text goes too unless something else still says it. */
export function removeStoryPoint(c: Campaign, sid: string, pointId: string): Campaign {
  const s = (c.scenes ?? []).find((x) => x.id === sid);
  const p = s?.narrative?.find((n) => n.id === pointId);
  if (!p) return c;
  const next = mapScene(c, sid, (x) => ({ ...x, narrative: (x.narrative ?? []).filter((n) => n.id !== pointId) }));
  const still = JSON.stringify({ ...next, texts: {} }).includes(`"${p.text_id}"`);
  if (still) return next;
  const texts = { ...(next.texts ?? {}) };
  delete texts[p.text_id];
  return { ...next, texts };
}

export function setStoryPoint(c: Campaign, sid: string, pointId: string, patch: Partial<NarrativePoint>): Campaign {
  return mapScene(c, sid, (x) => ({ ...x, narrative: (x.narrative ?? []).map((n) => (n.id === pointId ? { ...n, ...patch } : n)) }));
}

export function setText(c: Campaign, key: string, value: string): Campaign {
  return { ...c, texts: { ...(c.texts ?? {}), [key]: value } };
}

/** A campaign placement of a library entity on a scene (pinned: survives the random filling). */
export function addPlacement(c: Campaign, sid: string, ref: string, cell: Cell | null, map?: MapDef): { campaign: Campaign; id: string } {
  const s = (c.scenes ?? []).find((x) => x.id === sid);
  if (!s) return { campaign: c, id: '' };
  const id = localId('p', sceneIds(s, map));
  const p: Placement = { id, ref, cell, pinned: true, hidden: false, contents: [] };
  return { campaign: mapScene(c, sid, (x) => ({ ...x, placements: [...(x.placements ?? []), p] })), id };
}

/** A mechanical trigger on a cell (source «area»); it needs at least one action before the draft can be saved. */
export function addAreaTrigger(c: Campaign, sid: string, cell: Cell | null, map?: MapDef): { campaign: Campaign; id: string } {
  const s = (c.scenes ?? []).find((x) => x.id === sid);
  if (!s) return { campaign: c, id: '' };
  const id = localId('tr', sceneIds(s, map));
  const tr: Trigger = cell
    ? { id, source: 'area', area: [{ x: cell.x, y: cell.y, w: 1, h: 1 }], condition: {}, ops: [], once: true, order: 0 }
    : { id, source: 'scene_enter', area: [], condition: {}, ops: [], once: true, order: 0 };
  return { campaign: mapScene(c, sid, (x) => ({ ...x, triggers: [...(x.triggers ?? []), tr] })), id };
}

/** Triggers the server would refuse (no action yet): «scene name: trigger id». */
export function triggersWithoutOps(c: Campaign): { scene: string; id: string }[] {
  return (c.scenes ?? []).flatMap((s) => (s.triggers ?? []).filter((x) => !x.ops?.length).map((x) => ({ scene: s.id, id: x.id })));
}

/** Attach a freshly created library entity where the author asked for it (`bind` = `what:target`). */
export function applyBinding(c: Campaign, what: string, target: string | undefined, ref: string, map?: MapDef): Campaign {
  switch (what) {
    case 'quest':
      return { ...c, quests: [...(c.quests ?? []), { quest: ref, assigned_to: 'party', hero_slot: null, scene: target || null }] };
    case 'placement':
      return target ? addPlacement(c, target, ref, null, map).campaign : c;
    case 'event':
      if (target === 'global' || !target) {
        const g = c.global_events ?? { id: 'global', events: [], groups: [], size: 0, frequency: 'round' as const };
        return { ...c, global_events: { ...g, events: [...(g.events ?? []), ref] } };
      }
      return mapScene(c, target, (s) => {
        const p = s.event_pool ?? { id: `${s.id}_pool`, events: [], groups: [], size: 0, frequency: 'round' as const };
        return { ...s, event_pool: { ...p, events: [...(p.events ?? []), ref] } };
      });
    default:
      return c;
  }
}
