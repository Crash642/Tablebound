/**
 * The teller's words on the shared screens (the field of the computer and the table / projector window): subtitles at the
 * lower edge, two lines at a time, so that what the words are about stays in sight on the map above them. A longer text
 * turns its pages by itself at the pace of the voice and stays on the last one; the whole of it is on the phones and in the
 * panel of the computer. Nothing waits for a page: only the players' own «Continue» closes the pause.
 *
 * The strip measures itself by the box it lies in, not by the window: on a calibrated table that box is the plane of the
 * table (`TablePlane` of CalibratedTable.tsx), and the text is turned and straightened together with the board.
 */
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from 'react';
import { useT } from '../i18n';
import type { GameView } from './types';

/** Lines on the screen at once: `.pf-event-lines` in game.css shows exactly so many. */
export const LINES = 2;
/** Letters a second: the pace of the prepared voices of the game (13–15). */
const PACE = 14;

/** How long one page stays, ms: as long as its share of the text is read aloud, and never a flash. */
export function pageMs(letters: number, pages: number): number {
  return Math.max(2600, Math.round((letters / Math.max(1, pages) / PACE) * 1000));
}

/** The words of a big event: a narration, the question of a transition, the end of the game. A talk has none here. */
export function eventText(view: GameView, t: (k: string, p?: Record<string, string | number>) => string): string | null {
  const p = view.pause;
  if (p) return p.text || view.world?.narrative?.text || (p.kind === 'transition' && p.to_scene_name ? t('play.pause.to_scene', { name: p.to_scene_name }) : t(`play.pause.${p.kind}`));
  return view.outcome ? t(`play.outcome.${view.outcome}`) : null;
}

export function FieldEvent({ view, testId }: { view: GameView; testId: string }) {
  const t = useT(), text = eventText(view, t);
  return text ? <Strip key={`${view.pause?.id ?? view.outcome}:${text}`} text={text} testId={testId} /> : null;
}

function Strip({ text, testId }: { text: string; testId: string }) {
  const words = useRef<HTMLParagraphElement>(null);
  const [pages, setPages] = useState(1), [page, setPage] = useState(0);
  useLayoutEffect(() => {
    const el = words.current;
    if (!el) return undefined;
    // the layout's own sizes: the correction of the projector does not change them
    const count = () => setPages(Math.max(1, Math.ceil(Math.round(el.offsetHeight / parseFloat(getComputedStyle(el).lineHeight)) / LINES)));
    count();
    const ro = new ResizeObserver(count);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const now = Math.min(page, pages - 1);
  useEffect(() => {
    if (now >= pages - 1) return undefined;
    const id = window.setTimeout(() => setPage(now + 1), pageMs(text.length, pages));
    return () => window.clearTimeout(id);
  }, [now, pages, text]);
  return (
    <div className="pf-sub">
      <div className="pf-event" data-testid={`${testId}-event`} data-page={now + 1} data-pages={pages} role="status">
        <div className="pf-event-lines"><p ref={words} style={{ '--page': now } as CSSProperties}>{text}</p></div>
      </div>
    </div>
  );
}
