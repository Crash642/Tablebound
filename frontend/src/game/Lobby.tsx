/**
 * Lobby as two modals over the main menu (D1, ADR-0013 unchanged on the server):
 *  1. «Настройка партии» — hero count within the campaign range (the GM takes no hero slot), how the heroes are
 *     controlled without a GM (this computer — no phone needed — or phones), ONE dice type for the party (enemies
 *     always digital), the death rule (only those the campaign allows), the campaign voiceover choice (honestly
 *     unavailable when the campaign has none; text is always there), the play field (monitor / projector) and
 *     virtual or physical figures. The rules are fixed for the playthrough at start.
 *  2. «Участники партии» — seats: in solo the computer fills them itself; with phones each phone pairs by QR/code,
 *     picks its hero within class limits and marks ready. The server reports what is still missing; start fixes
 *     rules/dice/death/party for the whole session. Physical figures are placed only after the real map opens.
 */
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { v2, voiceState, type LaunchItem, type VoiceCoverage } from '../api/v2';
import { MainMenu } from '../app/MainMenu';
import { Modal } from '../app/menu/Modal';
import { navigate } from '../app/router';
import { describeError } from '../app/ui';
import { useT } from '../i18n';
import { lobby as lobbyApi, type Invite, type Lobby, type LobbySeat, type LobbySettings } from './api';
import { HeroForm } from './HeroForm';
import { LanPanel } from './LanPanel';
import { loadTableSettings, patchTableSettings } from './settings';

export type LaunchMode = 'gm' | 'no_gm' | 'solo' | 'free_table';
type Control = 'pc' | 'phone';

/** The server's mode of a launch. A free table needs neither a GM nor phones (owner's decision, 0.3.0 rework U27):
 * with a GM it is the GM mode, without one the heroes are led from this computer (solo) or from phones (no_gm). */
export function serverMode(m: LaunchMode, control?: Control, gm?: boolean): 'gm' | 'no_gm' | 'solo' {
  if (m === 'gm') return 'gm';
  if (m === 'free_table') return gm ? 'gm' : control === 'phone' ? 'no_gm' : 'solo';
  return control === 'pc' ? 'solo' : control === 'phone' ? 'no_gm' : m;
}

interface Step1Values extends LobbySettings { control: Control | null; voice: 'voice' | 'text'; gm?: boolean }

/** A segmented choice made of real radio inputs (keyboard, screen readers and `check()` keep working). */
function Seg<V extends string>({ name, value, options, onChange }: {
  name: string; value: V; onChange: (v: V) => void;
  options: { v: V; label: string; testId?: string; disabled?: boolean; title?: string }[];
}) {
  return (
    <div className="tb-seg" role="radiogroup">
      {options.map((o) => (
        <label key={o.v} className={`tb-seg-opt${value === o.v ? ' on' : ''}${o.disabled ? ' off' : ''}`} title={o.title}>
          <input type="radio" name={name} checked={value === o.v} disabled={o.disabled} onChange={() => onChange(o.v)} data-testid={o.testId} />
          {o.label}
        </label>
      ))}
    </div>
  );
}

function Param({ title, children, wide, testId }: { title: string; children: ReactNode; wide?: boolean; testId?: string }) {
  return (
    <fieldset className={`tb-param${wide ? ' wide' : ''}`} data-testid={testId}>
      <legend>{title}</legend>
      {children}
    </fieldset>
  );
}

