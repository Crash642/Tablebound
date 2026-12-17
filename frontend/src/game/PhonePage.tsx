/**
 * `/phone` and `/play/join#pair=<code>` — the mobile client (§6.3, V5): pairing by QR/code, seat and hero
 * choice/creation, ready; then the hero (sheet, whose turn, allowed map with pan/zoom and tap-to-select legal
 * destination, actions, digital result / physical faces input, inventory with big icons, journal with shared
 * and own goals, dialogue, narrative read/ack, team, disconnected/dead states). A GM-remote pairing gets the
 * minimal GM remote (prepared events/triggers, acknowledgements, enemy side switch) — only the commands the
 * server allows that role. The device token is kept in localStorage and sent as a header / first WS message.
 */
import { useEffect, useMemo, useState } from 'react';
import type { ApiError } from '../api/http';
import { describeError } from '../app/ui';
import { useT } from '../i18n';
import { deviceCred, enableDeviceAuth, lobby as lobbyApi, setDeviceCred, type Lobby } from './api';
import { Board } from './Board';
import { HeroForm } from './HeroForm';
import { SeatRow } from './Lobby';
import { disableLibraryNames, useDefs } from './names';
import {
  Abilities, CellActions, ChallengesPanel, charName, DialoguePanel, ErrorLine, HeroSheet, Inventory, LogList, PausePanel, PendingCheck, QuestList, TeamList, TurnBar, LastCheck, turnState, TurnBanner,
  CLOSES_PANEL,
  ackBinding,
} from './panels';
import { defIds } from './SoloScreen';
import type { GameHandle } from './useGame';
import { useGame } from './useGame';
import './game.css';

type Me = { device_id: string | null; role: string; playthrough_id: string | null; seat_id: string | null };

export function PhonePage() {
  const t = useT();
  // this page is a paired device: every request carries its token, and library names are not readable over LAN
  enableDeviceAuth(true);
  disableLibraryNames();
  const [me, setMe] = useState<Me | null>(null);
  const [state, setState] = useState<'checking' | 'pair' | 'ok'>('checking');
  const [err, setErr] = useState<string | null>(null);
  const [code, setCode] = useState('');
  const [name, setName] = useState(() => localStorage.getItem('tb.v2.device.name') ?? '');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    document.body.classList.add('phone-body');
    const m = /pair=([^&]+)/.exec(location.hash);
    if (m) {
      setCode(decodeURIComponent(m[1]));
      history.replaceState(null, '', location.pathname); // the code never stays in the address bar
    }
    void check();
  }, []);

  async function check() {
    if (!deviceCred()) {
      setState('pair');
      return;
    }
    try {
      const r = await lobbyApi.me();
      if (!r.device_id) throw Object.assign(new Error('no device'), { status: 401 });
      setMe(r);
      setState('ok');
    } catch (e) {
      if ((e as ApiError).status === 401 || (e as ApiError).status === 403) {
        setDeviceCred(null);
        setState('pair');
      } else {
        setErr(describeError(e));
        setState('pair');
      }
    }
  }

  const pair = async () => {
    setBusy(true);
    setErr(null);
    try {
      const nm = name.trim() || t('phone.default_name');
      localStorage.setItem('tb.v2.device.name', nm);
      const r = await lobbyApi.pair(code.trim(), nm);
      setDeviceCred({ device_id: r.device_id, token: r.token, name: nm });
      await check();
    } catch (e) {
      setErr(describeError(e));
    } finally {
      setBusy(false);
    }
  };

  if (state === 'checking') return <div className="phone-screen" aria-busy="true">{t('common.loading')}</div>;
  if (state === 'pair' || !me?.playthrough_id) {
    return (
      <div className="phone-screen phone-pair" data-testid="phone-pair">
        <h1>{t('phone.title')}</h1>
        <p className="muted">{t('phone.pair_hint')}</p>
        <form onSubmit={(e) => {
          e.preventDefault();
          void pair();
        }}>
          <label className="field-block">{t('phone.code')}
            <input value={code} onChange={(e) => setCode(e.target.value)} autoComplete="one-time-code" data-testid="phone-code" required minLength={8} />
          </label>
          <label className="field-block">{t('phone.name')}
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} placeholder={t('phone.default_name')} data-testid="phone-name" />
          </label>
          <button className="primary big" type="submit" disabled={busy || code.trim().length < 8} data-testid="phone-pair-submit">{t('phone.pair')}</button>
        </form>
        {err && <div className="notice err" role="alert" data-testid="phone-error">{err}</div>}
      </div>
    );
  }
  return <PhoneSession me={me} onUnpaired={() => {
    setDeviceCred(null);
    setMe(null);
    setState('pair');
  }} />;
}

