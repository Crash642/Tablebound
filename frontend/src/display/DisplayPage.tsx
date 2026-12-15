/**
 * /display — the clean projector output. No panels, no cursor, no GM data
 * (the server only ever sends the public DTO and public dice to this role).
 */
import { useEffect, useState } from 'react';
import { ProjectionCanvas } from '../renderer/ProjectionCanvas';
import { useDiceTray } from '../renderer/useDiceTray';
import { useSession } from '../state/session';

function deviceSize() {
  const dpr = window.devicePixelRatio || 1;
  return { w: Math.round(window.innerWidth * dpr), h: Math.round(window.innerHeight * dpr), dpr };
}

function report(ws: WebSocket) {
  const s = deviceSize();
  ws.send(JSON.stringify({ type: 'display_info', width: s.w, height: s.h, dpr: s.dpr, label: 'display' }));
}

export function DisplayPage() {
  const [size, setSize] = useState(deviceSize);
  const tray = useDiceTray();
  const { state, status, ws, sessionId } = useSession('display', {
    onOpen: report,
    // `state` is read when the message arrives (after render), i.e. the latest snapshot.
    onLive: (m) => m.type === 'dice' && tray.add(m.roll, state?.dice),
  });
  const blackout = state?.blackout ?? true;
  const { clear } = tray;
  useEffect(() => {
    if (blackout) clear(); // blackout wins: dice never reappear after it is lifted
  }, [blackout, clear]);
  useEffect(() => {
    clear(); // another campaign: rolls of the previous one never finish on this table (audit А-04)
  }, [sessionId, clear]);

  useEffect(() => {
    const onResize = () => {
      setSize(deviceSize());
      if (ws.current?.readyState === WebSocket.OPEN) report(ws.current);
    };
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [ws]);

  return (
    <div
      className="display-root"
      onDoubleClick={() => (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen())}
    >
      <ProjectionCanvas
        state={state}
        sessionId={sessionId}
        rolls={tray.rolls}
        outW={size.w}
        outH={size.h}
        style={{ width: '100vw', height: '100vh', display: 'block' }}
      />
      {status === 'offline' && <div className="display-offline" title="Нет связи с сервером; показано последнее состояние" />}
      {!state && status !== 'offline' && <div className="display-hint">Ожидание пульта ведущего…</div>}
    </div>
  );
}
