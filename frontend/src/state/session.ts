import { useCallback, useEffect, useRef, useState } from 'react';
import type {
  CommandResult, DisplayInfo, LiveMessage, PlayerState, PublicState, RemoteState, SessionState,
} from '../shared/protocol';

export type ConnStatus = 'connecting' | 'online' | 'offline' | 'unauthorized';
export type Role = 'gm' | 'display' | 'remote' | 'player';
type StateFor<R> = R extends 'gm' ? SessionState
  : R extends 'remote' ? RemoteState
  : R extends 'player' ? PlayerState
  : PublicState;

const TOKEN_KEY = 'tabletop.remote.token';

/**
 * 128-bit random hex id. Uses crypto.getRandomValues, which browsers provide on plain-HTTP
 * LAN pages too; crypto.randomUUID exists only in secure contexts, so the phone remote
 * served over http://192.168.x.y could not send any command (audit А-01). Never Math.random.
 */
export function newId(): string {
  const b = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
}

export const remoteToken = {
  get: (): string | null => localStorage.getItem(TOKEN_KEY),
  set: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

/** fetch with the device token for the remote role (never put tokens into URLs). */
export function apiFetch(path: string, init: RequestInit = {}, withToken = false): Promise<Response> {
  const headers = new Headers(init.headers);
  const t = withToken ? remoteToken.get() : null;
  if (t) headers.set('Authorization', `Bearer ${t}`);
  return fetch(path, { ...init, headers });
}

/** Keep only the newest snapshot: a late or duplicated message must never roll the view back. */
export function newer<T extends { revision: number }>(cur: T | null, next: T): T {
  return cur && cur.revision > next.revision ? cur : next;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export type ActiveResult = { sessionId: string } | 'unauthorized' | 'offline';

/** Which campaign is active right now (for the remote: also checks the device token). */
export async function fetchActive(role: Role): Promise<ActiveResult> {
  try {
    const res = role === 'remote' ? await apiFetch('/api/remote/me', {}, true) : await fetch('/api/active');
    if (res.status === 401 || res.status === 403) return 'unauthorized';
    if (!res.ok) return 'offline';
    const body = await res.json();
    return typeof body.session_id === 'string' ? { sessionId: body.session_id } : 'offline';
  } catch {
    return 'offline';
  }
}

interface Options {
  onOpen?: (ws: WebSocket) => void;
  onLive?: (m: LiveMessage) => void;
}

/**
 * Live subscription to the ACTIVE campaign. The server decides what the role may see; on
 * every (re)connect it pushes a full snapshot, so reload/reconnect needs no replay — and
 * ephemeral messages (dice, event notices) are never re-sent.
 */
export function useSession<R extends Role>(role: R, opts: Options = {}) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [state, setState] = useState<StateFor<R> | null>(null);
  const [status, setStatus] = useState<ConnStatus>('connecting');
  const [displays, setDisplays] = useState<DisplayInfo[]>([]);
  const wsRef = useRef<WebSocket | null>(null);
  const optsRef = useRef(opts);
  const sidRef = useRef<string | null>(null);
  useEffect(() => {
    optsRef.current = opts;
  });

  // Resolve which campaign is active (and, for the remote, that the token is still valid).
  useEffect(() => {
    let stop = false;
    let timer: number | undefined;
    const resolve = async () => {
      const r = await fetchActive(role);
      if (stop) return;
      if (r === 'unauthorized') setStatus('unauthorized');
      else if (r === 'offline') {
        setStatus('offline');
        timer = window.setTimeout(resolve, 1000);
      } else setSessionId(r.sessionId);
    };
    resolve();
    return () => {
      stop = true;
      window.clearTimeout(timer);
    };
  }, [role]);

  useEffect(() => {
    if (!sessionId) return;
    sidRef.current = sessionId;
    setState(null);
    let stop = false;
    let retry: number | undefined;
    let heard = Date.now(); // last message from the server: a silent socket is a dead one
    const connect = () => {
      const proto = location.protocol === 'https:' ? 'wss' : 'ws';
      const ws = new WebSocket(`${proto}://${location.host}/ws/sessions/${sessionId}?role=${role}`);
      wsRef.current = ws;
      setStatus('connecting');
      ws.onopen = () => {
        heard = Date.now();
        if (role === 'remote') ws.send(JSON.stringify({ type: 'auth', token: remoteToken.get() ?? '' }));
        // Not 'online' yet: only the first authorized snapshot makes the screen current (MOBILE-01).
        optsRef.current.onOpen?.(ws);
      };
      ws.onmessage = (ev) => {
        if (stop || sidRef.current !== sessionId) return; // late message of a campaign we already left
        heard = Date.now();
        const msg = JSON.parse(ev.data);
        if (msg.type === 'state') {
          setState((cur) => newer(cur as never, msg.state) as StateFor<R>);
          setStatus('online');
        }
        else if (msg.type === 'displays') setDisplays(msg.displays);
        else if (msg.type === 'active_changed') {
          stop = true;
          ws.close();
          setSessionId(msg.session_id);
        } else if (msg.type === 'dice' || msg.type === 'event_executed') optsRef.current.onLive?.(msg);
      };
      ws.onclose = (ev) => {
        if (ev.code === 4401) {
          setStatus('unauthorized');
          return; // token revoked or invalid: do not hammer the server
        }
        if (stop) return;
        setStatus('offline'); // keep the last good state on screen
        retry = window.setTimeout(reconnect, 1000);
      };
    };
    // The GM may have switched campaigns while this window was cut off; active_changed was
    // missed, so ask again before reconnecting instead of reusing the old id (audit А-04).
    const reconnect = async () => {
      const r = await fetchActive(role);
      if (stop) return;
      if (r === 'unauthorized') setStatus('unauthorized');
      else if (r === 'offline') retry = window.setTimeout(reconnect, 1000);
      else if (r.sessionId !== sessionId) {
        stop = true;
        setSessionId(r.sessionId);
      } else connect();
    };
    connect();
    const ping = window.setInterval(() => {
      const ws = wsRef.current;
      if (ws?.readyState !== WebSocket.OPEN) return;
      // Half-open connection (phone asleep, Wi-Fi changed): no pong for two rounds -> reconnect.
      if (Date.now() - heard > 35000) {
        // A dead socket may take minutes to report onclose: drop it and reconnect now.
        ws.onclose = null;
        ws.onmessage = null;
        ws.close();
        setStatus('offline');
        window.clearTimeout(retry);
        retry = window.setTimeout(reconnect, 0);
      } else ws.send('{"type":"ping"}');
    }, 15000);
    return () => {
      stop = true;
      window.clearTimeout(retry);
      window.clearInterval(ping);
      wsRef.current?.close();
    };
  }, [role, sessionId]);

  /**
   * Send a command. A network failure is retried with the SAME command_id, so the server
   * applies it at most once (and returns the original result, e.g. the same dice values).
   */
  const send = useCallback(
    async (type: string, payload: object, expectedRevision?: number): Promise<CommandResult> => {
      const sid = sidRef.current;
      const current = () => sidRef.current === sid; // answers for a campaign we left are dropped
      const fail = (code: string, message: string): CommandResult => ({
        command_id: '', status: 'rejected', revision: -1, error: { code, message },
      });
      if (!sid) return fail('offline', 'Нет связи с сервером');
      const body = JSON.stringify({ command_id: newId(), type, payload, expected_revision: expectedRevision ?? null });
      for (let attempt = 0; ; attempt++) {
        let res: Response;
        try {
          res = await apiFetch(`/api/sessions/${sid}/commands`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body,
          }, role === 'remote');
        } catch {
          if (attempt >= 3) return fail('offline', 'Нет связи с сервером — команда не отправлена');
          await sleep(400 * (attempt + 1));
          if (!current()) return fail('campaign_changed', 'Кампания сменилась — команда не отправлена');
          continue;
        }
        if (res.status === 409) {
          const b = await res.json();
          // The player screen commands as the loopback GM; a 409 snapshot is the GM view, not ours.
          if (current() && role !== 'player') setState((cur) => newer(cur as never, b.state) as StateFor<R>);
          return { command_id: '', status: 'rejected', revision: b.state.revision, error: b.error };
        }
        if (res.status === 401) setStatus('unauthorized');
        if (!res.ok) return fail(`http_${res.status}`, await res.text());
        return res.json();
      }
    },
    [role],
  );

  return { sessionId, state, status, displays, send, ws: wsRef };
}
