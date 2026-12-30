/**
 * One live playthrough for a play screen: the role-filtered view pushed by the server (WS play-1, REST
 * `/view` as the fallback for screens allowed to poll), the lobby while it exists, a command function
 * that goes through `sendCommand`, the log entries this audience received (pushes + command answers;
 * the view itself carries no history) and the live status. A view is replaced only by a newer or equal
 * revision, so out-of-order answers never roll it back.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import type { ApiError } from '../api/http';
import { lobby as lobbyApi, play, sendCommand, subscribe, type LiveStatus, type Lobby, type Say, type SharedMap } from './api';
import { tellRefused } from './sound/bus';
import type { SoundWord } from './sound/types';
import type { CommandResult, GameView, LogEntry, StateResponse } from './types';

export interface GameHandle {
  data: StateResponse | null;
  lobby: Lobby | null;
  /** 'missing' = the playthrough has no lobby (created directly or by a Workshop test): play it as is. */
  lobbyState: 'unknown' | 'present' | 'missing' | 'error';
  lobbyError: ApiError | null;
  hello: { role: string; device_id: string | null; seat_id: string | null } | null;
  error: ApiError | null;
  live: LiveStatus;
  logs: LogEntry[];
  /** F09: the server's log cursor (newest seq it delivered) and how many times the seq numbers started over */
  logCursor: { seq: number | null; epoch: number };
  /** the shared maps open now, by the last word of the server (a hero's phone); it comes again with every connection */
  maps: SharedMap[];
  /** entries up to this one were told by a view that came without its log (the REST fallback) */
  told: number;
  /** speak on the live connection; null while there is none */
  say: Say | null;
  /** B5.4: the server's last word about which window of this game sounds */
  sound: SoundWord | null;
  busy: boolean;
  lastError: { code: string; message: string } | null;
  refresh: () => Promise<boolean>;
  refreshLobby: () => Promise<void>;
  command: (type: string, payload?: Record<string, unknown>) => Promise<CommandResult | null>;
  clearError: () => void;
}

/** A running game with progress of its own (a Workshop test is thrown away, a closed game only looked at). */
export const isLive = (g: GameHandle) => g.data?.status === 'active' && !g.data.test;

const MAX_LOGS = 300;
const NO_MAPS: SharedMap[] = [];

/** U5: the circumstances a refusal was about. Once any of them changes (the turn, the scene, the open conversation or
 * its step, a pause, a roll, the end), the old refusal says nothing true any more and goes away by itself. */
export function contextKey(v: GameView | null | undefined): string {
  if (!v) return '';
  const d = v.world?.dialogue;
  return [v.scene?.id, v.round, v.turn.side, v.turn.active, v.turn.acted ? 1 : 0, d ? `${d.session}:${d.step}:${d.party?.voted.length ?? ''}` : '',
    v.pause?.id ?? '', v.pending?.check ?? '', v.combat ? 1 : 0, v.outcome ?? ''].join('|');
}

/** Whether this voice may simply be sent again: the same question to the party is still open. */
export function sameVote(v: GameView | null | undefined, type: string, payload: Record<string, unknown>): boolean {
  const d = v?.world?.dialogue;
  return type === 'dialogue_choose' && d?.party?.mode === 'vote' && !d.party.dispute && d.session === payload.session && Number(d.step) === Number(payload.step);
}

/** Two phones answer in the same moment and the second one missed only the news of the first: the same answer may go
 * again while what it names is still open and still waits for this very hero. «Read» belongs to one pause and «agreed»
 * to one proposal, so words that came meanwhile are never closed by it. */
export function sameAnswer(v: GameView | null | undefined, type: string, payload: Record<string, unknown>): boolean {
  if (type !== 'ack') return sameVote(v, type, payload);
  const p = v?.pause;
  if (!p || p.id !== payload.pause || !p.awaiting.includes(String(payload.hero ?? 'gm'))) return false;
  return p.kind !== 'transition' || (p.proposal ?? p.data?.proposal) === payload.proposal;
}

