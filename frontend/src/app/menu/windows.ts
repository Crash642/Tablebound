/**
 * The windows over the book as one flow. A step (mode → catalog → card → heroes) replaces one Modal by another in the
 * same commit, or after a moment of loading behind the clear veil of the game's route; here both are ONE change
 * («step»), not a close and an open. Three things need to know it: the dim behind the windows (it must not blink between
 * steps), the sound of the page (one touch, never two), and the focus (after the last step it returns to the command
 * that opened the first one, not to nothing).
 */
import { useSyncExternalStore } from 'react';
import { menuShown, onClaims, stepClaimed } from './menuData';

export type WindowChange = 'open' | 'step' | 'close';

let mounted = 0;                // how many dialogs are in the document
let open = false;               // what the book and the listeners know
let scheduled = false;
let touched = false;
let opener: HTMLElement | null = null;
const views = new Set<() => void>();
const listeners = new Set<(change: WindowChange) => void>();

function settle() {
  scheduled = false;
  const now = mounted > 0 || (open && stepClaimed());          // the next window is still loading: the flow goes on
  const change: WindowChange | null = now !== open ? (now ? 'open' : 'close') : mounted > 0 && touched ? 'step' : null;
  open = now;
  if (mounted > 0 || !now) touched = false;
  if (!change) return;
  if (change !== 'step') views.forEach((f) => f());
  if (!menuShown()) { opener = null; return; }                 // the book is gone (a game, the Workshop): nothing to answer
  if (change === 'close') returnFocus();
  listeners.forEach((f) => f(change));
}
function schedule() {
  if (scheduled) return;
  scheduled = true;
  queueMicrotask(settle);          // after the commit, before the frame is painted
}
const active = () => (typeof document === 'undefined' ? null : document.activeElement as HTMLElement | null);

function changed(by: number) {
  if (by > 0 && mounted === 0 && !open) opener ??= active();
  mounted += by;
  touched = true;
  schedule();
}
export const windowMounted = () => changed(1);
export const windowUnmounted = () => changed(-1);

onClaims(() => {
  if (mounted > 0) return;
  if (open) schedule();            // the veil is gone without a window
  else opener = stepClaimed() ? opener ?? active() : null;     // the command that sent for a window which is still loading
});

function returnFocus() {
  const el = opener;
  opener = null;
  if (!el || el === document.body) return;
  const put = () => {
    const a = document.activeElement;
    if (el.isConnected && a !== el && (!a || a === document.body || !document.contains(a) || a.closest('.tb-menu-nav'))) el.focus({ preventScroll: true });
  };
  if (!el.closest('[inert]')) put();
  requestAnimationFrame(put);      // the book stops being inert with the commit that follows this one
}

/** Is a window over the book right now (also between two steps). */
export function useWindowOpen(): boolean {
  return useSyncExternalStore((f) => (views.add(f), () => views.delete(f)), () => open);
}
export function onWindowChange(f: (change: WindowChange) => void): () => void {
  listeners.add(f);
  return () => listeners.delete(f);
}

/**
 * The frame of a window that has just gone: an empty panel in the same place, dissolving in 0.15 s (in a step it lies
 * under the next window). Only a box — no copy of the window's contents, no roles, nothing to focus.
 */
let leaving: HTMLElement | null = null;
export function setLeavingLayer(el: HTMLElement | null): void {
  leaving = el;
}
export function leaveFrame(sheet: HTMLElement | null): void {
  const layer = leaving;
  if (!layer || !sheet || stillMotion()) return;
  const r = sheet.getBoundingClientRect();
  queueMicrotask(() => {
    if (sheet.isConnected) return;                             // StrictMode's rehearsal of an unmount
    const frame = document.createElement('i');
    frame.className = mounted > 0 ? 'tb-leaving step' : 'tb-leaving';
    frame.style.cssText = `left:${r.left}px;top:${r.top}px;width:${r.width}px;height:${r.height}px`;
    layer.replaceChildren(frame);                              // one at a time: fast steps never pile up
    window.setTimeout(() => frame.remove(), 200);
  });
}

/** The computer's setting (data-motion on <html>, i18n applyMotion) or the system's: nothing moves in the menu. */
export function stillMotion(): boolean {
  return document.documentElement.dataset.motion === 'reduce' || !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
}
