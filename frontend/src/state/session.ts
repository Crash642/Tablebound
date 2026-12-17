/**
 * The projection table session (calibration / blackout / test pattern) of this computer: Settings → Projector
 * (`gm`) and the projector window /display (`display`). Phones and the game use the play layer (src/game).
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import type { CommandResult, DisplayInfo, PublicState, SessionState } from '../shared/protocol';

export type ConnStatus = 'connecting' | 'online' | 'offline' | 'unauthorized';
export type Role = 'gm' | 'display';
type StateFor<R> = R extends 'gm' ? SessionState : PublicState;

/**
 * 128-bit random hex id. Uses crypto.getRandomValues, which browsers provide on plain-HTTP
 * LAN pages too; crypto.randomUUID exists only in secure contexts (audit А-01). Never Math.random.
 */
export function newId(): string {
  const b = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
}

/** Keep only the newest snapshot: a late or duplicated message must never roll the view back. */
export function newer<T extends { revision: number }>(cur: T | null, next: T): T {
  return cur && cur.revision > next.revision ? cur : next;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

type ActiveResult = { sessionId: string } | 'unauthorized' | 'offline';

/** The id of the table session of this data folder. */
async function fetchActive(): Promise<ActiveResult> {
  try {
    const res = await fetch('/api/active');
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
}

/**
 * Live subscription to the table session. The server decides what the role may see; on every (re)connect it
 * pushes a full snapshot, so reload/reconnect needs no replay.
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

  useEffect(() => {
    let stop = false;
    let timer: number | undefined;
    const resolve = async () => {
      const r = await fetchActive();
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
        // Not 'online' yet: only the first snapshot makes the screen current.
        optsRef.current.onOpen?.(ws);
      };
      ws.onmessage = (ev) => {
        if (stop) return;
        heard = Date.now();
        const msg = JSON.parse(ev.data);
        if (msg.type === 'state') {
          setState((cur) => newer(cur as never, msg.state) as StateFor<R>);
          setStatus('online');
        } else if (msg.type === 'displays') setDisplays(msg.displays);
      };
      ws.onclose = (ev) => {
        if (ev.code === 4403) {
          setStatus('unauthorized');
          return; // refused for this role: do not hammer the server
        }
        if (stop) return;
        setStatus('offline'); // keep the last good state on screen
        retry = window.setTimeout(connect, 1000);
      };
    };
    connect();
    const ping = window.setInterval(() => {
      const ws = wsRef.current;
      if (ws?.readyState !== WebSocket.OPEN) return;
      // Half-open connection (sleep, network change): no pong for two rounds -> reconnect.
      if (Date.now() - heard > 35000) {
        // A dead socket may take minutes to report onclose: drop it and reconnect now.
        ws.onclose = null;
        ws.onmessage = null;
        ws.close();
        setStatus('offline');
        window.clearTimeout(retry);
        retry = window.setTimeout(connect, 0);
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
   * Send a command. A network failure is retried with the SAME command_id, so the server applies it at most once
   * (and returns the original result).
   */
  const send = useCallback(
    async (type: string, payload: object, expectedRevision?: number): Promise<CommandResult> => {
      const sid = sidRef.current;
      const fail = (code: string, message: string): CommandResult => ({
        command_id: '', status: 'rejected', revision: -1, error: { code, message },
      });
      if (!sid) return fail('offline', 'Нет связи с сервером');
      const body = JSON.stringify({ command_id: newId(), type, payload, expected_revision: expectedRevision ?? null });
      for (let attempt = 0; ; attempt++) {
        let res: Response;
        try {
          res = await fetch(`/api/sessions/${sid}/commands`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body,
          });
        } catch {
          if (attempt >= 3) return fail('offline', 'Нет связи с сервером — команда не отправлена');
          await sleep(400 * (attempt + 1));
          continue;
        }
        if (res.status === 409) {
          const b = await res.json();
          setState((cur) => newer(cur as never, b.state) as StateFor<R>);
          return { command_id: '', status: 'rejected', revision: b.state.revision, error: b.error };
        }
        if (res.status === 401) setStatus('unauthorized');
        if (!res.ok) return fail(`http_${res.status}`, await res.text());
        return res.json();
      }
    },
    [],
  );

  return { sessionId, state, status, displays, send, ws: wsRef };
}
