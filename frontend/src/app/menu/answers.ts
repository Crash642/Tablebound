/**
 * What the player does with the menu → the light and the sound that answer. One set of listeners on the book's root
 * (the windows of the routes are portals inside it), so no command and no game screen has to know about it.
 *  - a press answers on contact: light under the pointer, the clasp of the book; the click itself is never delayed;
 *  - resting on a command or moving the focus with the keyboard: a rustle, never a trill (soundRules.mayAnswer);
 *  - a window: one touch of the page forwards or back (windows.ts makes a step one change);
 *  - an action that really enters a game (soundRules.LAUNCH): the phrase resolves, two diamonds light up beside it, the
 *    book sinks into the dark, the bed fades before the scene speaks, and the scene comes out of the same dark. If the
 *    game does not start, all of that is taken back without a second fanfare.
 */
import { lightDrawn } from './MenuLight';
import { menuSound } from './menuSound';
import { pictureShown } from './picture';
import { LAUNCH } from './soundRules';
import { onWindowChange, stillMotion } from './windows';

const COMMAND = '.tb-book-cmd, .tb-fs-btn';
const BACK = '.tb-back, [data-testid="modal-close"]';
/** A command rustles when the pointer comes to rest on it (no more than 4 px in 90 ms), not when it passes, fast or slow. */
const REST = 90, STILL = 4;
const STEP_KEYS = new Set(['ArrowDown', 'ArrowUp', 'Home', 'End', 'Tab']);

const find = (e: Event, selector: string): HTMLElement | null => {
  const el = (e.target as Element | null)?.closest?.<HTMLElement>(selector) ?? null;
  return el && !el.matches(':disabled') && !el.closest('[inert]') ? el : null;
};

export function bindAnswers(root: HTMLElement): () => void {
  let over: HTMLElement | null = null, rested: HTMLElement | null = null, x = 0, y = 0, dwell = 0, stepKeyAt = -Infinity, backAt = -Infinity, touch = false;
  let watch = 0, launched: HTMLElement | null = null;

  const onDown = (e: PointerEvent) => {
    touch = e.pointerType === 'touch';
    if (e.button !== 0) return;
    if (find(e, BACK)) backAt = performance.now();
    const start = find(e, LAUNCH);
    if (start) menuSound.skipGreeting();                       // the first gesture already enters a game: no greeting
    const el = find(e, COMMAND);
    if (!el) return;
    const r = el.getBoundingClientRect();
    el.style.setProperty('--px', `${Math.round(e.clientX - r.left)}px`);
    el.style.setProperty('--py', `${Math.round(e.clientY - r.top)}px`);
    if (!start && !touch) menuSound.cue('press');               // a finger may still be scrolling: it is answered on click
  };
  const onClick = (e: MouseEvent) => {
    const start = find(e, LAUNCH);
    if (start) return launch(start);
    const el = find(e, COMMAND);
    if (!el || (e.detail !== 0 && !touch)) return;
    menuSound.cue('press');                                     // the keyboard, a finger
    if (e.detail === 0) {
      el.style.removeProperty('--px');
      el.style.removeProperty('--py');
      el.dataset.hit = '';
      window.setTimeout(() => delete el.dataset.hit, 130);
    }
  };
  const onOver = (e: PointerEvent) => {
    if (e.pointerType !== 'mouse') return;
    const el = find(e, '.tb-book-cmd');
    if (el === over) return;
    over = el;
    rested = null;
    window.clearTimeout(dwell);
    if (el) rest(el, e);
  };
  const onMove = (e: PointerEvent) => {
    if (over && over !== rested && Math.hypot(e.clientX - x, e.clientY - y) > STILL) rest(over, e);
  };
  function rest(el: HTMLElement, e: PointerEvent) {
    x = e.clientX;
    y = e.clientY;
    window.clearTimeout(dwell);
    dwell = window.setTimeout(() => {
      rested = el;
      if (over === el && el.isConnected && !el.closest('[inert]')) menuSound.cue('focus');
    }, REST);
  }
  const onKey = (e: KeyboardEvent) => {
    if (!e.repeat && STEP_KEYS.has(e.key)) stepKeyAt = performance.now();
  };
  const onFocus = (e: FocusEvent) => {
    if (performance.now() - stepKeyAt < 120 && find(e, '.tb-book-cmd')) menuSound.cue('focus');
  };
  const onBack = () => { backAt = performance.now(); };         // the browser's or the mouse's Back

  // ---- a real start
  function launch(el: HTMLElement) {
    if (menuSound.launching()) return;
    menuSound.launch();
    root.dataset.launch = '';
    launched = el;
    const r = el.getBoundingClientRect();
    overlay('tb-mark', 700, `left:${r.left}px;top:${r.top}px;width:${r.width}px;height:${r.height}px`);
    const at = performance.now();
    window.clearInterval(watch);
    // the start may fail without a new window (the lobby writes the reason next to the button): then the pressed button
    // is simply usable again, or the bare book is back
    watch = window.setInterval(() => {
      if (performance.now() - at < 600) return;
      const busy = !!root.querySelector('.tb-menu-wait') || (el.isConnected && (el.matches(':disabled') || !!el.closest('[inert]')));
      if (!busy && (el.isConnected || !root.querySelector('.tb-modal'))) calm();
    }, 200);
  }
  function calm() {
    window.clearInterval(watch);
    if (!launched) return;
    launched = null;
    delete root.dataset.launch;
    menuSound.launchFailed();
  }

  const offWindows = onWindowChange((change) => {
    if (change === 'step') root.dataset.step = ''; else delete root.dataset.step;     // the next window is simply there (light.css)
    const starting = !!launched;
    if (starting && change !== 'close') calm();                 // a window instead of the scene: an error or a question
    else if (starting && !root.querySelector('.tb-menu-wait') && location.pathname !== '/game') calm();   // the player went back
    menuSound.window(change);
    if (starting || !root.isConnected) return;
    if (change === 'open') menuSound.cue('open');
    else if (change === 'close') menuSound.cue('close');
    else menuSound.cue(performance.now() - backAt < 400 ? 'close' : 'open', 0.62);   // a step inside the flow: the same page, quieter
  });
  menuSound.onCue((cue) => { root.dataset.menuCue = cue; });   // observable for tests, as the game's data-last-sfx

  root.addEventListener('pointerdown', onDown);
  // captured: a window is a portal, and its own handler may have disabled the button by the time the click bubbles here
  root.addEventListener('click', onClick, true);
  root.addEventListener('pointerover', onOver);
  root.addEventListener('pointermove', onMove, { passive: true });
  root.addEventListener('keydown', onKey);
  root.addEventListener('focusin', onFocus);
  window.addEventListener('popstate', onBack);
  return () => {
    window.clearTimeout(dwell);
    window.clearInterval(watch);
    offWindows();
    if (launched && location.pathname === '/game') overlay('tb-curtain', 450);     // the scene comes out of the dark
    menuSound.onCue(null);
    root.removeEventListener('pointerdown', onDown);
    root.removeEventListener('click', onClick, true);
    root.removeEventListener('pointerover', onOver);
    root.removeEventListener('pointermove', onMove);
    root.removeEventListener('keydown', onKey);
    root.removeEventListener('focusin', onFocus);
    window.removeEventListener('popstate', onBack);
  };
}

