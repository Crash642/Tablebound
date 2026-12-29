import { readFileSync, readdirSync } from 'node:fs';
import { describe, expect, it, vi } from 'vitest';
import { heroBox, markPoints, MARKS, markOf } from '../src/game/heroDraw';
import { heroLook, heroSpan, heroUrl } from '../src/game/heroLook';
import list from '../src/game/scene/witches/heroes/heroes.json';

const ROLES = 'cossack shield vityaz rubaka lovchiy chumak volhv znahar kobzar plastun'.split(' ');
const DIR = new URL('../src/game/scene/witches/heroes/', import.meta.url);

describe('the painted heroes', () => {
  it('has a figure and a face of its own for every ready-made hero of the campaign', () => {
    const defs = JSON.parse(readFileSync(new URL('../../backend/content/campaigns/witches_spoon/defs.json', import.meta.url), 'utf8')).definitions as Record<string, unknown>[];
    const ready = defs.filter((d) => d.kind === 'hero_template').map((d) => d.id as string).sort();
    expect(Object.keys(list).sort()).toEqual(ready);
    expect(readdirSync(DIR).filter((f) => f.endsWith('.webp')).sort()).toEqual(ROLES.flatMap((r) => [`${r}.face.webp`, `${r}.webp`]).sort());
    const urls = ready.flatMap((id) => [heroUrl(id), heroUrl(id, true)]);
    expect(urls.every(Boolean)).toBe(true);
    expect(new Set(urls).size).toBe(20);
    expect(new Set(Object.values(list).map((x) => x.sha256)).size).toBe(10);
  });

  it('takes the long side of the figure from the kind of the map', () => {
    expect(heroSpan('sp.map.fair.n33')).toBe(0.964);
    expect(heroSpan('sp.map.wood.i2.n33')).toBe(1.05);
    for (const x of Object.values(list)) {
      const b = heroBox(x, 112, 0.964);
      expect(Math.max(b.w, b.h)).toBeCloseTo(107.97, 1);
      expect(Math.min(b.w, b.h)).toBeGreaterThan(50);
    }
  });

  it('leaves other campaigns with their tokens and says what is missing in this one', () => {
    const said = vi.spyOn(console, 'warn').mockImplementation(() => undefined);
    expect(heroLook({ look: 'hero.old_warden', class_id: 'class.warden' }, 'map.shadow').state).toBe('none');
    expect(heroLook({ class_id: 'class.class.rogue' }, undefined).state).toBe('none');
    expect(said).not.toHaveBeenCalled();
    expect(heroLook({ look: null, class_id: 'class.class.rogue' }, 'sp.map.fair.n33').state).toBe('lost');
    expect(heroLook({ look: null, class_id: 'class.class.rogue' }, 'sp.map.hill.i2.n33').state).toBe('lost');
    expect(said).toHaveBeenCalledTimes(1);
    expect(said.mock.calls[0][0]).toContain('class.class.rogue');
    said.mockRestore();
  });

  it('tells the players apart by shape as well as by colour', () => {
    expect(new Set([0, 1, 2, 3, 4, 5].map(markOf)).size).toBe(6);
    expect(new Set(MARKS.map((m) => JSON.stringify(markPoints(m)))).size).toBe(6);
  });
});
