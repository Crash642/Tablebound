/**
 * «The picture of the book is on the screen», said by the browser itself (Element Timing: Chromium, Edge, WebView2). On
 * a cold start the picture is loaded and decoded long before the first frame is drawn, so neither of those moments can
 * begin the greeting. Everything that is only life — the light maps, the sound files, the greeting — waits for this one,
 * so it never competes with the first composition.
 */
import { useSyncExternalStore } from 'react';

const NAME = 'tb-book';
const LATEST = 3000;             // ms: a picture that failed or a window that is hidden must not hold the sound forever
/** The attribute that makes the browser report the picture (not in React's types yet). */
export const REPORTED = { elementtiming: NAME };

let shown = false;
const waiting = new Set<() => void>();

function show() {
  if (shown) return;
  shown = true;
  for (const f of [...waiting]) f();
}

/** Watch the picture from the moment it is mounted; once shown it counts as shown until the page is reloaded. */
export function watchPicture(img: HTMLImageElement): () => void {
  if (shown) return () => undefined;
  let eye: PerformanceObserver | undefined;
  const late = window.setTimeout(show, LATEST);
  // asked in the frame, not here: the question needs the layout, and that would hold back the request for the picture
  let frame = requestAnimationFrame(() => {
    if (img.getClientRects().length && window.PerformanceObserver?.supportedEntryTypes?.includes('element')) {
      eye = new PerformanceObserver((l) => { if (l.getEntries().some((e) => (e as PerformanceEntry & { identifier?: string }).identifier === NAME)) show(); });
      eye.observe({ type: 'element', buffered: true });
      return;
    }
    // another browser, or the stacked layout, where the picture is a background: decoded, and two frames later
    void img.decode().catch(() => undefined).then(() => { if (frame) frame = requestAnimationFrame(() => { frame = requestAnimationFrame(show); }); });
  });
  return () => {
    window.clearTimeout(late);
    cancelAnimationFrame(frame);
    frame = 0;
    eye?.disconnect();
  };
}

export function usePictureShown(): boolean {
  return useSyncExternalStore((f) => (waiting.add(f), () => waiting.delete(f)), () => shown);
}
export const pictureShown = () => new Promise<void>((done) => {
  if (shown) return done();
  const f = () => { waiting.delete(f); done(); };
  waiting.add(f);
});