function ParamsModal({ name, launch, initial, min, max, deathModes, allowedModes, controlFixed, voice, busy, err, onBack, onSubmit }: {
  name: string; launch: LaunchMode; initial: Step1Values; min: number; max: number; deathModes: string[]; allowedModes?: string[];
  voice?: VoiceCoverage;
  controlFixed: boolean; busy: boolean; err: string | null; onBack: () => void; onSubmit: (v: Step1Values) => void;
}) {
  const t = useT();
  const [v, setV] = useState<Step1Values>(initial);
  const set = (p: Partial<Step1Values>) => setV((o) => ({ ...o, ...p }));
  const free = launch === 'free_table';
  const noGm = launch === 'no_gm' || launch === 'solo' || (free && !v.gm);
  const withGm = launch === 'gm' || (free && !!v.gm);
  const allows = (m: string) => !allowedModes || allowedModes.includes(m);
  const count = (n: number) => set({ hero_count: Math.max(min, Math.min(max, n || min)) });
  const formId = 'lobby-params';
  return (
    <MainMenu modal={
      <Modal title={t('lobby.params.title')} onClose={() => navigate('/')} testId="lobby-step1"
        back={{ label: t('lobby.params.back'), onClick: onBack, testId: 'lobby-back' }}
        crumbs={<>{name} / <b>{t('lobby.params.crumb')}</b></>}
        footer={(
          <>
            <span className="tb-hint">{t('lobby.params.fixed_note')}</span>
            {err && <div className="notice err" role="alert" data-testid="lobby-error">{err}</div>}
            <button className="tb-btn primary big" style={{ width: 'auto' }} type="submit" form={formId} disabled={busy} data-testid="lobby-next">
              {t('lobby.params.next')}
              <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M9 5l7 7-7 7" stroke="currentColor" strokeWidth="2.4" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
            </button>
          </>
        )}>
        <form id={formId} className="tb-params" onSubmit={(e) => {
          e.preventDefault();
          onSubmit(v);
        }}>
          <Param title={t('lobby.heroes')} testId="param-heroes">
            <div className="tb-count">
              <button type="button" className="tb-icon-btn" onClick={() => count(v.hero_count - 1)} disabled={v.hero_count <= min} aria-label={t('lobby.count_less')}>−</button>
              <input id="lb-count" type="number" min={min} max={max} value={v.hero_count} aria-label={t('lobby.heroes')}
                onChange={(e) => count(Number(e.target.value))} data-testid="lobby-count" />
              <button type="button" className="tb-icon-btn" onClick={() => count(v.hero_count + 1)} disabled={v.hero_count >= max} aria-label={t('lobby.count_more')}>+</button>
            </div>
            <p>{t('lobby.heroes_hint', { min, max })}{withGm ? ` ${t('lobby.gm_not_slot')}` : ''}</p>
          </Param>
          {free && (
            <Param title={t('lobby.gm')} testId="param-gm">
              {controlFixed
                ? <p data-testid="lobby-gm-fixed">{t(v.gm ? 'lobby.gm.with' : 'lobby.gm.none')}</p>
                : (
                  <Seg name="gm" value={v.gm ? 'with' : 'none'} onChange={(g) => set({ gm: g === 'with', control: g === 'with' ? null : (v.control ?? (allows('solo') ? 'pc' : 'phone')) })} options={[
                    { v: 'none', label: t('lobby.gm.none'), testId: 'lobby-gm-none', disabled: !allows('solo') && !allows('no_gm') },
                    { v: 'with', label: t('lobby.gm.with'), testId: 'lobby-gm-with', disabled: !allows('gm') },
                  ]} />
                )}
              <p>{t(v.gm ? 'lobby.gm.with_hint' : 'lobby.gm.none_hint')}</p>
            </Param>
          )}
          {noGm && (
            <Param title={t('lobby.control')} testId="param-control">
              {controlFixed
                ? <p data-testid="lobby-control-fixed">{t(`lobby.control.fixed.${v.control ?? 'phone'}`)}</p>
                : (
                  <Seg name="control" value={v.control ?? 'pc'} onChange={(c) => set({ control: c })} options={[
                    { v: 'pc', label: t('lobby.control.pc'), testId: 'devices-pc', disabled: !allows('solo'), title: allows('solo') ? undefined : t('lobby.control.not_allowed') },
                    { v: 'phone', label: t(v.hero_count > 1 ? 'lobby.control.phones' : 'lobby.control.phone'), testId: 'devices-phones', disabled: !allows('no_gm'), title: allows('no_gm') ? undefined : t('lobby.control.not_allowed') },
                  ]} />
                )}
              <p>{t(v.control === 'phone' ? 'lobby.control.phone_hint' : 'lobby.control.pc_hint')}</p>
              {v.control !== 'phone' && v.hero_count > 1 && (
                // audit: the PC may lead several heroes (the engine supports it) — say so plainly, no new limit
                <p className="tb-hint" data-testid="lobby-pc-party">{t('lobby.control.pc_party', { n: v.hero_count })}</p>
              )}
            </Param>
          )}
          <Param title={t('lobby.dice')} testId="param-dice">
            <Seg name="dice" value={v.dice_mode} onChange={(d) => set({ dice_mode: d })} options={(['digital', 'physical'] as const).map((d) => ({ v: d, label: t(`play.dice.${d}`), testId: `lobby-dice-${d}` }))} />
            <p>{t('lobby.dice_hint')}</p>
          </Param>
          <Param title={t('lobby.death')} testId="param-death">
            <Seg name="death" value={v.death_mode} onChange={(d) => set({ death_mode: d })} options={(['permadeath', 'lenient'] as const).map((d) => ({
              v: d, label: t(`lobby.death.${d}`), testId: `lobby-death-${d}`, disabled: !deathModes.includes(d), title: deathModes.includes(d) ? undefined : t('lobby.death.not_allowed'),
            }))} />
            <p>{t('lobby.death_hint')}</p>
          </Param>
          {noGm && (
            <Param title={t('lobby.voice')} testId="param-voice">
              <Seg name="voice" value={v.voice} onChange={(x) => set({ voice: x })} options={[
                { v: 'voice', label: t('lobby.voice.on'), testId: 'lobby-voice-on', disabled: !voice?.voiced, title: voice?.voiced ? undefined : t('lobby.voice.none') },
                { v: 'text', label: t('lobby.voice.text'), testId: 'lobby-voice-text' },
              ]} />
              <p data-testid="lobby-voice-note" data-state={voiceState(voice)}>{t(`lobby.voice.${voiceState(voice)}`, { n: voice?.voiced ?? 0, m: voice?.points ?? 0 })}</p>
              {voice?.fixture && <p className="tb-hint" data-testid="lobby-voice-fixture">{t('lobby.voice.fixture')}</p>}
            </Param>
          )}
          <Param title={t('lobby.field')} testId="param-field" wide={!noGm}>
            <div className="seg-label" data-testid="lobby-screen-label">{t('lobby.screen')}</div>
            <Seg name="screen" value={v.display ? 'projector' : 'monitor'} onChange={(s) => set({ display: s === 'projector' })} options={[
              { v: 'monitor', label: t('lobby.screen.monitor'), testId: 'lobby-screen-monitor' },
              { v: 'projector', label: t('lobby.screen.projector'), testId: 'lobby-projector' },
            ]} />
            <p>{t(v.display ? 'lobby.screen.projector_hint' : 'lobby.screen.monitor_hint')}</p>
            <div className="seg-label" data-testid="lobby-figures-label">{t('lobby.figures')}</div>
            <Seg name="figures" value={v.figures} onChange={(f) => set({ figures: f })} options={(['virtual', 'physical'] as const).map((f) => ({ v: f, label: t(`lobby.figures.${f}`), testId: `lobby-figures-${f}` }))} />
            <p>{t(v.figures === 'physical' ? 'lobby.figures.physical_hint' : 'lobby.figures.virtual_hint')}</p>
          </Param>
        </form>
      </Modal>
    } />
  );
}

