/**
 * `/phone` and `/play/join#pair=<code>` — the mobile client (§6.3, V5): pairing by QR/code, seat and hero
 * choice/creation, ready; then the hero (sheet, whose turn, allowed map with pan/zoom and tap-to-select legal
 * destination, actions, digital result / physical faces input, inventory with big icons, journal with shared
 * and own goals, dialogue, narrative read/ack, team, disconnected/dead states). A GM-remote pairing gets the
 * minimal GM remote (prepared events/triggers, acknowledgements, enemy side switch) — only the commands the
 * server allows that role. The device token is kept in localStorage and sent as a header / first WS message.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import type { ApiError } from '../api/http';
import { useBack } from '../app/router';
import { describeError } from '../app/ui';
import { setLanguage, useT } from '../i18n';
import { deviceCred, enableDeviceAuth, lobby as lobbyApi, setDeviceCred, type Lobby } from './api';
import { TriggerList } from './GmScreen';
import { myHeroes } from './heroes';
import { HeroForm } from './HeroForm';
import { SeatRow } from './Lobby';
import { disableLibraryNames } from './names';
import { ackBinding, charName, ErrorLine, TurnBanner, TurnBar } from './panels';
import { PlayerPanel } from './PlayerPanel';
import { useCampaignName } from './SoloScreen';
import type { GameHandle } from './useGame';
import { useGame } from './useGame';
import { useSharedMaps, useShown } from './rollStage';
import './game.css';

type Me = { device_id: string | null; role: string; playthrough_id: string | null; seat_id: string | null };

/** C-FTS-17: once a view brought the computer's language, the browser's own language no longer applies. */
let tableLangKnown = false;

