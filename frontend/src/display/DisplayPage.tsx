/**
 * /display — the clean projector output of the calibration table session (Settings → Projector): black or the
 * calibration test pattern. No panels, no cursor, no GM data (the server only sends the public DTO here).
 */
import { useEffect, useState } from 'react';
import { ProjectionCanvas } from '../renderer/ProjectionCanvas';
import { useT } from '../i18n';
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
  const t = useT();
  const { state, status, ws } = useSession('display', { onOpen: report });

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
        outW={size.w}
        outH={size.h}
        style={{ width: '100vw', height: '100vh', display: 'block' }}
      />
      {status === 'offline' && <div className="display-offline" title={t('display.offline')} />}
      {!state && status !== 'offline' && <div className="display-hint">{t('display.waiting')}</div>}
    </div>
  );
}