export function useGame(pid: string | null, opts: { as?: 'pc' | 'display'; noPoll?: boolean } = {}): GameHandle {
  const [data, setData] = useState<StateResponse | null>(null);
  const [lb, setLobbyRaw] = useState<Lobby | null>(null);
  const [lobbyState, setLobbyState] = useState<GameHandle['lobbyState']>('unknown');
  const [lobbyError, setLobbyError] = useState<ApiError | null>(null);
  const setLobby = useCallback((l: Lobby | null) => {
    setLobbyRaw(l);
    if (l) {
      setLobbyState('present');
      setLobbyError(null);
    }
  }, []);
  const testRef = useRef(false);
  const [hello, setHello] = useState<GameHandle['hello']>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [live, setLive] = useState<LiveStatus>('connecting');
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [logCursor, setLogCursor] = useState<{ seq: number | null; epoch: number }>({ seq: null, epoch: 0 });
  const [maps, setMaps] = useState<SharedMap[]>(NO_MAPS);
  const [told, setTold] = useState(0);
  const blind = useRef(false);                        // a view was accepted without its log …
  const line = useRef(false);                         // … while there was no live connection to bring that log
  const [say, setSay] = useState<Say | null>(null);
  const [sound, setSound] = useState<SoundWord | null>(null);
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const [lastError, setLastErrorRaw] = useState<{ code: string; message: string } | null>(null);
  const revRef = useRef(-1);
  const pidRef = useRef(pid);
  const ctxRef = useRef('');                          // contextKey of the newest accepted view
  const errCtx = useRef<string | null>(null);         // … and of the moment the shown refusal came
  const batchRef = useRef(0);                         // U2: deliveries of log entries, numbered
  const setLastError = useCallback((e: { code: string; message: string } | null) => {
    errCtx.current = e ? ctxRef.current : null;
    setLastErrorRaw(e);
  }, []);

  const accept = useCallback((s: StateResponse) => {
    if (s.id !== pidRef.current) return;
    if (s.revision < revRef.current) return;
    revRef.current = s.revision;
    if (s.test) testRef.current = true;
    ctxRef.current = contextKey(s.state);
    if (errCtx.current !== null && errCtx.current !== ctxRef.current) setLastError(null);
    setData(testRef.current && !s.test ? { ...s, test: true } : s);
    setError(null);
  }, [setLastError]);

  const addLogs = useCallback((entries: LogEntry[] | undefined) => {
    if (!entries?.length) return;
    const batch = ++batchRef.current;
    setLogs((old) => {
      const seen = new Set(old.map((e) => `${e.seq}:${e.kind}`));
      // what a command's own answer and its push both carry belongs to the one that came first
      // (B5.4: and one that stands twice in the same packet is one)
      const add = entries.filter((e) => !seen.has(`${e.seq}:${e.kind}`) && !!seen.add(`${e.seq}:${e.kind}`)).map((e) => ({ ...e, batch }));
      return add.length ? [...old, ...add].sort((a, b) => a.seq - b.seq).slice(-MAX_LOGS) : old;
    });
  }, []);

  /** false when the computer could not be reached at all (no HTTP answer): the live status says «offline» */
  const refresh = useCallback(async (): Promise<boolean> => {
    const id = pidRef.current;
    if (!id || opts.noPoll) return true;
    try {
      const s = await play.state(id);
      if (s.revision > revRef.current && !line.current) blind.current = true;
      accept(s);
      return true;
    } catch (e) {
      setError(e as ApiError);
      return Boolean((e as ApiError).status);
    }
  }, [accept, opts.noPoll]);

  const refreshLobby = useCallback(async () => {
    const id = pidRef.current;
    if (!id || opts.noPoll) return;
    try {
      setLobby(await lobbyApi.get(id));
    } catch (e) {
      const err = e as ApiError;
      setLobbyRaw(null);
      if (err.status === 404) {
        setLobbyState('missing');
        setLobbyError(null);
      } else {
        setLobbyState('error');
        setLobbyError(err);
      }
    }
  }, [opts.noPoll, setLobby]);

  useEffect(() => {
    pidRef.current = pid;
    revRef.current = -1;
    testRef.current = false;
    ctxRef.current = '';
    setLastError(null);
    setData(null);
    setLobbyRaw(null);
    setLobbyState('unknown');
    setLobbyError(null);
    setLogs([]);
    setLogCursor({ seq: null, epoch: 0 });
    setMaps(NO_MAPS);
    setTold(0);
    blind.current = line.current = false;
    setSay(null);
    setSound(null);
    if (!pid) return;
    void refresh();
    return subscribe(pid, {
      as: opts.as,
      onStatus: setLive,
      onLine: (f) => {
        line.current = !!f;
        setSay(() => f);
      },
      poll: opts.noPoll ? undefined : () => {
        void refreshLobby();
        return refresh();
      },
      onMessage: (m) => {
        if (m.type === 'hello') setHello({ role: m.role, device_id: m.device_id, seat_id: m.seat_id });
        else if (m.type === 'view') {
          // F09: after a resume the seq numbers start over — the seq:kind dedupe would drop the new entries
          if (m.log_reset) setLogs([]);
          if (m.log_reset || typeof m.log_seq === 'number') {
            setLogCursor((c) => ({ seq: typeof m.log_seq === 'number' ? m.log_seq : c.seq, epoch: m.log_reset ? c.epoch + 1 : c.epoch }));
          }
          if (m.log_reset) setTold(0);
          if (blind.current && typeof m.log_seq === 'number') {
            blind.current = false;
            setTold(m.log_seq);
          }
          addLogs(m.log);
          accept({ id: pid, mode: m.view?.mode ?? '', test: false, status: m.status, revision: m.revision, state: m.view, campaign_id: '', campaign_version: 0 });
        } else if (m.type === 'lobby') setLobby(m.lobby);
        else if (m.type === 'stage') setMaps(m.maps);
        else if (m.type === 'sound') setSound(m);
        else if (m.type === 'error') setError(Object.assign(new Error(m.error.message), { code: m.error.code, status: 0, params: {}, missing: false, body: m }) as unknown as ApiError);
      },
    });
  }, [pid, opts.as, opts.noPoll, refresh, refreshLobby, accept, addLogs, setLobby, setLastError]);

  const command = useCallback(async (type: string, payload: Record<string, unknown> = {}) => {
    const id = pidRef.current;
    if (!id) return null;
    // one command in flight per screen (C-FTS-15): a double click or a second button pressed before the answer is
    // dropped instead of racing the first with the same revision; `busy` stays true until the last answer
    if (inFlight.current) return null;
    inFlight.current = true;
    setBusy(true);
    setLastError(null);
    try {
      let out = await sendCommand(id, type, payload, () => Math.max(0, revRef.current), accept);
      // two phones give their voices or say «read» at the same moment: the second one missed only the news of the first — the
      // question is still the same, so the same answer is sent again (once decided, or in any other talk, the refusal is shown)
      for (let n = 0; n < 3 && out.error?.code === 'stale_revision' && sameAnswer(out.fresh?.state, type, payload); n++) {
        out = await sendCommand(id, type, payload, () => Math.max(0, revRef.current), accept);
      }
      if (out.error) {
        setLastError({ code: out.error.code, message: out.error.message });
        tellRefused();
        return null;
      }
      const r = out.result!;
      addLogs(r.log);
      if (r.status === 'rejected') { setLastError(r.error ?? { code: 'rejected', message: '' }); tellRefused(); }
      if (r.revision > revRef.current) await refresh();
      return r;
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }, [accept, addLogs, refresh, setLastError]);

  return { data, lobby: lb, lobbyState, lobbyError, hello, error, live, logs, logCursor, maps, told, say, sound, busy, lastError, refresh, refreshLobby, command, clearError: () => setLastError(null) };
}