/** A light that outlives the book for a moment: it lies over everything, takes no click and removes itself. */
function overlay(className: string, ms: number, style = '') {
  if (stillMotion()) return;
  const el = document.createElement('i');
  el.className = className;
  el.style.cssText = style;
  el.setAttribute('aria-hidden', 'true');
  document.body.append(el);
  window.setTimeout(() => el.remove(), ms);
}

// ------------------------------------------------------------------ the first entry

const ENTERED = 'tb-menu-entered';
/** This window was opened as a tool (Settings → Projector from a running game): it is not the menu and never greets. */
const TOOL_WINDOW = typeof location !== 'undefined' && location.pathname.startsWith('/settings');
let entered = false, visit = 0;

const wait = (ms: number) => new Promise<void>((r) => { window.setTimeout(r, ms); });

/**
 * The greeting, once per launch of the program (a new window has a new session; a reload is not a launch). The light and
 * the phrase start together as soon as the picture is on screen and it is known whether sound is allowed; nothing
 * waits longer than a blink and nothing blocks the commands, which work from the first frame. Whoever opens a window
 * or a game sooner than that is simply not greeted: the greeting never comes late.
 * `ready`: the saves are known, so the main command is on the page (a slow answer is not waited for longer than 1.2 s).
 */
export function enterMenu(root: HTMLElement, ready: boolean): () => void {
  if (TOOL_WINDOW) return () => undefined;
  void pictureShown().then(() => menuSound.home());            // the sound files do not compete with the picture
  if (entered) return () => undefined;
  const my = ++visit;
  let off = false, again = false;
  try { again = sessionStorage.getItem(ENTERED) !== null; } catch { /* storage refused: greet */ }
  const enter = (greet: boolean) => {
    entered = true;
    try { sessionStorage.setItem(ENTERED, '1'); } catch { /* as above */ }
    menuSound.greet(greet);
  };
  if (!again && !stillMotion()) root.dataset.intro = 'wait';
  void (async () => {
    if (!again) {
      if (!ready) await wait(1200);
      if (off) return;
      await pictureShown();
      await Promise.race([Promise.all([lightDrawn(), menuSound.greetingReady()]), wait(450)]);
    }
    if (off || entered) return;
    enter(!again);
    if (again || stillMotion() || !root.isConnected) { delete root.dataset.intro; return; }
    root.dataset.intro = 'on';
    window.setTimeout(() => { delete root.dataset.intro; }, 1900);
  })();
  return () => {
    off = true;
    if (root.dataset.intro === 'wait') delete root.dataset.intro;
    window.setTimeout(() => { if (my === visit && !entered) enter(false); }, 0);      // not StrictMode's rehearsal
  };
}
