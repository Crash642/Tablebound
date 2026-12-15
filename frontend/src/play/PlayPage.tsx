/**
 * /play — the G1 adventure on one computer (ADR-0008). Both players sit here; the map is
 * drawn by the same production renderer as /display (flat, no calibration needed), and a
 * projector window is optional. The server sends only the player view: the current node,
 * available actions, heroes and the log — never other nodes, targets or flags.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ProjectionCanvas } from '../renderer/ProjectionCanvas';
import { useDiceTray } from '../renderer/useDiceTray';
import type { AdvChoice, AdvHero, AdventureView, CommandResult, PlayerState, SaveSlot } from '../shared/protocol';
import { useSession } from '../state/session';
import { flatTable } from './flat';

const KIND_ICON: Record<AdvChoice['kind'], string> = { move: '➜', inspect: '🔍', check: '🎲', talk: '💬', item: '🔧' };
const STAT_SHORT: Record<string, string> = { sila: 'Сил', lovk: 'Лов', razum: 'Раз' };
const MAP_W = 1600; // device px of the flat map canvas (CSS scales it)

type Send = (type: string, payload: object) => Promise<CommandResult>;
const OBSERVED = new Set(['adv.choose', 'adv.use', 'adv.give', 'adv.recover', 'adv.load']);

export function PlayPage() {
  const tray = useDiceTray();
  const { state, status, send, sessionId } = useSession('player', {
    onLive: (m) => m.type === 'dice' && tray.add(m.roll, state?.table.dice),
  });
  const { clear } = tray;
  useEffect(() => {
    clear();
  }, [sessionId, clear]);
  const [toast, setToast] = useState<string | null>(null);
  const [wantNew, setWantNew] = useState(() => new URLSearchParams(location.search).has('new'));
  // Leave the start screen only once the switch has arrived: the old game must never be clickable meanwhile.
  const [leaveFrom, setLeaveFrom] = useState<string | null>(null);
  if (leaveFrom !== null && sessionId !== leaveFrom && state?.adventure) {
    setLeaveFrom(null);
    setWantNew(false);
    history.replaceState(null, '', '/play');
  }
  const seen = state?.revision;
  const run: Send = useCallback(async (type, payload) => {
    if (status !== 'online') { // a stale screen must not act (audit MOBILE-01)
      setToast('Нет связи с сервером — действие не выполнено');
      return { command_id: '', status: 'rejected', revision: -1, error: { code: 'offline', message: 'offline' } };
    }
    // Player intents carry the revision the player saw: a click on a game that has since
    // been restarted, loaded or changed in another tab is refused, not applied (audit G1-04).
    const r = await send(type, payload, OBSERVED.has(type) ? seen : undefined);
    if (r.error?.code === 'revision_conflict') setToast('Игра уже изменилась — действие не выполнено, экран обновлён');
    else if (r.status !== 'committed') setToast(r.error?.message ?? 'Не удалось выполнить действие');
    return r;
  }, [send, status, seen]);
  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(null), 4000);
    return () => window.clearTimeout(t);
  }, [toast]);

  if (!state) {
    return <div className="play-loading">{status === 'offline' ? 'Нет связи с сервером…' : 'Подключение…'}</div>;
  }
  return (
    <div className="play">
      {state.adventure && !wantNew
        ? <Game st={state} adv={state.adventure} sessionId={sessionId} run={run} rolls={tray.rolls} />
        : <Start current={sessionId} dark={state.table.blackout} onSwitch={(from) => setLeaveFrom(from)} onStay={() => {
          setWantNew(false);
          history.replaceState(null, '', '/play');
        }} />}
      {status === 'offline' && <div className="play-offline">Нет связи с сервером — показано последнее состояние</div>}
      {toast && <div className="toast err" role="status" data-testid="play-toast" onClick={() => setToast(null)}>{toast}</div>}
    </div>
  );
}

// --- start screen -------------------------------------------------------------------------------

interface Campaign { id: string; name: string; adventure: boolean }

function Start({ current, dark, onSwitch, onStay }: {
  current: string | null; dark: boolean; onSwitch: (from: string | null) => void; onStay: () => void;
}) {
  const [mode, setMode] = useState<'turns' | 'free'>('turns');
  const [showTable, setShowTable] = useState(false); // only asked while the table is dark
  const [list, setList] = useState<{ title: string; id: string }[]>([]);
  const [saved, setSaved] = useState<Campaign[]>([]);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    fetch('/api/adventures').then((r) => r.json()).then((b) => setList(b.adventures), () => {});
    fetch('/api/campaigns').then((r) => r.json()).then((b) => setSaved(b.campaigns.filter((c: Campaign) => c.adventure)), () => {});
  }, []);
  const activate = async (id: string) => {
    if (id === current) return onStay(); // already the active campaign
    onSwitch(current); // the page follows the switch via active_changed
    await fetch(`/api/campaigns/${id}/activate`, { method: 'POST' });
  };
  const begin = async (scenario: { id: string; title: string }) => {
    setBusy(true);
    try {
      const r = await fetch('/api/campaigns', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        // A blackout that is on stays on unless the user explicitly allows showing the table.
        body: JSON.stringify({ name: scenario.title, template: 'adventure', scenario: scenario.id, mode,
          show_table: !dark || showTable }),
      });
      if (r.ok) await activate((await r.json()).id);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="play-start">
      <h1>Играть</h1>
      <p className="lead">Кооперативное приключение для двух героев за одним компьютером. Ведущий не нужен; можно играть одному
        за обоих. Проектор — по желанию.</p>
      {saved.length > 0 && (
        <section>
          <h3>Продолжить</h3>
          {saved.map((c) => (
            <button key={c.id} className="wide" onClick={() => activate(c.id)} data-testid={`continue-${c.id}`}>
              ▶ {c.name}
            </button>
          ))}
        </section>
      )}
      <section>
        <h3>Новая игра</h3>
        <div className="row" role="radiogroup" aria-label="Режим хода">
          <button className={mode === 'turns' ? 'on' : ''} onClick={() => setMode('turns')} data-testid="mode-turns">
            По очереди
          </button>
          <button className={mode === 'free' ? 'on' : ''} onClick={() => setMode('free')} data-testid="mode-free">
            Свободно
          </button>
          <span className="hint">
            {mode === 'turns' ? 'Герои действуют поочерёдно.' : 'Любой герой действует, когда хочет.'}
          </span>
        </div>
        {dark && (
          <label className="play-dark-choice">
            <input type="checkbox" checked={showTable} onChange={(e) => setShowTable(e.target.checked)}
              data-testid="show-table" />
            Стол сейчас затемнён. Показать карту на столе и на этом экране в новой игре
          </label>
        )}
        {list.map((s) => (
          <button key={s.id} className="primary wide" disabled={busy} onClick={() => begin(s)} data-testid={`start-${s.id}`}>
            Начать: {s.title}
          </button>
        ))}
      </section>
      <Rules />
      <p className="hint"><a href="/">← Начальная страница</a></p>
    </div>
  );
}

// --- the game -----------------------------------------------------------------------------------

function Game(props: {
  st: PlayerState; adv: AdventureView; sessionId: string | null; run: Send;
  rolls: ReturnType<typeof useDiceTray>['rolls'];
}) {
  const { adv, run } = props;
  const [picked, setPicked] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const table = useMemo(() => flatTable(props.st.table, MAP_W), [props.st.table]); // stable: no needless redraws
  const able = adv.heroes.filter((h) => !h.down);
  const actor = adv.mode === 'turns'
    ? adv.active
    : (picked && able.some((h) => h.id === picked) ? picked : able[0]?.id ?? adv.active);

  const choose = useCallback(async (c: AdvChoice) => {
    if (busy) return;
    setBusy(true);
    try {
      await run('adv.choose', { node_id: adv.node_id, choice_id: c.id, hero_id: actor });
    } finally {
      setBusy(false);
    }
  }, [busy, run, adv.node_id, actor]);

  useEffect(() => { // 1..9 picks an action (not while typing)
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.ctrlKey || e.metaKey || e.altKey) return;
      const i = Number(e.key) - 1;
      if (i >= 0 && i < adv.choices.length) choose(adv.choices[i]);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [adv.choices, choose]);

  return (
    <div className="play-grid">
      <aside className="play-left">
        <div className="play-title">
          <strong>{adv.scenario_title}</strong>
          <span className="pill">{adv.mode === 'turns' ? 'по очереди' : 'свободно'}</span>
        </div>
        <section className="scene-card" data-testid="scene-card">
          <h2 data-testid="node-title">{adv.node_title}</h2>
          <p>{adv.node_text}</p>
        </section>

        {adv.status === 'playing' && (
          <section>
            <div className="row actor-row">
              {adv.mode === 'turns'
                ? <span data-testid="turn">Ход: <strong>{adv.heroes.find((h) => h.id === adv.active)?.name}</strong></span>
                : <>
                  <span>Действует:</span>
                  {adv.heroes.map((h) => (
                    <button key={h.id} className={actor === h.id ? 'on' : ''} disabled={h.down}
                      onClick={() => setPicked(h.id)} data-testid={`actor-${h.id}`}>{h.name}</button>
                  ))}
                </>}
            </div>
            <ol className="choices">
              {adv.choices.map((c, i) => (
                <li key={c.id}>
                  <button className="choice" disabled={busy} onClick={() => choose(c)} data-testid={`choice-${c.id}`}>
                    <span className="choice-key">{i + 1}</span>
                    <span className="choice-icon" aria-hidden>{KIND_ICON[c.kind]}</span>
                    <span className="grow">{c.label}</span>
                    {c.check && <span className="pill" title="2d6 + характеристика против сложности">
                      {c.check.stat_name} · {c.check.dc}</span>}
                  </button>
                </li>
              ))}
            </ol>
          </section>
        )}
        {adv.status === 'defeated' && (
          <section className="banner bad" data-testid="defeated">
            <strong>Оба героя без сил.</strong> Это не конец: они придут в себя у последнего места отдыха с половиной здоровья.
            <div><button className="primary" onClick={() => run('adv.recover', {})} data-testid="recover">Прийти в себя</button></div>
          </section>
        )}
        {adv.status === 'ended' && adv.ending && (
          <section className={`banner ${adv.ending.kind === 'good' ? 'good' : 'bitter'}`} data-testid="ending">
            <h2>{adv.ending.title}</h2>
            <p>Концовка {adv.ending.kind === 'good' ? 'светлая' : 'горькая'}. Поражений по пути: {adv.defeats}.</p>
            <button onClick={() => confirm('Начать приключение заново? Текущий прогресс заменится (слоты сохранений останутся).')
              && run('adv.start', { scenario: 'black_tower', mode: adv.mode })} data-testid="restart">Сыграть ещё раз</button>
          </section>
        )}

        <Heroes adv={adv} run={run} />
        <Saves sessionId={props.sessionId} run={run} revision={adv.revision} />
        <Rules />
        <p className="hint row">
          <a href="/">← Начальная страница</a>
          <a href="/play?new" data-testid="new-game">Новая игра</a>
          <button onClick={() => window.open('/display', 'tabletop-display', 'popup,width=960,height=540')}>
            Окно для проектора
          </button>
        </p>
      </aside>
      <main className="play-main">
        {props.st.table.blackout && (
          <div className="play-dark" role="status" data-testid="play-dark">
            Стол затемнён — карта скрыта на проекторе и здесь.
            <button onClick={() => confirm('Показать стол игрокам?') && props.run('blackout.set', { on: false })}
              data-testid="play-show-table">Показать стол</button>
          </div>
        )}
        <div className="play-map" style={{ aspectRatio: `${props.st.table.projection.table_w_mm} / ${props.st.table.projection.table_h_mm}` }}>
          <ProjectionCanvas state={table} sessionId={props.sessionId} rolls={props.rolls}
            outW={MAP_W} outH={Math.round(MAP_W * props.st.table.projection.table_h_mm / props.st.table.projection.table_w_mm)}
            style={{ width: '100%', height: '100%', display: 'block' }} />
        </div>
        <Log adv={adv} />
      </main>
    </div>
  );
}

function Heroes({ adv, run }: { adv: AdventureView; run: Send }) {
  const playing = adv.status === 'playing';
  return (
    <section className="heroes">
      {adv.heroes.map((h) => {
        const other = adv.heroes.find((x) => x.id !== h.id) as AdvHero;
        return (
          <div key={h.id} className={`hero ${h.down ? 'down' : ''} ${adv.active === h.id && adv.mode === 'turns' ? 'active' : ''}`}
            data-testid={`hero-${h.id}`}>
            <div className="row">
              <strong>{h.name}</strong><span className="muted">{h.title}</span>
              <span className="grow" />
              {(['sila', 'lovk', 'razum'] as const).map((s) => (
                <span key={s} className="stat" title={s}>{STAT_SHORT[s]} {h.stats[s]}</span>
              ))}
            </div>
            <div className="hp" title={`Здоровье ${h.hp} из ${h.max_hp}`}>
              <div style={{ width: `${(100 * h.hp) / h.max_hp}%` }} />
              <span data-testid={`hp-${h.id}`}>{h.down ? 'без сил' : `${h.hp} / ${h.max_hp}`}</span>
            </div>
            <ul className="items">
              {h.items.map((it) => (
                <li key={it.id} title={it.desc}>
                  <span className="grow">{it.name}</span>
                  {playing && it.usable && !h.down && (
                    <>
                      <button onClick={() => run('adv.use', { hero_id: h.id, item_id: it.id })} data-testid={`use-${it.id}`}>
                        Использовать
                      </button>
                      <button onClick={() => run('adv.use', { hero_id: h.id, item_id: it.id, target_id: other.id })}>
                        → {other.name}
                      </button>
                    </>
                  )}
                  {playing && !h.down && (
                    <button onClick={() => run('adv.give', { hero_id: h.id, item_id: it.id, to_id: other.id })}
                      title="Передать — не тратит ход" data-testid={`give-${it.id}`}>Передать</button>
                  )}
                </li>
              ))}
              {!h.items.length && <li className="muted">пусто</li>}
            </ul>
          </div>
        );
      })}
    </section>
  );
}

function Log({ adv }: { adv: AdventureView }) {
  const ref = useRef<HTMLDivElement>(null);
  const last = adv.log.at(-1)?.n;
  useEffect(() => {
    ref.current?.scrollTo({ top: ref.current.scrollHeight });
  }, [last]);
  return (
    <div className="adv-log" ref={ref} data-testid="adv-log" aria-live="polite">
      {adv.log.map((e) => (
        <p key={e.n} className={`log-${e.kind}`}>
          {e.roll && <span className={`roll-chip ${e.roll.success ? 'ok' : 'fail'}`}>
            🎲 {e.roll.values.join('+')}{e.roll.bonus ? ` (${e.roll.bonus > 0 ? '+' : ''}${e.roll.bonus})` : ''} = {e.roll.total} / {e.roll.dc}
          </span>}
          {e.text}
        </p>
      ))}
    </div>
  );
}

function Saves({ sessionId, run, revision }: { sessionId: string | null; run: Send; revision: number }) {
  const [slots, setSlots] = useState<SaveSlot[]>([]);
  const [open, setOpen] = useState(false);
  const refresh = useCallback(() => {
    if (sessionId) fetch(`/api/sessions/${sessionId}/adventure/saves`).then((r) => r.json()).then((b) => setSlots(b.slots), () => {});
  }, [sessionId]);
  useEffect(() => {
    if (open) refresh();
  }, [open, refresh, revision]);
  const save = async (s: SaveSlot) => {
    if (s.label && !confirm(`Перезаписать слот ${s.slot} («${s.label}»)?`)) return;
    if ((await run('adv.save', { slot: s.slot })).status === 'committed') refresh();
  };
  const load = async (s: SaveSlot) => {
    if (confirm(`Загрузить слот ${s.slot} («${s.label}»)? Несохранённый прогресс будет заменён.`)) await run('adv.load', { slot: s.slot });
  };
  return (
    <details className="saves" open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary data-testid="saves-toggle">Сохранения</summary>
      <p className="hint">Каждое действие сохраняется само — после перезапуска игра продолжится. Слоты — для «точек возврата».</p>
      {slots.map((s) => (
        <div key={s.slot} className="row" data-testid={`slot-${s.slot}`}>
          <span className="grow">
            {s.slot}. {s.label ?? <span className="muted">пусто</span>}
            {s.created_at && <span className="muted"> · {new Date(s.created_at).toLocaleString()}</span>}
          </span>
          <button onClick={() => save(s)} data-testid={`save-${s.slot}`}>Сохранить</button>
          <button disabled={!s.label} onClick={() => load(s)} data-testid={`load-${s.slot}`}>Загрузить</button>
        </div>
      ))}
    </details>
  );
}

function Rules() {
  return (
    <details className="rules">
      <summary>Как играть</summary>
      <ul>
        <li>Выберите действие (кнопка или цифра на клавиатуре). Действует выбранный герой — в режиме «по очереди» ход переходит к другому.</li>
        <li><strong>Проверка</strong>: 2d6 + характеристика (+ бонус снаряжения, не больше +2) против сложности: лёгкая 7, обычная 9,
          трудная 11. Две шестёрки — всегда успех, две единицы — всегда провал. Бросает сервер; анимация лишь показывает результат.</li>
        <li><strong>Здоровье</strong>: герой с 0 — без сил и не действует. Если без сил оба — герои приходят в себя у последнего места
          отдыха. Места отдыха лечат полностью.</li>
        <li><strong>Предметы</strong>: снаряжение даёт бонус владельцу, расходники лечат, ключи открывают новые действия. Передать
          предмет можно в любой момент — это не тратит ход.</li>
        <li>Решения запоминаются и влияют на концовку. Концовок две.</li>
      </ul>
    </details>
  );
}
