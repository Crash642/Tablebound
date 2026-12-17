/**
 * Lobby (master task §6.1, ADR-0013): two simple steps on the play API.
 *  1. hero count within the campaign range, ONE dice type for the whole party, death mode (only those the
 *     campaign allows), projector and virtual/physical figures (+ how long the table highlights an accepted
 *     destination — a display setting of this computer, not a turn timer);
 *  2. seats: phones pair by QR/code and each picks a prepared or custom hero within class limits and marks
 *     ready; in solo the computer fills the seats itself (no phone). The server reports what is still missing;
 *     start fixes rules/dice/death/party for the whole session.
 */
import { useEffect, useMemo, useState } from 'react';
import { v2, type LaunchItem } from '../api/v2';
import { navigate } from '../app/router';
import { describeError } from '../app/ui';
import { useT } from '../i18n';
import { lobby as lobbyApi, type Invite, type Lobby, type LobbySeat, type LobbySettings } from './api';
import { HeroForm } from './HeroForm';
import { LanPanel } from './LanPanel';
import { loadTableSettings, patchTableSettings } from './settings';

export type LaunchMode = 'gm' | 'no_gm' | 'solo' | 'free_table';

export function serverMode(m: LaunchMode): 'gm' | 'no_gm' | 'solo' {
  return m === 'free_table' ? 'gm' : m;
}

interface Step1Values extends LobbySettings { highlight_s: number }

function SettingsForm({ title, premise, initial, min, max, deathModes, gm, busy, err, onBack, onSubmit }: {
  title: string; premise?: string; initial: Step1Values; min: number; max: number; deathModes: string[]; gm: boolean; busy: boolean; err: string | null;
  onBack: () => void; onSubmit: (v: Step1Values) => void;
}) {
  const t = useT();
  const [v, setV] = useState<Step1Values>(initial);
  const set = (p: Partial<Step1Values>) => setV((o) => ({ ...o, ...p }));
  return (
    <section className="page-narrow lobby" data-testid="lobby-step1">
      <h2>{title}</h2>
      {premise && <p className="clamp">{premise}</p>}
      <form className="form-grid" onSubmit={(e) => {
        e.preventDefault();
        onSubmit(v);
      }}>
        <div className="field">
          <label className="field-label" htmlFor="lb-count">{t('lobby.heroes')}</label>
          <div className="field-control row">
            <input id="lb-count" className="num" type="number" min={min} max={max} value={v.hero_count}
              onChange={(e) => set({ hero_count: Math.max(min, Math.min(max, Number(e.target.value) || min)) })} data-testid="lobby-count" />
            <span className="muted">{t('start.heroes_range', { min, max })}</span>
          </div>
          {gm && <div className="field-hint">{t('lobby.gm_not_slot')}</div>}
        </div>
        <fieldset className="field">
          <legend className="field-label">{t('lobby.dice')}</legend>
          <div className="field-control row">
            {(['digital', 'physical'] as const).map((d) => (
              <label key={d}><input type="radio" name="dice" checked={v.dice_mode === d} onChange={() => set({ dice_mode: d })} data-testid={`lobby-dice-${d}`} /> {t(`play.dice.${d}`)}</label>
            ))}
          </div>
          <div className="field-hint">{t('lobby.dice_hint')}</div>
        </fieldset>
        <fieldset className="field">
          <legend className="field-label">{t('lobby.death')}</legend>
          <div className="field-control row">
            {(['permadeath', 'lenient'] as const).map((d) => (
              <label key={d} className={deathModes.includes(d) ? '' : 'muted'}>
                <input type="radio" name="death" disabled={!deathModes.includes(d)} checked={v.death_mode === d} onChange={() => set({ death_mode: d })} data-testid={`lobby-death-${d}`} /> {t(`lobby.death.${d}`)}
              </label>
            ))}
          </div>
        </fieldset>
        <div className="field">
          <span className="field-label">{t('lobby.projector')}</span>
          <div className="field-control">
            <label><input type="checkbox" checked={v.display} onChange={(e) => set({ display: e.target.checked })} data-testid="lobby-projector" /> {t('lobby.projector_on')}</label>
          </div>
        </div>
        <fieldset className="field">
          <legend className="field-label">{t('lobby.figures')}</legend>
          <div className="field-control row">
            {(['virtual', 'physical'] as const).map((f) => (
              <label key={f}><input type="radio" name="figures" checked={v.figures === f} onChange={() => set({ figures: f })} data-testid={`lobby-figures-${f}`} /> {t(`lobby.figures.${f}`)}</label>
            ))}
            <label>{t('lobby.highlight')} <input className="num" type="number" min={1} max={30} value={v.highlight_s}
              onChange={(e) => set({ highlight_s: Math.max(1, Math.min(30, Number(e.target.value) || 4)) })} data-testid="lobby-highlight" /></label>
          </div>
          <div className="field-hint">{t('lobby.highlight_hint')}</div>
        </fieldset>
        {err && <div className="notice err" role="alert" data-testid="lobby-error">{err}</div>}
        <div className="row">
          <button type="button" onClick={onBack}>{t('common.back')}</button>
          <span className="grow" />
          <button className="primary" type="submit" disabled={busy} data-testid="lobby-next">{t('lobby.next')}</button>
        </div>
      </form>
    </section>
  );
}

