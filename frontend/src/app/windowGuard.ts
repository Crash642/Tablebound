/**
 * The window of the desktop program closes without `beforeunload` (WebView2 runs none), so the cross and Alt+F4 used to
 * drop an unsaved draft of the Workshop or a running game without a word. The page tells the launcher what to ask
 * (`Api.unsaved` in desktop/launcher.py); with nothing to lose the window closes at once. In a browser there is no
 * launcher: the Workshop keeps its own `beforeunload`, and a closed tab loses no game — the server goes on running.
 */
interface Bridge { pywebview?: { api?: { unsaved?: (question: string | null) => unknown } } }

const held = new Map<symbol, string>();
function tell(): void {
  void (window as unknown as Bridge).pywebview?.api?.unsaved?.([...held.values()].at(-1) ?? null);
}
// the bridge appears after the page, and a reloaded page must take its old question back
if (typeof window !== 'undefined') window.addEventListener('pywebviewready', tell);

/** Ask `question` before the window closes, until the returned function is called. */
export function holdWindow(question: string): () => void {
  const key = Symbol('window');
  held.set(key, question);
  tell();
  return () => {
    held.delete(key);
    tell();
  };
}
