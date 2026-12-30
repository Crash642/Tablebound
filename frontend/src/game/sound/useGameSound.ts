/**
 * B5.4: the finished sound of a game on a screen of this computer: the shared field or the window of the table. It exists only when the
 * server gives the view a set (`view.sound`); every other game keeps what it had (useNarrationVoice, useSpoonScore, sfx).
 *
 * - the page unlocks its output with the first touch and tells the server that it can sound; the server names one window of the game;
 * - the line it hears is the line this page shows: after the dice, a private talk never;
 * - what comes of a line goes to the words on the table (spoken.ts).
 */
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { api } from '../../api/http';
import { PLAY } from '../api';
import { useAfterDice, useDiceBusy, useRollStage, useShownLogs } from '../rollStage';
import { onHold } from '../hold';
import { playsHere, type SoundWindow } from '../sfx';
import { loadTableSettings } from '../settings';
import { tellVoice } from '../spoken';
import type { GameView, LogEntry } from '../types';
import type { GameHandle } from '../useGame';
import { listen, sceneNow } from './bus';
import { Director, type LineNow } from './director';
import { Engine } from './engine';
import { watchLevels, type Set as Setting } from './levels';
import type { Common, LineSound, Say } from './types';

const GESTURES = ['pointerdown', 'keydown', 'touchend'] as const;
/** One output for a page, whatever it shows. */
let engine: Engine | null = null;
const awake = new Set<() => void>();
function output(): Engine {
  if (engine) return engine;
  engine = new Engine();
  engine.onState = () => { for (const f of awake) f(); };
  return engine;
}
const able = () => !!engine?.able;
const onAble = (f: () => void) => { awake.add(f); return () => { awake.delete(f); }; };

interface Told { play: string; audio?: string | null; say?: Say; sounds?: LineSound[]; text?: string }
/** The one line this page says now, as useSpeechLine has it: an open story text, the talk, the last thing told in passing. */
function useLine(view: GameView | null | undefined, logs: LogEntry[]): LineNow | null {
  const pid = view?.id ?? '', pause = view?.pause?.kind === 'narrative' ? view.pause : null, dice = useDiceBusy(logs);
  const { told: talk } = useAfterDice(view?.world?.dialogue ?? null, logs);
  const seen = useRef<{ pid: string; top: number } | null>(null), [passing, setPassing] = useState<LineNow | null>(null);
  const top = logs.reduce((m, e) => Math.max(m, e.seq), 0), busy = !!pause || !!talk;
  useEffect(() => {
    const was = seen.current;
    seen.current = { pid, top };
    if (!was || was.pid !== pid || top < was.top) { setPassing(null); return; }
    const last = logs.filter((e) => e.seq > was.top && e.kind === 'narrate' && typeof e.data.play === 'string').at(-1);
    if (!last || busy) return;
    const { play, audio, say, sounds, text } = last.data as unknown as Told;
    setPassing({ play, key: `say:${last.seq}`, audio, say, sounds, text });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pid, top]);
  const [was, setWas] = useState(busy);
  if (was !== busy) { setWas(busy); if (busy && passing) setPassing(null); }
  return useMemo(() => {
    if (pause) {
      const p = pause;
      return dice || !p.play ? null : { play: p.play, key: `pause:${p.id}:${p.text_id ?? ''}`, audio: p.audio, say: p.say, sounds: p.sounds, cues: p.cues, text: p.text };
    }
    if (talk) {
      const d = talk;
      return d.private || !d.play ? null : { play: d.play, key: `dlg:${d.session}:${d.step}`, audio: d.audio, say: d.say, sounds: d.sounds, cues: d.cues, text: d.text ?? undefined };
    }
    return passing;
  }, [pause, talk, dice, passing]);
}

/** Are the words read aloud here: without a master, as the lobby has it; a game that was never asked reads them when it has the voices. */
export function voicedIn(view: GameView | null | undefined, mode: string | undefined, pid: string): boolean {
  if (mode !== 'solo' && mode !== 'no_gm') return false;
  return (view?.table?.voice ?? loadTableSettings(pid).voice ?? (view?.sound && !view.sound.silent ? 'voice' : 'text')) === 'voice';
}

/** Answers whether this game has a set of its own: then the page's older sounds are silent. */
export function useGameSound(g: GameHandle, view: GameView | null | undefined, where: SoundWindow, voiced: boolean): boolean {
  const on = !!view?.sound, pid = view?.id ?? '', logs = useShownLogs(g.logs), line = useLine(view, g.logs), stage = useRollStage();
  const [director, setDirector] = useState<Director | null>(null), [set, setSet] = useState<Setting | null>(null), epoch = g.logCursor.epoch;
  const free = useSyncExternalStore(onAble, able), send = useRef(g.say);
  useEffect(() => { send.current = g.say; }, [g.say]);

  useEffect(() => {
    if (!on || !pid) return undefined;
    const e = output(), d = new Director(e, {
      now: () => performance.now(), later: (fn, ms) => window.setTimeout(fn, ms), never: (id) => window.clearTimeout(id),
      send: (m) => send.current?.(m), tell: (key, voice) => tellVoice(pid, key, voice),
    });
    setDirector(d);
    d.setScene(sceneNow());
    const off = [listen({ scene: (h) => d.setScene(h), deeds: (list) => d.tellDeeds(list), refused: () => d.refused() }), onHold(pid, (x) => d.hold(x)),
      watchLevels((s) => { setSet(s); d.setLevels(s); })];
    let live = true;
    void api.get<Common>(`${PLAY}/${encodeURIComponent(pid)}/sound`).then((c) => { if (live) d.setCommon(c); }, (x: unknown) => console.warn('common sounds', x));
    // a browser gives the sound only to a hand; the first touch of any kind is enough, and so is a page allowed to sound by itself
    const touch = () => e.open();
    for (const x of GESTURES) window.addEventListener(x, touch, { passive: true });
    e.open();
    const w = window as unknown as { __tbSound?: unknown };
    w.__tbSound = { notes: e.notes, report: () => ({ ...e.report(), ...d.report() }), record: (x: boolean) => e.record(x) };
    return () => {
      live = false;
      for (const f of off) f();
      for (const x of GESTURES) window.removeEventListener(x, touch);
      d.dispose();
      setDirector(null);
    };
  }, [on, pid]);

  // the window that the settings name says that it can; the server answers who does
  const can = on && !!set && free && playsHere(where, set.output), say = g.say;
  useEffect(() => { if (on && set) say?.({ type: 'sound', can }); }, [on, set !== null, can, say]);       // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (director && g.sound) director.hear(g.sound); }, [director, g.sound]);
  useEffect(() => { if (director && view) director.update(view, line, logs, { epoch, voiced }); }, [director, view, line, logs, epoch, voiced]);
  // the dice of the shared map
  const cur = stage.slots.at(-1), rolls = cur && !cur.line && !cur.landed ? cur : null;
  useEffect(() => {
    if (!director || !rolls || rolls.due - rolls.from < 100) return;
    const n = g.logs.find((e) => e.seq === rolls.seq)?.data.faces;
    director.dice(rolls.seq, Array.isArray(n) ? n.length : 2, rolls.due - rolls.from);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [director, rolls?.seq]);
  return on;
}
