/**
 * Full screen of THIS window (0.3.0 rework U03/U09/U30). In the desktop app the launcher's window goes full screen
 * (pywebview `toggle_fullscreen`, not «maximize»): the window's own position and size come back on leaving it. In a
 * browser (the phone, a LAN tab) the Fullscreen API is used where the browser allows it; where it does not (iPhone
 * Safari) `available` is false and the normal full-size layout stays — nothing promises to hide the browser bars.
 * The layout itself is fluid: it follows the window size on entering and leaving (CSS, no captured sizes).
 */
import { useCallback, useEffect, useState } from 'react';

interface PyApi { toggle_fullscreen?: () => Promise<boolean>; is_fullscreen?: () => Promise<boolean> }

const py = (): PyApi | null => (window as unknown as { pywebview?: { api?: PyApi } }).pywebview?.api ?? null;
const browserFs = () => typeof document !== 'undefined' && !!document.documentElement.requestFullscreen && document.fullscreenEnabled !== false;

let pyOn = false;
const listeners = new Set<() => void>();
const notify = () => listeners.forEach((f) => f());

export function fullscreenAvailable(): boolean {
  return !!py()?.toggle_fullscreen || browserFs();
}

export function isFullscreen(): boolean {
  return py()?.toggle_fullscreen ? pyOn : !!document.fullscreenElement;
}

export async function toggleFullscreen(): Promise<boolean> {
  const api = py();
  if (api?.toggle_fullscreen) {
    pyOn = !!(await api.toggle_fullscreen());
    notify();
    return pyOn;
  }
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen({ navigationUI: 'hide' });
  } catch {
    /* refused by the browser (no user gesture, not allowed): the normal layout stays */
  }
  notify();
  return !!document.fullscreenElement;
}

/** Leave full screen if on (Esc in the main menu). */
export async function exitFullscreen(): Promise<void> {
  if (isFullscreen()) await toggleFullscreen();
}

export function useFullscreen(): { available: boolean; on: boolean; toggle: () => void } {
  const [, tick] = useState(0);
  const [available, setAvailable] = useState(fullscreenAvailable);
  useEffect(() => {
    const f = () => tick((n) => n + 1);
    listeners.add(f);
    document.addEventListener('fullscreenchange', f);
    // the desktop bridge appears a moment after the page loads
    const ready = () => {
      setAvailable(fullscreenAvailable());
      void py()?.is_fullscreen?.().then((v) => { pyOn = !!v; f(); });
    };
    window.addEventListener('pywebviewready', ready);
    ready();
    return () => {
      listeners.delete(f);
      document.removeEventListener('fullscreenchange', f);
      window.removeEventListener('pywebviewready', ready);
    };
  }, []);
  const toggle = useCallback(() => void toggleFullscreen(), []);
  return { available, on: isFullscreen(), toggle };
}

/** F11 everywhere in the app toggles full screen (the browser's own F11 is replaced so both paths behave alike). */
export function installFullscreenKey(): void {
  window.addEventListener('keydown', (e) => {
    if (e.key !== 'F11' || e.repeat) return;
    if (!fullscreenAvailable()) return;
    e.preventDefault();
    void toggleFullscreen();
  });
}
