/**
 * Which of the two finished menus ships. Both live in one code base: the light of both is in light.css (keyed by this
 * letter), the sounds of the shipped one are in ./sound. There is no switch in the game. To change the default, run the
 * generator from the working folder of the menu (`build.py install --variant b --menu <this folder>`): it replaces the
 * eight files of ./sound and this letter together.
 *   a  «У костра»          close wood, leather, a warm plucked string
 *   b  «Северная звезда»   cold glass and a distant string; one line of the constellation at entry and at a real start
 */
export type MenuVariant = 'a' | 'b';
export const MENU_VARIANT: MenuVariant = 'a';

/** The loops carry a wrapped margin on both sides, so a codec's delay cannot open the seam: [pad, pad + period). */
export const LOOP_PAD = 0.5;
export const LOOP_PERIOD = { fire: 30, air: 23 } as const;
