import { useCallback, useEffect, useRef, useState } from 'react';
import type { CommandResult, DisplayInfo, PublicState, SessionState } from '../shared/protocol';

export type ConnStatus = 'connecting' | 'online' | 'offline';
const SESSION = 'main';

function newId(): string {
  return crypto.randomUUID().replaceAll('-', '');
}

type StateFor<R> = R extends 'gm' ? SessionState : PublicState;

/**
 * Live session subscription. The server decides what the role may see; on every
 * (re)connect it pushes a full snapshot, so reload/reconnect never needs replay.
 */
export function useSession<R extends 'gm' | 'display'>(role: R, onOpen?: (ws: WebSocket) => void) {
  const [state, setState] = useState<StateFor<R> | null>(null);
  const [status, setStatus] = useState<ConnStatus>('connecting');
  const [displays, setDisplays] = useState<DisplayInfo[]>([]);
  const wsRef = useRef<WebSocket | null>(null);
  const onOpenRef = useRef(onOpen);
  useEffect(() => {
    onOpenRef.current = onOpen;
  });

  useEffect(() => {
    let stop = false;
    let retry: number | undefined;
    const connect = () => {
      const proto = location.protocol === 'https:' ? 'wss' : 'ws';
      const ws = new WebSocket(`${proto}://${location.host}/ws/sessions/${SESSION}?role=${role}`);
      wsRef.current = ws;
      setStatus('connecting');
      ws.onopen = () => {
        setStatus('online');
        onOpenRef.current?.(ws);
      };
      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data);
        if (msg.type === 'state') setState(msg.state);
        else if (msg.type === 'displays') setDisplays(msg.displays);
      };
      ws.onclose = () => {
        setStatus('offline'); // keep last good state on screen
        if (!stop) retry = window.setTimeout(connect, 1000);
      };
    };
    connect();
    const ping = window.setInterval(() => {
      if (wsRef.current?.readyState === WebSocket.OPEN) wsRef.current.send('{"type":"ping"}');
    }, 15000);
    return () => {
      stop = true;
      window.clearTimeout(retry);
      window.clearInterval(ping);
      wsRef.current?.close();
    };
  }, [role]);

  const send = useCallback(async (type: string, payload: object): Promise<CommandResult> => {
    const res = await fetch(`/api/sessions/${SESSION}/commands`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ command_id: newId(), type, payload }),
    });
    if (res.status === 409) {
      const body = await res.json();
      setState(body.state);
      return { command_id: '', status: 'rejected', revision: body.state.revision, error: body.error };
    }
    if (!res.ok)
      return { command_id: '', status: 'rejected', revision: -1, error: { code: `http_${res.status}`, message: await res.text() } };
    return res.json();
  }, []);

  return { state, status, displays, send, ws: wsRef };
}