export function PhonePage() {
  const t = useT();
  // this page is a paired device: every request carries its token, and library names are not readable over LAN
  enableDeviceAuth(true);
  disableLibraryNames();
  // before pairing nothing is known about the table: the phone's own browser language (Russian otherwise)
  useEffect(() => { if (!tableLangKnown) setLanguage(navigator.language?.toLowerCase().startsWith('en') ? 'en' : 'ru'); }, []);
  const [me, setMe] = useState<Me | null>(null);
  const [state, setState] = useState<'checking' | 'pair' | 'ok' | 'away'>('checking');
  const [err, setErr] = useState<string | null>(null);
  const [code, setCode] = useState('');
  const [name, setName] = useState(() => localStorage.getItem('tb.v2.device.name') ?? '');
  const [busy, setBusy] = useState(false);
  // UX audit: a phone the computer disconnected (another control chosen, revoked) says why, not just «pair»
  const [dropped, setDropped] = useState(false);
  // a new QR / code was opened on a phone that still holds the token of another game
  const [replacing, setReplacing] = useState(false);
  // GPT-03: every new invitation / pairing / unpairing starts a new generation; an answer that comes back for an older
  // one (the old token's «who am I», a slow pairing) is dropped and never shows the old game or clears the new token
  const gen = useRef(0);

  useEffect(() => {
    document.body.classList.add('phone-body');
    // A fresh invitation always wins over a device token kept from an earlier game: that token is bound to its
    // own playthrough on the server, so opening it would show the old (closed) game instead of the new one. The
    // old token stays until the new pairing succeeds and never reads the new game. A second QR differs from the
    // first only after '#', so a browser reusing the tab does not reload: the hash change is handled too.
    const fromHash = () => {
      const m = /pair=([^&]+)/.exec(location.hash);
      if (!m) return false;
      gen.current += 1;
      setCode(decodeURIComponent(m[1]));
      history.replaceState(null, '', location.pathname); // the code never stays in the address bar
      setReplacing(deviceCred() != null);
      setDropped(false);
      setErr(null);
      setMe(null);
      setState('pair');
      return true;
    };
    if (!fromHash()) void check();
    window.addEventListener('hashchange', fromHash);
    return () => window.removeEventListener('hashchange', fromHash);
  }, []);

  async function check(my = gen.current) {
    const cred = deviceCred();
    if (!cred) {
      setState('pair');
      return;
    }
    try {
      const r = await lobbyApi.me();
      if (my !== gen.current) return;
      if (!r.device_id) throw Object.assign(new Error('no device'), { status: 401 });
      setMe(r);
      setState('ok');
    } catch (e) {
      if (my !== gen.current) return;
      if ((e as ApiError).status === 401 || (e as ApiError).status === 403) {
        if (deviceCred()?.token === cred.token) setDeviceCred(null);
        setDropped(true);
        setState('pair');
      } else {
        setErr(describeError(e));
        setState('pair');
      }
    }
  }

  const pair = async () => {
    const my = ++gen.current;
    setBusy(true);
    setErr(null);
    try {
      const nm = name.trim() || t('phone.default_name');
      localStorage.setItem('tb.v2.device.name', nm);
      const r = await lobbyApi.pair(code.trim(), nm);
      if (my !== gen.current) return;
      setDeviceCred({ device_id: r.device_id, token: r.token, name: nm });
      await check(my);
    } catch (e) {
      if (my === gen.current) setErr(describeError(e));
    } finally {
      setBusy(false);
    }
  };

  if (state === 'checking') return <div className="phone-screen" aria-busy="true">{t('common.loading')}</div>;
  if (state === 'pair' || !me?.playthrough_id) {
    return (
      <div className="phone-screen phone-pair" data-testid="phone-pair">
        <h1>{t('phone.title')}</h1>
        {dropped && <div className="notice" role="status" data-testid="phone-dropped">{t('phone.dropped')}</div>}
        {replacing && <div className="notice" role="status" data-testid="phone-replacing">{t('phone.replacing')}</div>}
        <p className="muted">{t('phone.pair_hint')}</p>
        <form onSubmit={(e) => {
          e.preventDefault();
          void pair();
        }}>
          <label className="field-block">{t('phone.code')}
            <input value={code} onChange={(e) => setCode(e.target.value)} autoComplete="one-time-code" data-testid="phone-code" required minLength={6} />
          </label>
          <label className="field-block">{t('phone.name')}
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} placeholder={t('phone.default_name')} data-testid="phone-name" />
          </label>
          <button className="primary big" type="submit" disabled={busy || code.replace(/\s/g, '').length < 6} data-testid="phone-pair-submit">{t('phone.pair')}</button>
        </form>
        {err && <div className="notice err" role="alert" data-testid="phone-error">{err}</div>}
      </div>
    );
  }
  if (state === 'away') {
    // S3: the player closed the game on this phone; the hero stays theirs (the token is kept), nothing else changes
    return (
      <div className="phone-screen phone-closed" data-testid="phone-away" role="status">
        <h1>{t('phone.away_title')}</h1>
        <p>{t('phone.away_text')}</p>
        <button className="primary big" type="button" onClick={() => setState('ok')} data-testid="phone-return">{t('phone.away_return')}</button>
      </div>
    );
  }
  return <PhoneSession me={me} onAway={() => setState('away')} onUnpaired={() => {
    gen.current += 1;
    setDeviceCred(null);
    setDropped(true);
    setMe(null);
    setState('pair');
  }} onJoinOther={() => {
    // the old game is closed: pair with a new code; the old token is replaced only when that pairing succeeds
    gen.current += 1;
    setReplacing(true);
    setDropped(false);
    setCode('');
    setState('pair');
  }} />;
}

