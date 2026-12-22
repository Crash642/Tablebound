/**
 * What the menu may sound and when: pure rules, no browser objects (tests/menu-sound.test.ts). The volumes follow the
 * computer's one mixer (Settings → Звук): the answers of the menu are «Эффекты», the fire and the lake are «Атмосфера»,
 * the owner's optional track is «Музыка»; «Без звука» silences all of them.
 */
import type { AudioOutput } from '../../game/sfx';

export type Cue = 'intro' | 'start' | 'press' | 'focus' | 'open' | 'close';
export type Bed = 'fire' | 'air';

export interface MenuAudioSettings { master?: number; music?: number; ambience?: number; sfx?: number; muted?: boolean; output?: AudioOutput }

const unit = (v: number) => Math.max(0, Math.min(1, v));
export const trackVolume = (a: MenuAudioSettings) => (a.muted ? 0 : unit((a.master ?? 0.8) * (a.music ?? 0.6)));
export const effectVolume = (a: MenuAudioSettings) => (a.muted ? 0 : unit((a.master ?? 0.8) * (a.sfx ?? 0.8)));
/** 0.72 is the share the scenes give their own beds of the same slider (useSpoonScore): the menu is never louder. */
export const ambienceVolume = (a: MenuAudioSettings) => (a.muted ? 0 : unit((a.master ?? 0.8) * (a.ambience ?? 0.6)) * 0.72);

/** When each answer sounded last, in seconds. */
export type Heard = Partial<Record<Cue, number>>;

/**
 * Fast actions collapse into one answer: the pointer running over the menu is not a trill, a window that opens and
 * closes at once is not a rattle, and the greeting's own knock stands for the press that allowed it.
 */
export function mayAnswer(cue: Cue, now: number, heard: Heard): boolean {
  const since = (c: Cue) => (heard[c] === undefined ? Infinity : now - heard[c]);
  switch (cue) {
    case 'intro': case 'start': return true;
    case 'press': return since('press') >= 0.07 && since('intro') >= 0.15 && since('start') >= 0.6;
    case 'open': case 'close': return Math.min(since('open'), since('close')) >= 0.28 && since('intro') >= 0.45 && since('start') >= 0.6;
    case 'focus': return since('focus') >= 0.24 && Math.min(since('press'), since('open'), since('close')) >= 0.25 && since('intro') >= 0.9 && since('start') >= 2;
  }
}

/** Which sounding answers a new one replaces (their tails fade in a few hundredths of a second, never cut). */
export function replaces(cue: Cue, sounding: Cue): boolean {
  if (cue === 'start') return true;                                        // the phrase of the start clears the stage
  if (sounding === 'intro' || sounding === 'start') return false;          // a phrase is never cut by a small answer
  return cue === sounding || sounding === 'focus' || (cue === 'open' && sounding === 'close') || (cue === 'close' && sounding === 'open');
}

/** The page touch waits for the clasp of the press that opened it, so the two are one gesture and not two clicks. */
export function openDelay(now: number, heard: Heard): number {
  return heard.press === undefined ? 0 : Math.max(0, Math.min(0.09, 0.09 - (now - heard.press)));
}

/**
 * Does «Continue» of this save lead straight into the game? A live game is simply joined again; a finished solo / no-GM
 * game first asks who controls the heroes when its campaign allows both (GameRoute, D1-06), so there the command only
 * opens a window.
 */
export function entersDirectly(save: { mode?: string; status?: string }, modes: readonly string[] | undefined): boolean {
  if (save.status === 'active') return true;
  if (save.mode !== 'solo' && save.mode !== 'no_gm') return save.mode !== undefined;
  return modes !== undefined && !(modes.includes('solo') && modes.includes('no_gm'));
}

/** The buttons that really enter a game. Own commands carry `data-menu-launch`; the three of the game's own windows
 * (GameRoute, Lobby) are known by their test ids: «phones» only when the phones already lead (then it resumes). */
export const LAUNCH = '[data-menu-launch], [data-testid="continue-pc"], .current[data-testid="continue-phones"], [data-testid="lobby-start"]';
