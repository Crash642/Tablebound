/** B5.4: the finished sound of a campaign as the server tells a screen of this computer (backend/app/game/stage.py, soundpack.py). */
export interface Take { a: string; /** ms before its attack */ on: number; s: number }
export interface Layer { bus: 'sfx' | 'music' | 'ambience' | 'control'; key: string; use?: Take[]; delay?: number; /** dB */ gain?: number }
export interface Track { key: string; a: string; s: number; /** ms */ fade: number; /** samples at 24 kHz: it goes round here */ end?: number; /** the rule that brought it */ of?: string; gain?: number }
export interface LineSound {
  at: number; from: 'show' | 'line' | 'voice' | 'after'; cue?: string; lead?: number; contact?: boolean; once?: boolean; stay?: boolean;
  name: string; layers?: Layer[]; music?: Track; stop?: string;
}
export interface StateSound { name: string; does: 'loop' | 'enter' | 'leave'; layers: Layer[]; gain?: number; every?: number; shift?: number }
export interface SignSound { id: string; name: string; layers: Layer[] }
/** `view.sound`: what is heard where the party stands. `silent`: a set is on, but it is not of this game. */
export interface SoundView {
  pack: string; silent: boolean;
  beds?: Track[]; states?: StateSound[]; signs?: SignSound[]; music?: Track; hush?: boolean; fight?: string; ground?: Record<string, string>;
}
export interface Say { gain: number; s: number }
/** `GET /api/v2/play/{pid}/sound` */
export interface Common { pack: string | null; codes?: Record<string, Record<string, Layer[] | null>>; duck?: { music_db: number; ambience_db: number; attack_ms: number; release_ms: number } }
/** the server's word: whether this window is the one that sounds, whether another one is, and what has been told already */
export interface SoundWord { type: 'sound'; mine: boolean; taken: boolean; said: string[] }
export interface Levels { master?: number; music?: number; ambience?: number; sfx?: number; voice?: number; muted?: boolean }
export type Bus = 'voice' | 'music' | 'ambience' | 'sfx' | 'far';
