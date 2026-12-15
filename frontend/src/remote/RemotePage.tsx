/**
 * /remote — the GM's phone remote (opened over LAN from the pairing QR code).
 * It receives only the remote view: stage, allowed events, blackout. No map data.
 */
import { useCallback, useEffect, useState } from 'react';
import { DiceRoller, RollLine } from '../shared/DiceRoller';
import type { LiveMessage, RemoteState, RollResult } from '../shared/protocol';
import { apiFetch, remoteToken, useSession } from '../state/session';

function deviceName(): string {
  const ua = navigator.userAgent;
  if (/iPhone/.test(ua)) return 'iPhone';
  if (/iPad/.test(ua)) return 'iPad';
  if (/Android/.test(ua)) return 'Android';
  return 'Телефон';
}

export function RemotePage() {
  const [token, setToken] = useState<string | null>(() => remoteToken.get());
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const m = /pair=([A-Za-z0-9_-]+)/.exec(location.hash);
    if (!m) return;
    history.replaceState(null, '', location.pathname); // the code is one-time; don't keep it in the address bar
    fetch('/api/remote/pair', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ code: m[1], name: deviceName() }) })
      .then(async (r) => {
        const b = await r.json().catch(() => null);
        if (!r.ok) throw new Error(b?.error?.message ?? 'Не удалось подключиться');
        remoteToken.set(b.token);
        setToken(b.token);
        setError(null);
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  if (!token) {
    return (
      <div className="remote remote-empty">
        <h2>Пульт ведущего</h2>
        {error && <p className="warn-text" data-testid="remote-error">{error}</p>}
        <p>Откройте на компьютере «Телефон» → «Показать QR-код» и отсканируйте код камерой телефона.</p>
      </div>
    );
  }
  return <RemoteConsole onUnpaired={() => { remoteToken.clear(); setToken(null); setError('Этот телефон отключён ведущим. Отсканируйте новый QR-код.'); }} />;
}

function RemoteConsole({ onUnpaired }: { onUnpaired: () => void }) {
  const [rolls, setRolls] = useState<RollResult[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const onLive = useCallback((m: LiveMessage) => {
    if (m.type === 'dice') setRolls((cur) => (cur.some((r) => r.id === m.roll.id) ? cur : [m.roll, ...cur].slice(0, 8)));
    else setNote(`Выполнено: ${m.name}`);
  }, []);
  const { state, status, send, sessionId } = useSession('remote', { onLive });

  useEffect(() => {
    if (status === 'unauthorized') onUnpaired();
  }, [status, onUnpaired]);
  // A new campaign starts clean (MOBILE-02): reset while rendering the switch, not after it.
  const [rollsFor, setRollsFor] = useState(sessionId);
  if (rollsFor !== sessionId) {
    setRollsFor(sessionId);
    setRolls([]);
    setNote(null);
  }
  useEffect(() => { // a late history answer of the previous campaign is aborted and dropped
    if (!sessionId) return;
    const ctl = new AbortController();
    apiFetch(`/api/sessions/${sessionId}/dice?limit=8`, { signal: ctl.signal }, true).then((r) => r.json()).then(
      (b: { rolls: RollResult[] }) => {
        if (ctl.signal.aborted) return;
        setRolls((live) => { // rolls that arrived live meanwhile stay; one entry per roll id
          const ids = new Set(live.map((r) => r.id));
          return [...live, ...b.rolls.filter((r) => !ids.has(r.id))].slice(0, 8);
        });
      },
      () => {},
    );
    return () => ctl.abort();
  }, [sessionId]);
  useEffect(() => {
    if (!note) return;
    const t = window.setTimeout(() => setNote(null), 4000);
    return () => window.clearTimeout(t);
  }, [note]);

  if (!state) return <div className="remote remote-empty">{status === 'offline' ? 'Нет связи с компьютером ведущего…' : 'Подключение…'}</div>;
  const s: RemoteState = state;
  const act = async (type: string, payload: object, confirmText?: string) => {
    if (confirmText && !window.confirm(confirmText)) return;
    const r = await send(type, payload);
    if (r.status !== 'committed') setNote(r.error?.message ?? 'Не выполнено');
  };

  return (
    <div className="remote">
      <header className="remote-bar">
        <strong>{s.campaign}</strong>
        <span className={`pill ${status}`}>{status === 'online' ? 'связь есть' : status === 'connecting' ? 'подключение…' : 'нет связи'}</span>
      </header>
      {status !== 'online' && (
        <p className="remote-stale" role="status" data-testid="remote-stale">
          Показано последнее известное состояние. Управление недоступно до восстановления связи.
        </p>
      )}
      {/* Controls act only on a current, authorized snapshot (audit MOBILE-01). */}
      <fieldset className="remote-controls" disabled={status !== 'online'}>
      <button className={`blackout-big ${s.blackout ? 'on' : ''}`} data-testid="remote-blackout"
        onClick={() => act('blackout.set', { on: !s.blackout }, s.blackout ? 'Показать стол игрокам?' : undefined)}>
        {s.blackout ? 'Стол затемнён — показать' : 'Затемнить стол'}
      </button>
      <section>
        <h3>Этап</h3>
        <p className="current-beat" data-testid="remote-beat">{s.current_beat?.name ?? 'Не начат'}</p>
        {s.transitions.map((b) => (
          <button key={b.id} className="wide" onClick={() => act('story.advance', { from_beat_id: s.current_beat?.id ?? null, to_beat_id: b.id }, `Перейти: «${b.name}»?`)}
            data-testid={`remote-go-${b.id}`}>→ {b.name}</button>
        ))}
      </section>
      <section>
        <h3>События</h3>
        {s.events.filter((e) => e.status !== 'unavailable').length === 0 && <p className="hint">Сейчас доступных событий нет.</p>}
        {s.events.filter((e) => e.status !== 'unavailable').map((e) => (
          <button key={e.id} className="wide" disabled={e.status === 'done'} data-testid={`remote-ev-${e.id}`}
            onClick={() => act('event.trigger', { event_id: e.id }, e.confirm || e.consequential ? `Выполнить «${e.name}»?` : undefined)}>
            {e.name}{e.status === 'done' && ' ✓'}
          </button>
        ))}
      </section>
      <section>
        <h3>Кости</h3>
        <DiceRoller send={send} onError={setNote} compact />
        {rolls.map((r, i) => <RollLine key={r.id} r={r} highlight={i === 0} />)}
      </section>
      </fieldset>
      {note && <div className="toast ok" role="status">{note}</div>}
    </div>
  );
}
