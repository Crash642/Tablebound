/**
 * /gm — the GM's console on the PC: map editing, calibration, story, dice, phone remote.
 * All changes are server commands; the server state is the single source of truth.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { RollLine } from '../shared/DiceRoller';
import { publicFromSession, type LiveMessage, type RollResult } from '../shared/protocol';
import { useSession } from '../state/session';
import { CalibrationTab } from './CalibrationTab';
import { DiceTab } from './DiceTab';
import { MapTab } from './MapTab';
import { PhoneTab } from './PhoneTab';
import { StoryTab } from './StoryTab';
import { errorText, type GmCtx } from './ui';

type Tab = 'map' | 'calibration' | 'story' | 'dice' | 'phone';
const TABS: { id: Tab; label: string }[] = [
  { id: 'map', label: 'Карта' },
  { id: 'calibration', label: 'Проектор' },
  { id: 'story', label: 'Сюжет' },
  { id: 'dice', label: 'Кости' },
  { id: 'phone', label: 'Телефон' },
];

interface Campaign { id: string; name: string }

export function GmPage() {
  const [tab, setTab] = useState<Tab>('map');
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);
  const [lastRoll, setLastRoll] = useState<RollResult | null>(null);
  const [liveTick, setLiveTick] = useState(0);
  const msgTimer = useRef<number | undefined>(undefined);

  const notify = useCallback((kind: 'ok' | 'err', text: string) => {
    setMsg({ kind, text });
    window.clearTimeout(msgTimer.current);
    msgTimer.current = window.setTimeout(() => setMsg(null), kind === 'err' ? 9000 : 3500);
  }, []);

  const onLive = useCallback((m: LiveMessage) => {
    if (m.type === 'dice') setLastRoll(m.roll);
    else {
      setLiveTick((t) => t + 1);
      notify('ok', `Событие: ${m.name}`);
    }
  }, [notify]);

  const { state, status, displays, send, sessionId } = useSession('gm', { onLive });
  const pub = useMemo(() => (state ? publicFromSession(state) : null), [state]);

  const run = useCallback(async (type: string, payload: object, okText?: string) => {
    const r = await send(type, payload);
    if (r.status === 'committed') {
      if (okText) notify('ok', okText);
    } else notify('err', errorText(r));
    return r;
  }, [send, notify]);

  if (!state || !sessionId) {
    const text = status === 'offline' ? 'Нет связи с сервером. Запущен ли Tabletop Engine?'
      : status === 'unauthorized' ? 'Пульт ведущего открывается только на компьютере ведущего. С телефона используйте QR-код.'
      : 'Подключение…';
    return <div className="gm-loading">{text}</div>;
  }
  const ctx: GmCtx = { state, sessionId, run, notify };

  return (
    <div className="gm">
      <header className="gm-bar">
        <strong>Tabletop Engine</strong>
        <CampaignPicker ctx={ctx} />
        <span className={`pill ${status}`}>{status === 'online' ? 'связь есть' : status === 'offline' ? 'нет связи' : 'подключение'}</span>
        <span className="pill" data-testid="revision" title="Номер версии состояния; всё сохраняется автоматически">рев. {state.revision} · сохранено</span>
        <nav className="tabs">
          {TABS.map((t) => (
            <button key={t.id} className={tab === t.id ? 'on' : ''} onClick={() => setTab(t.id)} data-testid={`tab-${t.id}`}>{t.label}</button>
          ))}
        </nav>
        <span className="grow" />
        <button className={state.blackout ? 'danger on' : 'danger'} onClick={() => run('blackout.set', { on: !state.blackout })} data-testid="blackout"
          title="Мгновенно затемнить стол. Снять можно только этой кнопкой.">
          {state.blackout ? 'Стол затемнён — показать' : 'Затемнить стол'}
        </button>
        <button onClick={() => window.open('/display', 'tabletop-display', 'popup,width=960,height=540')} data-testid="open-display">Игровой экран</button>
      </header>

      {lastRoll && tab !== 'dice' && (
        <div className="roll-banner" onClick={() => setLastRoll(null)} title="Скрыть">
          <RollLine r={lastRoll} highlight />
        </div>
      )}

      <div className="gm-body">
        {tab === 'map' && <MapTab ctx={ctx} pub={pub} />}
        {tab === 'calibration' && <CalibrationTab ctx={ctx} pub={pub} displays={displays} />}
        {tab === 'story' && <StoryTab ctx={ctx} liveTick={liveTick} />}
        {tab === 'dice' && <DiceTab ctx={ctx} lastRollId={lastRoll?.id ?? null} />}
        {tab === 'phone' && <PhoneTab ctx={ctx} />}
      </div>
      {msg && <div className={`toast ${msg.kind}`} onClick={() => setMsg(null)} data-testid="toast" role="status">{msg.text}</div>}
    </div>
  );
}

function CampaignPicker({ ctx }: { ctx: GmCtx }) {
  const [list, setList] = useState<Campaign[]>([]);
  const load = useCallback(() => fetch('/api/campaigns').then((r) => r.json()).then((b) => setList(b.campaigns), () => {}), []);
  useEffect(() => {
    load();
  }, [load, ctx.sessionId, ctx.state.name]);

  const create = async () => {
    const name = window.prompt('Название новой кампании:', 'Новая кампания')?.trim();
    if (!name) return;
    const demo = window.confirm('Заполнить демо-содержимым (склеп и руины)?\nОК — демо, Отмена — пустая кампания.');
    const r = await fetch('/api/campaigns', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: name.slice(0, 80), template: demo ? 'demo' : 'empty' }) });
    if (!r.ok) return ctx.notify('err', 'Не удалось создать кампанию');
    const { id } = await r.json();
    await fetch(`/api/campaigns/${id}/activate`, { method: 'POST' });
  };

  return (
    <span className="campaign">
      <select value={ctx.sessionId} data-testid="campaign"
        onChange={(e) => e.target.value === '__new' ? create() : fetch(`/api/campaigns/${e.target.value}/activate`, { method: 'POST' })}>
        {list.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        {!list.some((c) => c.id === ctx.sessionId) && <option value={ctx.sessionId}>{ctx.state.name}</option>}
        <option value="__new">＋ Новая кампания…</option>
      </select>
    </span>
  );
}