/** With no recordings there is nothing to choose: the game keeps no word of it and follows the campaign (its voice, once it has one).
 * A «text» nobody has chosen would stay with the game for good. */
export const voiceChoice = (v: 'voice' | 'text', voice?: VoiceCoverage): 'voice' | 'text' | undefined => (voice?.voiced ? v : undefined);

function localOf(v: Step1Values, voice?: VoiceCoverage, launch?: LaunchMode) {
  return { figures: v.figures, projector: v.display, voice: voiceChoice(v.voice, voice), ...(launch ? { launch_mode: launch } : {}) };
}

function settingsOf(v: Step1Values, voice?: VoiceCoverage): LobbySettings {
  return { hero_count: v.hero_count, dice_mode: v.dice_mode, death_mode: v.death_mode, display: v.display, figures: v.figures, voice: voiceChoice(v.voice, voice) };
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
  const back = () => navigate(`/start?mode=${mode}&campaign=${encodeURIComponent(campaign)}&version=${version}`);
  if (!card) {
    return (
      <MainMenu modal={
        <Modal title={t('lobby.params.title')} onClose={() => navigate('/')} back={{ label: t('lobby.params.back'), onClick: back }} testId="lobby-step1-loading">
          <p className="tb-hint" aria-busy={!err} role={err ? 'alert' : undefined}>{err ?? t('common.loading')}</p>
        </Modal>
      } />
    );
  }
  const min = card.players?.min ?? 1, max = card.players?.max ?? 1;
  const modes = card.modes;
  // a free table starts without a GM (owner's decision): nobody is required to lead it
  const noGm = mode === 'no_gm' || mode === 'solo' || mode === 'free_table';
  // without a GM the default is this computer (no phone needed) when the campaign allows it
  const control: Control | null = !noGm ? null : mode === 'solo' ? 'pc' : (!modes || modes.includes('solo') ? 'pc' : 'phone');
  const submit = async (v: Step1Values) => {
    setBusy(true);
    setErr(null);
    try {
      // one request: the server checks the choice against the campaign first, a refusal leaves nothing behind
      const lb = await lobbyApi.create(campaign, card.version, serverMode(mode, v.control ?? undefined, v.gm), settingsOf(v, card.voice));
      patchTableSettings(lb.playthrough_id, localOf(v, card.voice, mode));
      navigate(`/game?playthrough=${encodeURIComponent(lb.playthrough_id)}`, true);
    } catch (e) {
      setErr(describeError(e));
    } finally {
      setBusy(false);
    }
  };
  const deathModes = card.death_modes?.length ? card.death_modes : ['permadeath', 'lenient'] as const;
  return (
    <ParamsModal name={card.name} launch={mode} min={min} max={max} deathModes={[...deathModes]} allowedModes={modes} controlFixed={false} voice={card.voice}
      initial={{ hero_count: min, dice_mode: 'digital', death_mode: deathModes.includes('permadeath') ? 'permadeath' : deathModes[0], display: false, figures: 'virtual', control, voice: card.voice?.voiced ? 'voice' : 'text', gm: false }}
      busy={busy} err={err} onBack={back} onSubmit={(v) => void submit(v)} />
  );
}