function PhoneSession({ me, onAway, onUnpaired, onJoinOther }: { me: Me; onAway: () => void; onUnpaired: () => void; onJoinOther: () => void }) {
  const t = useT();
  const pid = me.playthrough_id!;
  const g = useGame(pid);
  const view = g.data?.state ?? null;
  // C-FTS-17: the phone speaks the table's language — the computer's setting arrives with every view
  const tableLang = view?.display?.language;
  useEffect(() => { if (tableLang) { tableLangKnown = true; setLanguage(tableLang); } }, [tableLang]);
  useEffect(() => {
    // before start, and once on a started game: a saved game handed over to phones (D1-06) has a lobby too
    if (view) void g.refreshLobby();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view?.started, view == null]);
  useEffect(() => {
    if (g.error && (g.error.status === 401 || g.error.code === 'unauthorized')) onUnpaired();
  }, [g.error, onUnpaired]);
  if (!view) {
    return <div className="phone-screen" aria-busy="true">{g.error ? describeError(g.error) : t('common.loading')}</div>;
  }
  if (me.role === 'gm_remote') return <GmRemote g={g} />;
  if (!view.started || g.lobby?.status === 'handover') return g.lobby ? <PhoneLobby pid={pid} lb={g.lobby} refresh={() => void g.refreshLobby()} live={g.live} /> : <div className="phone-screen">{t('common.loading')}</div>;
  // the computer closed this game (exit, finish, or the app restarted without a save): say so plainly instead of a
  // map whose every action is refused; a game continued from its save on the computer comes back here by itself
  if (view.started && g.lobbyState !== 'unknown' && g.data?.status && g.data.status !== 'active') {
    return (
      <div className="phone-screen phone-closed" data-testid="phone-closed" role="status">
        <h1>{t('phone.closed_title')}</h1>
        <p>{t(g.data.status === 'finished' ? 'phone.closed_finished' : 'phone.closed_exited')}</p>
        <p className="muted">{t('phone.closed_hint')}</p>
        <button className="primary big" type="button" onClick={onJoinOther} data-testid="phone-join-other">{t('phone.join_other')}</button>
        <LiveBadge live={g.live} />
      </div>
    );
  }
  return <PhoneHero g={g} pid={pid} onAway={onAway} />;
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
  const handover = lb.status === 'handover';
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
          <h3>{t(handover ? 'phone.choose_hero' : 'phone.choose_seat')}</h3>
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
      {mySeat && !mySeat.ready && handover && (
        // D1-06: the hero already exists in the saved game — the phone takes it over, nothing is chosen again
        <div className="card-section" data-testid="phone-handover-hero">
          <h3>{t('phone.your_hero')}</h3>
          <p><strong>{mySeat.hero?.name}</strong>{mySeat.hero?.description ? ` — ${mySeat.hero.description}` : ''}</p>
          <p className="muted small">{t('phone.handover_hint')}</p>
          <div className="act-buttons">
            <button className="primary big" disabled={busy} onClick={() => void run(() => lobbyApi.ready(pid, mySeat.seat, true))} data-testid="phone-handover-ready">{t('lobby.confirm_ready')}</button>
            <button disabled={busy} onClick={() => void run(() => lobbyApi.release(pid, mySeat.seat))}>{t('phone.leave_seat')}</button>
          </div>
        </div>
      )}
      {mySeat && !mySeat.ready && !handover && (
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

/** D2: the phone is the personal player interface full screen — the same `PlayerPanel` as the solo PC. */
function PhoneHero({ g: live, pid, onAway }: { g: GameHandle; pid: string; onAway: () => void }) {
  const t = useT();
  const ids = live.data?.state ? myHeroes(live.data.state).map((h) => h.id).join('|') : '';
  const mine = useMemo<ReadonlySet<string>>(() => new Set(ids ? ids.split('|') : []), [ids]);
  useSharedMaps({ maps: live.maps, told: live.told, logs: live.logs, epoch: live.logCursor.epoch }, mine);
  const view = useShown(live.data?.state ?? null, live.logs);     // U3: health follows the player's own dice, the others' dice on the shared map
  const g = useMemo<GameHandle>(() => (live.data && view !== live.data.state ? { ...live, data: { ...live.data, state: view ?? undefined } } as GameHandle : live), [live, view]);
  const [sel, setSel] = useState<{ x: number; y: number } | null>(null);
  const [asking, setAsking] = useState(false);
  const title = useCampaignName(pid);
  // S3: the phone's «Back» (gesture, button) asks before it takes the player out of a running game
  useBack(true, () => setAsking(true), true);
  useBack(asking, () => setAsking(false));
  return (
    <>
      <PlayerPanel g={g} layout="phone" sel={sel} setSel={setSel} title={title} />
      {asking && (
        <div className="g-modal-back" onClick={() => setAsking(false)}>
          <div className="g-modal" role="dialog" aria-modal="true" aria-label={t('phone.leave_title')} onClick={(e) => e.stopPropagation()} data-testid="phone-leave">
            <h2>{t('phone.leave_title')}</h2>
            <p>{t('phone.leave_text')}</p>
            <div className="g-menu-buttons">
              <button className="primary big" autoFocus onClick={() => setAsking(false)} data-testid="phone-stay">{t('phone.leave_stay')}</button>
              <button className="big" onClick={onAway} data-testid="phone-leave-yes">{t('phone.leave_yes')}</button>
            </div>
          </div>
        </div>
      )}
    </>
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
                  {r.pause.kind === 'transition' && <button className="big" disabled={g.busy} onClick={() => r.pause && void cmd('ack', { accept: false, ...ackBinding(r.pause) })} data-testid="remote-withdraw">{t('play.pause.withdraw')}</button>}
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
            {/* C-FTS-04: the same readable trigger cards as the desktop workspace — never an internal id */}
            {r.triggers.length > 0 && <TriggerList view={view} g={g} prefix="remote" />}
          </section>
        </>
      )}
    </div>
  );
}
