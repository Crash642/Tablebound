import { describe, expect, it } from 'vitest';
import type { Campaign, MapDef } from '../src/api/types';
import { addStoryPoint, removeStoryPoint, scenePointsFromMap, textIdFor, withSceneFromMap } from '../src/workshop/campaigns/model';

const map: MapDef = {
  id: 'map.yard', version: 3, name: 'Yard', grid: { cols: 6, rows: 4, cell_px: 64 }, blocked: ['......', '......', '......', '......'],
  points: [{ id: 'in', kind: 'entry', cell: { x: 0, y: 0 } }],
  story_points: [
    { id: 'story1', name: 'Well', text: 'A whisper from the well.', area: [{ x: 2, y: 1, w: 2, h: 1 }], who: 'n', n: 2, repeat: true, audio: 'media.whisper.ogg' },
    { id: 'story2', name: '', text: '', area: [{ x: 5, y: 3, w: 1, h: 1 }] },
  ],
};

describe('library map story points are copied into a campaign scene (D4 v3)', () => {
  it('copies name / area / who / n / repeat / audio with a new text id and the text into the campaign texts', () => {
    const r = scenePointsFromMap(map, 'scene2', ['scene2.story1']);
    expect(r.narrative).toHaveLength(2);
    expect(r.narrative[0]).toEqual({ id: 'story1', name: 'Well', area: [{ x: 2, y: 1, w: 2, h: 1 }], who: 'n', n: 2, repeat: true, audio: 'media.whisper.ogg', text_id: 'scene2.story1_2' });
    expect(r.narrative[1]).toMatchObject({ id: 'story2', who: 'any', n: 1, repeat: false, audio: null, text_id: 'scene2.story2' });
    expect(r.texts).toEqual({ 'scene2.story1_2': 'A whisper from the well.', 'scene2.story2': '' });
  });

  it('attaching a map makes an independent copy: editing the scene point does not touch the map', () => {
    const c: Campaign = { id: 'camp', name: 'C', scenes: [], texts: { other: 'x' } };
    const { campaign, sceneId } = withSceneFromMap(c, map);
    expect(sceneId).toBe('scene1');
    const s = campaign.scenes![0];
    expect(s).toMatchObject({ map_id: 'map.yard', map_version: 3, role: 'start' });
    expect(campaign.start_scene).toBe('scene1');
    expect(campaign.start_point).toBe('in');
    expect(campaign.texts).toEqual({ other: 'x', 'scene1.story1': 'A whisper from the well.', 'scene1.story2': '' });
    s.narrative![0].area![0].x = 0;
    expect(map.story_points![0].area[0].x).toBe(2);
    // a second scene of the same map gets its own texts
    const again = withSceneFromMap(campaign, map).campaign;
    expect(again.scenes![1].narrative![0].text_id).toBe('scene2.story1');
    expect(again.scenes![1].role).toBe('free');
  });

  it('a map without story points gives an empty narrative', () => {
    expect(scenePointsFromMap({ ...map, story_points: undefined }, 's', [])).toEqual({ narrative: [], texts: {} });
  });

  it('a story point made on a scene cell owns its text; deleting it removes the text', () => {
    const c = withSceneFromMap({ id: 'camp', name: 'C', scenes: [], texts: {} }, { ...map, story_points: [] }).campaign;
    const r = addStoryPoint(c, 'scene1', { x: 3, y: 2 }, 'Gate', map);
    const p = r.campaign.scenes![0].narrative![0];
    expect(p).toMatchObject({ id: r.id, name: 'Gate', area: [{ x: 3, y: 2, w: 1, h: 1 }], who: 'any', repeat: false });
    expect(r.campaign.texts![p.text_id]).toBe('');
    const gone = removeStoryPoint(r.campaign, 'scene1', r.id);
    expect(gone.scenes![0].narrative).toEqual([]);
    expect(p.text_id in gone.texts!).toBe(false);
  });

  it('text ids follow the server pattern', () => {
    expect(textIdFor('Scene 1', 'Point#2', [])).toMatch(/^[a-z0-9_.-]{1,96}$/);
  });
});