/** Lobby of an existing playthrough: step 1 (`step=1`) or step 2 (seats). */
export function LobbyPage({ pid, lb, step, initialErr, refresh }: { pid: string; lb: Lobby; step: 1 | 2; initialErr?: string | null; refresh: () => void }) {
  const [err, setErr] = useState<string | null>(initialErr ?? null);
  const [busy, setBusy] = useState(false);
  const local = loadTableSettings(pid);
  if (step === 1) {
    const submit = async (v: Step1Values) => {
      setBusy(true);
      setErr(null);
      try {
        patchTableSettings(pid, localOf(v, lb.campaign.voice));
        await lobbyApi.settings(pid, settingsOf(v, lb.campaign.voice), lb.revision);
        navigate(`/game?playthrough=${encodeURIComponent(pid)}`, true);
        refresh();
      } catch (e) {
        setErr(describeError(e));
      } finally {
        setBusy(false);
      }
    };
    const launch: LaunchMode = (local.launch_mode as LaunchMode | undefined) ?? lb.mode;
    return (
      <ParamsModal name={lb.campaign.name ?? lb.campaign.id} launch={launch === 'gm' || launch === 'free_table' ? launch : lb.mode} min={lb.party.min_heroes} max={lb.party.max_heroes}
        deathModes={lb.party.death_modes} controlFixed voice={lb.campaign.voice}
        initial={{ ...lb.settings, control: lb.mode === 'solo' ? 'pc' : lb.mode === 'no_gm' ? 'phone' : null, gm: lb.mode === 'gm', voice: lb.settings.voice ?? local.voice ?? (lb.campaign.voice?.voiced ? 'voice' : 'text') }} busy={busy} err={err}
        onBack={() => navigate('/')} onSubmit={(v) => void submit(v)} />
    );
  }
  return <MainMenu modal={<LobbyStep2 pid={pid} lb={lb} refresh={refresh} />} />;
}