function PhoneSession({ me, onUnpaired }: { me: Me; onUnpaired: () => void }) {
  const t = useT();
  const pid = me.playthrough_id!;
  const g = useGame(pid);
  const view = g.data?.state ?? null;
  useEffect(() => {
    if (view && !view.started) void g.refreshLobby();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view?.started]);
  useEffect(() => {
    if (g.error && (g.error.status === 401 || g.error.code === 'unauthorized')) onUnpaired();
  }, [g.error, onUnpaired]);
  if (!view) {
    return <div className="phone-screen" aria-busy="true">{g.error ? describeError(g.error) : t('common.loading')}</div>;
  }
  if (me.role === 'gm_remote') return <GmRemote g={g} />;
  if (!view.started) return g.lobby ? <PhoneLobby pid={pid} lb={g.lobby} refresh={() => void g.refreshLobby()} live={g.live} /> : <div className="phone-screen">{t('common.loading')}</div>;
  return <PhoneHero g={g} />;
}

function LiveBadge({ live }: { live: GameHandle['live'] }) {
  const t = useT();
  return <span className={`live live-${live}`} data-testid="live-status">{t(`play.live.${live}`)}</span>;
}

// ------------------------------------------------------------------ lobby on the phone

function PhoneLobby({ pid, lb, refresh, live }: { pid: string; lb: Lobby; refresh: () => void; live: GameHandle['live'] }) {
  const t = useT();
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const mySeat = lb.seats.find((s) => s.mine) ?? null;
  const taken = useMemo(() => lb.seats.filter((s) => !s.mine && s.hero).map((s) => s.hero!.class_id), [lb.seats]);
  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      refresh();
    } catch (e) {
      setErr(describeError(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="phone-screen phone-lobby" data-testid="phone-lobby">
      <header className="row"><strong className="grow">{lb.campaign.name}</strong><LiveBadge live={live} /></header>
      <p className="muted small">{t('lobby.fixed', { dice: t(`play.dice.${lb.settings.dice_mode}`), death: t(`lobby.death.${lb.settings.death_mode}`), n: lb.settings.hero_count })}</p>
      {!mySeat && (
        <>
          <h3>{t('phone.choose_seat')}</h3>
          <ul className="seats">
            {lb.seats.map((s) => (
              <li key={s.seat} className="seat card-section">
                <SeatRow seat={s} lb={lb} />
                {!s.claimed && <button className="primary big" disabled={busy} onClick={() => void run(() => lobbyApi.claim(pid, s.seat))} data-testid={`phone-claim-${s.seat}`}>{t('phone.take_seat')}</button>}
              </li>
            ))}
          </ul>
        </>
      )}
      {mySeat && !mySeat.ready && (
        <>
          <h3>{t('phone.your_hero')}</h3>
          <HeroForm lb={lb} seat={mySeat} takenClasses={taken} testPrefix="phone-hero" onSubmit={async (hero) => {
            await lobbyApi.hero(pid, mySeat.seat, hero);
            await lobbyApi.ready(pid, mySeat.seat, true);
            refresh();
          }} />
          <button disabled={busy} onClick={() => void run(() => lobbyApi.release(pid, mySeat.seat))}>{t('phone.leave_seat')}</button>
        </>
      )}
      {mySeat?.ready && (
        <div className="card-section" data-testid="phone-ready">
          <p><strong>{mySeat.hero?.name}</strong> — {t('phone.ready_wait')}</p>
          <button disabled={busy} onClick={() => void run(() => lobbyApi.ready(pid, mySeat.seat, false))} data-testid="phone-unready">{t('lobby.change')}</button>
        </div>
      )}
      <h3>{t('play.team')}</h3>
      <ul className="seats">{lb.seats.map((s) => <li key={s.seat}><SeatRow seat={s} lb={lb} /></li>)}</ul>
      {err && <div className="notice err" role="alert" data-testid="phone-error">{err}</div>}
    </div>
  );
}

// ------------------------------------------------------------------ hero phone

type PTab = 'map' | 'hero' | 'items' | 'journal' | 'team';

function PhoneHero({ g }: { g: GameHandle }) {
  const t = useT();
  const view = g.data!.state!;
  const me = view.me ?? null;
  const [tab, setTab] = useState<PTab>('map');
  const [sel, setSel] = useState<{ x: number; y: number } | null>(null);
  const nameOf = useDefs(me ? defIds(view, [me]) : [], view.names);
  const ts = turnState(view, me?.alive ? me.id : null, g.busy);
  const myTurn = ts.myTurn;
  const canAct = ts.canAct;
  // D19: the shared setting hides only the highlight; a tap on a reachable cell still offers "move"
  const reachable = useMemo(() => (myTurn ? view.legal_moves ?? [] : []), [myTurn, view.legal_moves]);
  const legal = view.display?.show_moves === false ? [] : reachable;
  const isLegal = !!sel && reachable.some(([x, y]) => x === sel.x && y === sel.y);
  const target = sel ? view.enemies.find((e) => e.pos.x === sel.x && e.pos.y === sel.y && e.alive)?.id ?? null : null;
  const cmd = async (type: string, payload?: Record<string, unknown>) => {   // P6: see CLOSES_PANEL
    const from = sel;   // the panel this command came from
    const r = await g.command(type, payload);
    // close only THAT panel: when the answer is late the player may already have picked another cell (the
    // intermittent e2e failure: a late move answer wiped the next cell's panel)
    if (r?.status === 'committed' && CLOSES_PANEL.has(type)) setSel((cur) => (cur === from ? null : cur));
    return r;
  };
  useEffect(() => {
    if (myTurn && 'vibrate' in navigator) navigator.vibrate?.(80);
  }, [myTurn]);
  if (!me) return <div className="phone-screen">{t('phone.no_hero')}</div>;
  const tabs: { key: PTab; label: string }[] = [
    { key: 'map', label: t('phone.tab.map') }, { key: 'hero', label: t('play.tab.hero') }, { key: 'items', label: t('play.tab.inventory') },
    { key: 'journal', label: t('phone.tab.journal') }, { key: 'team', label: t('play.team') },
  ];
  return (
    <div className="phone-screen phone-hero" data-testid="phone-hero" data-hero={me.id}>
      <header className="phone-top">
        <div className="row">
          <strong className="grow" data-testid="phone-hero-name">{me.name}</strong>
          <span data-testid="hero-hp">{t('play.hp_value', { hp: me.hp, max: me.max_hp })}</span>
          <LiveBadge live={g.live} />
        </div>
        <div className={`phone-turn ${myTurn ? 'mine' : ''}`} data-testid="phone-turn" role="status" aria-live="polite">
          {view.outcome ? t(`play.outcome.${view.outcome}`) : myTurn ? t('play.your_turn') : view.turn.active ? t('play.turn.of', { name: view.turn.active === 'hidden' ? t('play.turn.hidden') : charName(view, view.turn.active) }) : t('play.turn.none')}
          {myTurn && view.turn.movement_left != null && <span className="muted"> · {t('play.movement_left', { n: view.turn.movement_left })}</span>}
        </div>
        {g.live === 'offline' && <div className="notice err small" data-testid="phone-offline">{t('phone.offline')}</div>}
        {!me.alive && <div className="notice err" data-testid="phone-dead">{view.death_mode === 'lenient' && (me.revive_left ?? 0) > 0 ? t('phone.dead_revivable', { n: me.revive_left ?? 0 }) : t('phone.dead')}</div>}
      </header>
      <ErrorLine err={g.lastError} onClose={g.clearError} />
      <PendingCheck view={view} heroIds={[me.id]} cmd={cmd} nameOf={nameOf} />
      <LastCheck view={view} logs={g.logs} />
      {view.pause && <PausePanel view={view} heroIds={[me.id]} cmd={cmd} logs={g.logs} />}
      <DialoguePanel view={view} cmd={cmd} />
      <ChallengesPanel view={view} heroIds={[me.id]} cmd={cmd} />
      <main className="phone-body-main">
        {tab === 'map' && (
          <>
            <Board view={view} legal={legal} selected={sel} activeId={view.turn.active} meId={me.id} onCell={(x, y) => setSel({ x, y })} className="phone-board" />
            <CellActions view={view} hero={me} cell={sel} legal={isLegal} cmd={cmd} canAct={canAct} nameOf={nameOf} />
            <Abilities me={me} nameOf={nameOf} cmd={cmd} canAct={canAct} target={target} />
          </>
        )}
        {tab === 'hero' && <HeroSheet me={me} nameOf={nameOf} />}
        {tab === 'items' && <Inventory me={me} nameOf={nameOf} cmd={cmd} canAct={canAct} big target={target} />}
        {tab === 'journal' && (
          <>
            <h3>{t('play.tab.quests')}</h3>
            <QuestList view={view} me={me.id} />
            <h3>{t('play.tab.log')}</h3>
            <LogList view={view} logs={g.logs} nameOf={nameOf} />
          </>
        )}
        {tab === 'team' && <TeamList view={view} nameOf={nameOf} />}
      </main>
      <div className="phone-end">
        {ts.reason && ts.reason !== 'over' && <div className="muted small" data-testid="end-blocked">{t(`play.end_blocked.${ts.reason}`)}</div>}
        <button className="primary big" disabled={!ts.canEnd} onClick={() => void cmd('end_turn', { hero: me.id })} data-testid="end-turn">{t('play.end_turn')}</button>
      </div>
      <nav className="phone-nav" role="tablist" aria-label={t('phone.sections')}>
        {tabs.map((tb) => (
          <button key={tb.key} role="tab" aria-selected={tab === tb.key} className={tab === tb.key ? 'active' : ''} onClick={() => setTab(tb.key)} data-testid={`ptab-${tb.key}`}>{tb.label}</button>
        ))}
      </nav>
    </div>
  );
}

// ------------------------------------------------------------------ minimal GM remote

function GmRemote({ g }: { g: GameHandle }) {
  const t = useT();
  const view = g.data!.state!;
  const r = view.remote;
  const cmd = (type: string, payload?: Record<string, unknown>) => g.command(type, payload);
  return (
    <div className="phone-screen gm-remote" data-testid="gm-remote">
      <header className="row"><strong className="grow">{t('remote.title')}</strong><LiveBadge live={g.live} /></header>
      <TurnBar view={view} />
      <TurnBanner view={view} />
      <ErrorLine err={g.lastError} onClose={g.clearError} />
      {!r && <p className="muted">{t('remote.unavailable')}</p>}
      {r && (
        <>
          <section className="card-section" data-testid="remote-queue">
            <h3>{t('gm.queue')}</h3>
            {!r.pause && <p className="muted">{t('gm.queue_empty')}</p>}
            {r.pause && (
              <div>
                <div>{t(`play.pause.${r.pause.kind}`)} · {t('play.pause.awaiting', { who: r.pause.awaiting.map((a) => (a === 'gm' ? t('play.gm') : charName(view, a))).join(', ') })}</div>
                <div className="act-buttons">
                  {r.pause.awaiting.includes('gm') && <button className="primary big" disabled={g.busy} onClick={() => r.pause && void cmd('ack', { accept: true, ...ackBinding(r.pause) })} data-testid="remote-ack">{t('play.pause.continue')}</button>}
                  {r.pause.awaiting.includes('gm') && r.pause.kind === 'transition' && <button disabled={g.busy} onClick={() => r.pause && void cmd('ack', { accept: false, ...ackBinding(r.pause) })}>{t('play.pause.decline')}</button>}
                  {r.pause.kind === 'narrative' && <button disabled={g.busy} onClick={() => void cmd('narrative_skip_wait', {})} data-testid="remote-skip">{t('play.pause.skip_wait')}</button>}
                </div>
              </div>
            )}
          </section>
          <section className="card-section" data-testid="remote-enemy">
            <h3>{t('gm.enemy_side')}</h3>
            <div className="act-buttons">
              {(['auto', 'manual'] as const).map((m) => (
                <button key={m} className={r.enemy_control === m ? 'primary' : ''} aria-pressed={r.enemy_control === m} disabled={g.busy} onClick={() => void cmd('gm_set_enemy_control', { mode: m })} data-testid={`remote-enemy-${m}`}>{t(`play.enemy.${m}`)}</button>
              ))}
            </div>
            {r.enemy_control_requested && r.enemy_control_requested !== r.enemy_control && <p className="muted small">{t('gm.enemy_requested', { mode: t(`play.enemy.${r.enemy_control_requested}`) })}</p>}
            {r.enemy_control === 'manual' && <p className="muted small">{t('remote.manual_on_pc')}</p>}
          </section>
          <section className="card-section" data-testid="remote-events">
            <h3>{t('remote.events')}</h3>
            {r.events.length === 0 && <p className="muted">{t('gm.no_events')}</p>}
            <ul className="mini-list">
              {r.events.map((e) => (
                <li key={e.id} className="row"><span className="grow">{e.name}{e.category && <span className="muted small"> · {t(`remote.category.${e.category}`)}</span>}</span>
                  <button disabled={g.busy || !!view.pause} onClick={() => void cmd('gm_trigger_event', { event: e.id })}>{t('gm.run_event')}</button></li>
              ))}
            </ul>
            {r.triggers.length > 0 && <h3>{t('remote.triggers')}</h3>}
            <ul className="mini-list">
              {r.triggers.map((tr) => (
                <li key={tr.id} className="row"><span className="grow">{tr.id}{tr.source && <span className="muted small"> · {tr.source}</span>}</span>
                  <button disabled={g.busy || !!view.pause} onClick={() => void cmd('gm_fire_trigger', { trigger: tr.id })}>{t('remote.fire')}</button></li>
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  );
}
