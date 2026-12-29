/** B5: the maps of «The Seventh Spoon» these pictures were drawn for. Another edition of a map has another id. */
export type StoryMap = 'fair' | 'house' | 'below' | 'wood' | 'slope' | 'hill' | 'court' | 'mill' | 'dawn';
const MAPS: Readonly<Record<string, StoryMap>> = {
  'sp.map.fair.n33': 'fair', 'sp.map.house': 'house', 'sp.map.below.i2.n33': 'below', 'sp.map.wood.i2.n33': 'wood', 'sp.map.slope.n33': 'slope',
  'sp.map.hill.i2.n33': 'hill', 'sp.map.court.i1.n33': 'court', 'sp.map.mill.i1.n33': 'mill', 'sp.map.dawn.n33': 'dawn',
};
export const mapOf = (map: string): StoryMap | null => (Object.hasOwn(MAPS, map) ? MAPS[map] : null);
export const storyMap = (map: string): boolean => Object.hasOwn(MAPS, map);
export const MAP_IDS = Object.fromEntries(Object.entries(MAPS).map(([id, name]) => [name, id])) as Readonly<Record<StoryMap, string>>;