/** D1-06: a saved game continued with phones — each phone takes the seat of an EXISTING hero (no new hero). */
/** D1-06 hand-over: phones take the saved heroes. `onBack` returns to the choice of control (this computer stays a
 * safe way to continue: nothing is recreated, the phones that joined meanwhile are revoked by the server). */
export function HandoverLobby({ pid, lb, refresh, onContinue, onBack }: { pid: string; lb: Lobby; refresh: () => void; onContinue: () => Promise<void>; onBack: () => void }) {
  return <MainMenu modal={<LobbyStep2 pid={pid} lb={lb} refresh={refresh} onContinue={onContinue} onBack={onBack} />} />;
}

function LobbyStep2({ pid, lb, refresh, onContinue, onBack }: { pid: string; lb: Lobby; refresh: () => void; onContinue?: () => Promise<void>; onBack?: () => void }) {
  const t = useT();
  const [invite, setInvite] = useState<Invite | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const solo = lb.mode === 'solo';
  const s = lb.settings;
  const ready = lb.seats.filter((x) => x.ready).length;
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
  const handover = !!onContinue;
  const gmRest = handover && lb.mode === 'gm' && lb.problems.length > 0;      // S2: the GM plays the heroes nobody has taken
  const start = () => run(async () => {
    if (onContinue) return onContinue();
    await lobbyApi.start(pid);
    const st = loadTableSettings(pid);
    if (st.projector) window.open(`/table/${encodeURIComponent(pid)}`, 'tb-table');
  });
  return (
    <Modal title={t(handover ? 'lobby.handover.title' : 'lobby.step2.title')} onClose={() => navigate('/')} testId={handover ? 'lobby-handover' : 'lobby-step2'}
      back={handover ? (onBack ? { label: t('lobby.handover.back'), onClick: onBack, testId: 'handover-back' } : undefined) : { label: t('lobby.step2.back'), onClick: () => navigate(`/game?playthrough=${encodeURIComponent(pid)}&step=1`), testId: 'lobby-back-settings' }}
      crumbs={<>{lb.campaign.name ?? lb.campaign.id} / <b>{t(handover ? 'lobby.handover.crumb' : 'lobby.step2.crumb')}</b></>}
      footer={(
        <>
          <span className="tb-hint">{gmRest ? t('lobby.handover.gm_rest') : lb.problems.length ? t('lobby.start_when_ready') : t('lobby.all_ready')}</span>
          {err && <div className="notice err" role="alert" data-testid="lobby-error">{err}</div>}
          <button className="tb-btn primary big" style={{ width: 'auto' }} disabled={busy || (lb.problems.length > 0 && !gmRest)} onClick={() => void start()} data-testid="lobby-start">
            {t(handover ? 'lobby.handover.continue' : 'lobby.start')}
            <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M9 5l7 7-7 7" stroke="currentColor" strokeWidth="2.4" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
          </button>
        </>
      )}>
      <div className="tb-status" data-testid="lobby-status">
        <span className="tb-status-dot" aria-hidden="true" />
        <div>
          <strong>{t(solo ? 'lobby.status.local' : lb.mode === 'gm' ? 'lobby.status.gm' : 'lobby.status.phones')}</strong>
          <div className="tb-hint">{t(handover ? 'lobby.handover.hint' : solo ? 'lobby.status.local_hint' : 'lobby.status.phones_hint')}</div>
          <div className="tb-hint" data-testid="lobby-ready-count">{t('lobby.ready_count', { ready, count: lb.seats.length })}</div>
        </div>
      </div>
      <p className="tb-fixed" data-testid="lobby-fixed">{t('lobby.fixed', { dice: t(`play.dice.${s.dice_mode}`), death: t(`lobby.death.${s.death_mode}`), n: s.hero_count })}</p>
      {!solo && (
        // D20: phones need the local network — offered right here, and a shown invitation is re-issued with the
        // real address/QR as soon as it is switched on
        <LanPanel testPrefix="lobby-lan" onChange={(on) => { if (invite) void run(async () => setInvite(on ? await lobbyApi.invite(pid, invite.role as 'hero' | 'gm_remote') : { ...invite, urls: [], qr_svg: null, lan_enabled: false })); }}>
          <div className="row">
            <button className="primary" onClick={() => void run(async () => setInvite(await lobbyApi.invite(pid, 'hero')))} data-testid="lobby-invite">{t('lobby.invite_hero')}</button>
            {lb.mode === 'gm' && <button onClick={() => void run(async () => setInvite(await lobbyApi.invite(pid, 'gm_remote')))} data-testid="lobby-invite-gm">{t('lobby.invite_gm_remote')}</button>}
          </div>
          {invite && <InviteCard invite={invite} />}
        </LanPanel>
      )}
      <ul className="tb-seats seats" data-testid="lobby-seats">
        {lb.seats.map((seat) => (
          <li key={seat.seat} className="seat card-section" data-testid={`seat-${seat.seat}`}>
            <SeatRow seat={seat} lb={lb} />
            {solo && !seat.ready && <SoloSeat pid={pid} lb={lb} seat={seat} onChange={refresh} />}
            {solo && seat.ready && <button disabled={busy} onClick={() => void run(() => lobbyApi.ready(pid, seat.seat, false))}>{t('lobby.change')}</button>}
            {!solo && !seat.claimed && <p className="muted">{t('lobby.waiting_phone')}</p>}
            {!solo && seat.claimed && seat.owner_kind === 'device' && !seat.connected && (
              <button disabled={busy} onClick={() => void run(() => lobbyApi.release(pid, seat.seat))} data-testid={`seat-release-${seat.seat}`}>{t('lobby.release')}</button>
            )}
          </li>
        ))}
      </ul>
      {lb.problems.length > 0 && (
        <ul className="tb-problems" data-testid="lobby-problems">
          {lb.problems.map((p, i) => <li key={i}>{t(`lobby.problem.${p.code}`, { seat: seatLabel(lb, p.seat, t) })}</li>)}
        </ul>
      )}
    </Modal>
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
  useEffect(() => {
    if (!big) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        setBig(false);
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [big]);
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
        {invite.pin && <div className="invite-pin">{t('lobby.pin')} <strong className="pin" data-testid="lobby-pin">{invite.pin.slice(0, 3)} {invite.pin.slice(3)}</strong>
          <span className="muted small"> {t('lobby.pin_hint', { n: invite.pin_minutes ?? 5 })}</span></div>}
        <div className="small">{t('lobby.code')} <strong className="code" data-testid="lobby-code">{invite.code}</strong></div>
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
                {i === 0 && <>{' '}<span className="pill ok">{t('lobby.address_recommended')}</span></>}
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
          <div className="qr-overlay-text">{invite.pin ? <>{t('lobby.pin')} <strong>{invite.pin.slice(0, 3)} {invite.pin.slice(3)}</strong></> : <>{t('lobby.code')} <strong>{invite.code}</strong></>} · {t('lobby.qr_close')}</div>
        </div>
      )}
    </div>
  );
}

/** UX audit: a problem names the hero or «Место N», never the internal seat id. */
export function seatLabel(lb: Lobby, id: string | undefined, t: (k: string, p?: Record<string, string | number>) => string): string {
  const s = lb.seats.find((x) => x.seat === id);
  if (!s) return '';
  return s.hero?.name ?? t('lobby.seat_n', { n: s.position + 1 });
}

export function SeatRow({ seat, lb }: { seat: LobbySeat; lb: Lobby }) {
  const t = useT();
  const cls = lb.classes.find((c) => c.id === seat.hero?.class_id)?.name ?? seat.hero?.class_id;
  return (
    <div className="row">
      <span className="grow"><strong>{seat.hero?.name ?? t('lobby.seat_n', { n: seat.position + 1 })}</strong> {cls && <span className="muted">{cls}</span>}{seat.mine && <>{' '}<span className="pill">{t('lobby.mine')}</span></>}</span>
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