/** Step 1 before the playthrough exists: values from the public card; «Далее» creates the lobby. */
export function LobbyStep1({ campaign, version, mode }: { campaign: string; version: number; mode: LaunchMode }) {
  const t = useT();
  const [card, setCard] = useState<LaunchItem | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true;
    v2.launchCatalog().then((items) => {
      if (live) setCard(items.find((i) => i.campaign_id === campaign && i.version === version) ?? items.find((i) => i.campaign_id === campaign) ?? null);
    }, (e) => live && setErr(describeError(e)));
    return () => {
      live = false;
    };
  }, [campaign, version]);
  if (!card) return <p className="muted page-narrow" aria-busy={!err}>{err ?? t('common.loading')}</p>;
  const min = card.players?.min ?? 1, max = card.players?.max ?? 1;
  const submit = async (v: Step1Values) => {
    setBusy(true);
    setErr(null);
    let pid: string | null = null;
    try {
      const lb = await lobbyApi.create(campaign, card.version, serverMode(mode));
      pid = lb.playthrough_id;
      patchTableSettings(pid, { highlight_s: v.highlight_s, figures: v.figures, projector: v.display, launch_mode: mode });
      const { highlight_s: _h, ...settings } = v;
      void _h;
      await lobbyApi.settings(pid, settings, lb.revision);
      navigate(`/game?playthrough=${encodeURIComponent(pid)}`, true);
    } catch (e) {
      if (pid) navigate(`/game?playthrough=${encodeURIComponent(pid)}&step=1&err=${encodeURIComponent(describeError(e))}`, true);
      else setErr(describeError(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <SettingsForm title={t('lobby.step1', { name: card.name })} premise={card.premise} min={min} max={max} deathModes={['permadeath', 'lenient']} gm={mode === 'gm'}
      initial={{ hero_count: mode === 'solo' ? min : min, dice_mode: 'digital', death_mode: 'permadeath', display: false, figures: 'virtual', highlight_s: 4 }}
      busy={busy} err={err} onBack={() => navigate(`/start?mode=${mode}`)} onSubmit={(v) => void submit(v)} />
  );
}

/** Lobby of an existing playthrough: step 1 (`step=1`) or step 2 (seats). */
export function LobbyPage({ pid, lb, step, initialErr, refresh }: { pid: string; lb: Lobby; step: 1 | 2; initialErr?: string | null; refresh: () => void }) {
  const t = useT();
  const [err, setErr] = useState<string | null>(initialErr ?? null);
  const [busy, setBusy] = useState(false);
  const local = loadTableSettings(pid);
  if (step === 1) {
    const submit = async (v: Step1Values) => {
      setBusy(true);
      setErr(null);
      try {
        patchTableSettings(pid, { highlight_s: v.highlight_s, figures: v.figures, projector: v.display });
        const { highlight_s: _h, ...settings } = v;
        void _h;
        await lobbyApi.settings(pid, settings, lb.revision);
        navigate(`/game?playthrough=${encodeURIComponent(pid)}`, true);
        refresh();
      } catch (e) {
        setErr(describeError(e));
      } finally {
        setBusy(false);
      }
    };
    return (
      <SettingsForm title={t('lobby.step1', { name: lb.campaign.name ?? lb.campaign.id })} min={lb.party.min_heroes} max={lb.party.max_heroes}
        deathModes={lb.party.death_modes} gm={lb.mode === 'gm'} initial={{ ...lb.settings, highlight_s: local.highlight_s }} busy={busy} err={err}
        onBack={() => navigate('/')} onSubmit={(v) => void submit(v)} />
    );
  }
  return <LobbyStep2 pid={pid} lb={lb} refresh={refresh} />;
}

function LobbyStep2({ pid, lb, refresh }: { pid: string; lb: Lobby; refresh: () => void }) {
  const t = useT();
  const [invite, setInvite] = useState<Invite | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const solo = lb.mode === 'solo';
  const s = lb.settings;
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
  const start = () => run(async () => {
    await lobbyApi.start(pid);
    const st = loadTableSettings(pid);
    if (st.projector) window.open(`/table/${encodeURIComponent(pid)}`, 'tb-table');
  });
  return (
    <section className="page-narrow lobby" data-testid="lobby-step2">
      <div className="row">
        <h2 className="grow">{t('lobby.step2')}</h2>
        <button onClick={() => navigate(`/game?playthrough=${encodeURIComponent(pid)}&step=1`)} data-testid="lobby-back-settings">{t('lobby.back_settings')}</button>
      </div>
      <p className="muted" data-testid="lobby-fixed">{t('lobby.fixed', { dice: t(`play.dice.${s.dice_mode}`), death: t(`lobby.death.${s.death_mode}`), n: s.hero_count })}</p>
      {!solo && (
        // D20: phones need the local network — offered right here, and a shown invitation is re-issued with the
        // real address/QR as soon as it is switched on
        <LanPanel testPrefix="lobby-lan" onChange={(on) => { if (invite) void run(async () => setInvite(on ? await lobbyApi.invite(pid, invite.role as 'hero' | 'gm_remote') : { ...invite, urls: [], qr_svg: null, lan_enabled: false })); }} />
      )}
      {!solo && (
        <div className="row">
          <button onClick={() => void run(async () => setInvite(await lobbyApi.invite(pid, 'hero')))} data-testid="lobby-invite">{t('lobby.invite_hero')}</button>
          {lb.mode === 'gm' && <button onClick={() => void run(async () => setInvite(await lobbyApi.invite(pid, 'gm_remote')))} data-testid="lobby-invite-gm">{t('lobby.invite_gm_remote')}</button>}
        </div>
      )}
      {invite && <InviteCard invite={invite} />}
      <ul className="seats" data-testid="lobby-seats">
        {lb.seats.map((seat) => (
          <li key={seat.seat} className="seat card-section" data-testid={`seat-${seat.seat}`}>
            <SeatRow seat={seat} lb={lb} />
            {solo && !seat.ready && <SoloSeat pid={pid} lb={lb} seat={seat} onChange={refresh} />}
            {solo && seat.ready && <button disabled={busy} onClick={() => void run(() => lobbyApi.ready(pid, seat.seat, false))}>{t('lobby.change')}</button>}
            {!solo && seat.claimed && seat.owner_kind === 'device' && !seat.connected && (
              <button disabled={busy} onClick={() => void run(() => lobbyApi.release(pid, seat.seat))} data-testid={`seat-release-${seat.seat}`}>{t('lobby.release')}</button>
            )}
          </li>
        ))}
      </ul>
      {lb.problems.length > 0 && (
        <ul className="muted small" data-testid="lobby-problems">
          {lb.problems.map((p, i) => <li key={i}>{t(`lobby.problem.${p.code}`, { seat: p.seat ?? '' })}</li>)}
        </ul>
      )}
      {err && <div className="notice err" role="alert" data-testid="lobby-error">{err}</div>}
      <div className="row">
        <span className="grow" />
        <button className="primary" disabled={busy || lb.problems.length > 0} onClick={() => void start()} data-testid="lobby-start">{t('lobby.start')}</button>
      </div>
    </section>
  );
}

export function InviteCard({ invite }: { invite: Invite }) {
  const t = useT();
  const alts = invite.alternatives ?? [];
  const [pick, setPick] = useState(0);
  const [big, setBig] = useState(false);
  const [copied, setCopied] = useState(false);
  const cur = alts[Math.min(pick, Math.max(0, alts.length - 1))];
  const qr = cur?.qr_svg ?? invite.qr_svg;
  const url = cur?.url ?? invite.urls[0];
  const copy = async () => {
    if (!url) return;
    try { await navigator.clipboard.writeText(url); setCopied(true); window.setTimeout(() => setCopied(false), 2500); } catch { setCopied(false); }
  };
  return (
    <div className="invite card-section" data-testid="lobby-pairing">
      {qr && (
        // P7: black on white, its own quiet zone, shown at its native whole-pixel size (never squeezed); a large view
        // for a phone held further away
        <button type="button" className="qr-button" onClick={() => setBig(true)} aria-label={t('lobby.qr_enlarge')} data-testid="lobby-qr">
          <span className="qr" aria-hidden="true" dangerouslySetInnerHTML={{ __html: qr }} />
          <span className="muted small">{t('lobby.qr_enlarge')}</span>
        </button>
      )}
      <div>
        <div>{t(`lobby.invite_role.${invite.role}`)}</div>
        <div>{t('lobby.code')} <strong className="code" data-testid="lobby-code">{invite.code}</strong></div>
        {url && (
          <div className="row small">
            <code className="grow" data-testid="lobby-url">{url}</code>
            <button type="button" className="small" onClick={() => void copy()} data-testid="lobby-copy">{copied ? t('lobby.copied') : t('lobby.copy_link')}</button>
          </div>
        )}
        {alts.length > 1 && (
          <fieldset className="small" data-testid="lobby-addresses">
            <legend>{t('lobby.address_pick')}</legend>
            {alts.map((a, i) => (
              <label key={a.url} className="row">
                <input type="radio" name="invite-address" checked={i === pick} onChange={() => setPick(i)} data-testid={`lobby-address-${i}`} />
                <span className="grow"><code>{a.address}</code> <span className="muted">{a.name ? `${a.name} · ` : ''}{t(`lobby.address_kind.${a.kind}`)}</span></span>
                {i === 0 && <span className="pill ok">{t('lobby.address_recommended')}</span>}
              </label>
            ))}
          </fieldset>
        )}
        {cur?.manual_url && <div className="muted small" data-testid="lobby-manual">{t('lobby.manual_entry', { url: cur.manual_url, code: invite.code })}</div>}
        {!invite.lan_enabled && <div className="notice small">{t('lobby.lan_off')}</div>}
        <div className="muted small">{t('lobby.phone_hint')}</div>
      </div>
      {big && qr && (
        <div className="qr-overlay" role="dialog" aria-label={t('lobby.qr_enlarge')} onClick={() => setBig(false)} data-testid="lobby-qr-big">
          <span className="qr qr-big" aria-hidden="true" dangerouslySetInnerHTML={{ __html: qr }} />
          <div className="qr-overlay-text">{t('lobby.code')} <strong>{invite.code}</strong> · {t('lobby.qr_close')}</div>
        </div>
      )}
    </div>
  );
}

export function SeatRow({ seat, lb }: { seat: LobbySeat; lb: Lobby }) {
  const t = useT();
  const cls = lb.classes.find((c) => c.id === seat.hero?.class_id)?.name ?? seat.hero?.class_id;
  return (
    <div className="row">
      <span className="grow"><strong>{seat.hero?.name ?? t('lobby.seat_n', { n: seat.position + 1 })}</strong> {cls && <span className="muted">{cls}</span>}{seat.mine && <span className="pill">{t('lobby.mine')}</span>}</span>
      <span className="muted small">{!seat.claimed ? t('lobby.free') : seat.owner_kind === 'pc' ? t('lobby.owner_pc') : t('lobby.owner_phone')}</span>
      {seat.claimed && seat.owner_kind === 'device' && <span className={`pill ${seat.connected ? 'ok' : 'err'}`}>{seat.connected ? t('lobby.connected') : t('lobby.disconnected')}</span>}
      <span className={`pill ${seat.ready ? 'ok' : ''}`} data-testid={`seat-ready-${seat.seat}`}>{seat.ready ? t('lobby.ready') : t('lobby.not_ready')}</span>
    </div>
  );
}

function SoloSeat({ pid, lb, seat, onChange }: { pid: string; lb: Lobby; seat: LobbySeat; onChange: () => void }) {
  const taken = useMemo(() => lb.seats.filter((s) => s.seat !== seat.seat && s.hero).map((s) => s.hero!.class_id), [lb.seats, seat.seat]);
  return (
    <HeroForm lb={lb} seat={seat} takenClasses={taken} testPrefix={`solo-${seat.seat}`} onSubmit={async (hero) => {
      if (!seat.claimed) await lobbyApi.claim(pid, seat.seat);
      await lobbyApi.hero(pid, seat.seat, hero);
      await lobbyApi.ready(pid, seat.seat, true);
      onChange();
    }} />
  );
}
