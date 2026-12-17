import { describe, expect, it } from 'vitest';
import { HERO_COLORS, ICONS, charGlyph, heroColor, itemIcon, objectIcon } from '../src/game/icons';

const obj = (ref: string, subtype: string, state = 'default') => objectIcon({ ref, kind: 'world_object', subtype, state });

describe('night task §3: the map pictograms', () => {
  it('tells a chest from a crate, and open from closed', () => {
    expect(obj('world_object.container.chest', 'container', 'closed').icon).toBe('chest');
    expect(obj('world_object.container.crate_nailed', 'container', 'closed').icon).toBe('crate');
    expect(obj('world_object.container.chest', 'container', 'open').icon).toBe('chest_open');
    expect(obj('world_object.container.crate', 'container', 'open').icon).toBe('crate_open');
    expect(obj('world_object.door.wooden', 'door', 'locked').icon).toBe('door');
    expect(obj('world_object.door.wooden', 'door', 'open').icon).toBe('door_open');
  });
  it('a coloured lever and its portcullis share the colour; the lever shows its position', () => {
    const lever = obj('world_object.mechanism.lever_red', 'mechanism', 'up');
    const gate = obj('world_object.door.portcullis_red', 'door', 'closed');
    expect(lever.icon).toBe('lever_up');
    expect(obj('world_object.mechanism.lever_red', 'mechanism', 'down').icon).toBe('lever_down');
    expect(gate.icon).toBe('portcullis');
    expect(lever.tint).toBe(gate.tint);
    expect(obj('world_object.door.portcullis_blue', 'door', 'closed').tint).not.toBe(gate.tint);
  });
  it('every world object kind has its own picture; an armed trap differs from a disarmed one', () => {
    for (const st of ['container', 'door', 'key', 'trap', 'mechanism', 'obstacle', 'story_object', 'environment', 'transition']) {
      expect(obj(`world_object.${st}.x`, st).icon).not.toBe('unknown');
    }
    expect(obj('world_object.trap.spikes_crude', 'trap', 'armed').icon).not.toBe(obj('world_object.trap.spikes_crude', 'trap', 'disarmed').icon);
    expect(objectIcon({ ref: 'consumable.x', kind: 'loose' }).icon).toBe('item');
  });
  it('tokens: class silhouettes for heroes, a family for enemies, a calling for NPCs; every glyph exists', () => {
    for (const c of ['berserker', 'envoy', 'fortune_seeker', 'guardian', 'healer', 'mage', 'paladin', 'ranger', 'rogue', 'scout', 'wanderer', 'warrior']) {
      const g = charGlyph({ side: 'hero', ref: '', class_id: `class.class.${c}` });
      expect(g, c).not.toBeNull();
      expect(ICONS[g!]).toBeDefined();
    }
    const classes = new Set(['berserker', 'guardian', 'envoy', 'mage'].map((c) => charGlyph({ side: 'hero', ref: '', class_id: `class.class.${c}` })));
    expect(classes.size).toBe(4);
    expect(charGlyph({ side: 'enemy', ref: 'enemy.skeleton.archer' })).toBe('skull');
    expect(charGlyph({ side: 'npc', ref: 'npc.companion.dog' })).toBe('paw');
    expect(charGlyph({ side: 'hero', ref: '', class_id: null })).toBeNull();     // initials then
  });
  it('heroes keep distinct colours, none of them enemy red', () => {
    expect(new Set(HERO_COLORS).size).toBe(HERO_COLORS.length);
    expect(heroColor(0)).not.toBe(heroColor(1));
    expect(heroColor(HERO_COLORS.length)).toBe(heroColor(0));
    expect(HERO_COLORS).not.toContain('#d8443c');
  });
  it('inventory entries without a media icon get a picture of their kind', () => {
    expect(itemIcon({ id: 'weapon.axe.hand', kind: 'weapon', category: 'melee' })?.icon).toBe('axe');
    expect(itemIcon({ id: 'weapon.longbow.yew', kind: 'weapon', category: 'ranged' })?.icon).toBe('bow');
    expect(itemIcon({ id: 'consumable.healing_potion.minor', kind: 'consumable' })?.icon).toBe('potion');
    // the kind decides, not the id's prefix: a campaign's own code note is a key, its chart a document
    expect(itemIcon({ id: 'bt.key.ring_code', kind: 'world_object', subtype: 'key' })?.icon).toBe('key');
    expect(itemIcon({ id: 'bt.item.star_chart', kind: 'item' })?.icon).toBe('scroll');
    expect(itemIcon({ id: 'gear.ring.copper', kind: 'gear', slot: 'accessory' })?.icon).toBe('medallion');
    expect(itemIcon({ id: 'unknown.thing' })).toBeNull();
  });
});
