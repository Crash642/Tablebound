/**
 * The living light of the menu «Свет у костра»: warm on the left, cold on the right. Every layer lies inside the stage
 * (the rectangle in which the background picture is really drawn), in percent of the picture, takes no pointer events
 * and changes only `opacity` and `transform`. The picture, the words and the two people never move:
 * - light-ground / light-flames / light-aurora are light maps computed from the picture itself (only the ADDED light, see
 *   the generator light_maps.py): faded in and out they make the same stones and the same curtains brighter;
 * - two soft windows glide very slowly over the aurora map, so the light travels along the curtains;
 * - three sparks, seconds of rest between them, gone before the letters;
 * - at the first entry one gleam goes from the fire over the star under the name to the frame of the main command.
 * The rhythm, the reduced-motion version and variant (b)'s constellation line are in light.css.
 */
import type { ReactNode } from 'react';
import aurora from './light/light-aurora.webp';
import flames from './light/light-flames.webp';
import ground from './light/light-ground.webp';
import { MENU_VARIANT } from './variant';

const map = (url: string) => ({ backgroundImage: `url(${url})` });

/**
 * The light has been drawn once: its maps are decoded, and three frames have passed (the third cannot begin before the
 * first is on the screen). The first frame of the light is its only heavy one; the greeting must not run into it.
 */
export async function lightDrawn(): Promise<void> {
  await Promise.allSettled([aurora, flames, ground].map((url) => { const i = new Image(); i.src = url; return i.decode(); }));
  for (let n = 0; n < 3; n++) await new Promise((r) => { requestAnimationFrame(r); });
}

export function MenuLight() {
  return (
    <div className="tb-glow" aria-hidden="true">
      <div className="tb-sky">
        <span className="tb-aurora a1"><i className="tb-drift" style={map(aurora)} /></span>
        <span className="tb-aurora a2"><i className="tb-drift" style={map(aurora)} /></span>
      </div>
      <span className="tb-firelight" style={map(ground)} />
      <span className="tb-flames" style={map(flames)} />
      <span className="tb-swell" style={map(ground)} />
      <i className="tb-spark s1" /><i className="tb-spark s2" /><i className="tb-spark s3" />
    </div>
  );
}

/** One line of the constellation drawn on the book, star by star to the north star (variant b only, picture pixels). */
export const Northern = () => (MENU_VARIANT === 'b' ? (
  <svg className="tb-northern" viewBox="0 0 1671 941" aria-hidden="true">
    <path d="M1168 104.7 1191 69.3 1250.7 78.7 1282.7 42.7 1359.7 41.7" pathLength="1" />
    <circle cx="1359.7" cy="41.7" r="9" />
  </svg>
) : null);

/** The gleam that runs along the rule under the name and over its star, once per launch. */
export const RuleGleam = () => <><i className="tb-gleam" /><i className="tb-flare" /></>;

/**
 * One command of the dark page: its words, and around them the answer — a gold line gathers to the diamond on each side,
 * the page gets a little deeper, light appears under the press. The lines live in the free space beside the words (a
 * long name simply leaves them none), so nothing changes its size or place.
 */
export const Command = ({ children }: { children: ReactNode }) => (
  <>
    <i className="tb-cmd-fx" aria-hidden="true"><i className="tb-cmd-hit" /></i>
    <i className="tb-cmd-line l" aria-hidden="true" />
    <span>{children}</span>
    <i className="tb-cmd-line r" aria-hidden="true" />
  </>
);
