/**
 * `/settings` (§6.5, D1): a modal over the main menu. Общие (language, reduced motion, local network), Игра (grid
 * contrast 10–100 % with the two-contour sample, how long the table highlights a physical figure's cell, the move
 * highlight on the personal map, projector correction), Звук (master, music — the menu ambience follows it —,
 * effects, voice; output window; the honest menu-track slot), Проектор (the existing calibration flow, reused as
 * is), Модули (local LLM/TTS shown honestly). Technical settings never change game outcomes.
 */
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api } from '../api/http';
import { v2, type ModuleInfo } from '../api/v2';
import { MainMenu } from '../app/MainMenu';
import { Modal } from '../app/menu/Modal';
import { shareLevels } from '../game/sound/levels';
import { MENU_AUDIO_SLOT, menuAudioPresent, publishAudio } from '../app/menu/useMenuAudio';
import { navigate, setQuery, useRoute } from '../app/router';
import { describeError, isMissing, LoadState, NotAvailable, useLoad } from '../app/ui';
import { CalibrationTab } from '../calibration/CalibrationTab';
import { gridStyle } from '../game/Board';
import { LanPanel } from '../game/LanPanel';
import { errorText as calibrationErrorText, type CalibrationCtx } from '../calibration/ui';
import type { DiceLook } from '../game/dice/cast';
import { LookPick } from '../game/dice/LookPick';
import { wordsOf, type Words } from '../game/Subtitles';
import { TableText } from '../game/TableText';
import { applyMotion, setLanguage, useT } from '../i18n';
import { publicFromSession } from '../shared/protocol';
import { useSession } from '../state/session';

const TABS = ['general', 'game', 'sound', 'projector', 'modules'] as const;
type Tab = (typeof TABS)[number];

interface AppSettings {
  schema: number;
  language: 'ru' | 'en';
  ui_scale: number;
  audio: { master: number; music: number; ambience: number; sfx: number; voice?: number; muted: boolean };
  motion?: { dice_animation: boolean; reduced_motion: 'system' | 'on' | 'off' };
  hardware: { default_profile_id: string; projector_display_hint: string | null; audio_output: 'game_window' | 'projector_window' };
  gameplay?: { show_moves: boolean; projector_correction: boolean; grid_contrast?: number; figure_highlight_s?: number; event_hide_grid?: boolean; projector_text?: boolean; projector_text_mode?: Words['mode']; projector_text_size?: number; projector_text_back?: number; dice_look?: DiceLook };
  [k: string]: unknown;
}

export const HIGHLIGHT_CHOICES = [3, 5, 10, 15, 30] as const;

/** `/settings` — a large modal over the main menu (D1); the projector calibration gets the full-size modal. */
export function SettingsPage() {
  const t = useT();
  const route = useRoute();
  const tab: Tab = (TABS as readonly string[]).includes(route.query.get('tab') ?? '') ? (route.query.get('tab') as Tab) : 'general';
  return (
    <MainMenu modal={
      <Modal title={t('menu.settings')} onClose={() => navigate('/')} size={tab === 'projector' ? 'full' : 'large'} testId="settings-modal">
        <nav className="tb-tabs" role="tablist" aria-label={t('menu.settings')}>
          {TABS.map((x) => (
            <button key={x} role="tab" aria-selected={tab === x} className={tab === x ? 'on' : ''} onClick={() => setQuery('tab', x)} data-testid={`settings-tab-${x}`}>{t(`settings.tab.${x}`)}</button>
          ))}
        </nav>
        {(tab === 'general' || tab === 'game' || tab === 'sound') && <SettingsTabs tab={tab} />}
        {tab === 'projector' && <Projector />}
        {tab === 'modules' && <Modules />}
      </Modal>
    } />
  );
}

function SettingsTabs({ tab }: { tab: 'general' | 'game' | 'sound' }) {
  const loaded = useLoad((s) => api.get<AppSettings>('/api/settings', s), 'settings');
  return <LoadState value={loaded} testId="settings">{(s) => <SettingsForm initial={s} tab={tab} />}</LoadState>;
}

function Row({ label, hint, children, htmlFor }: { label: string; hint?: ReactNode; children: ReactNode; htmlFor?: string }) {
  return (
    <div className="tb-set-row">
      <label className="tb-set-label" htmlFor={htmlFor}>{label}{hint && <small>{hint}</small>}</label>
      <div>{children}</div>
    </div>
  );
}

/** A two-contour grid sample at the chosen contrast (the same drawing as the play field). */
/** The same two contours as the play field (gridStyle), over light art, dark art and the closed fog (right column). */
function GridPreview({ contrast }: { contrast: number }) {
  const gs = gridStyle(contrast);
  const lines = [0, 40, 80, 120, 160, 200, 240];
  const grid = (color: string, w: number, k: string) => (
    <g key={k} stroke={color} strokeWidth={w}>
      {lines.map((x) => <line key={`v${x}`} x1={x} y1="0" x2={x} y2="160" />)}
      {lines.slice(0, 5).map((y) => <line key={`h${y}`} x1="0" y1={y} x2="240" y2={y} />)}
    </g>
  );
  return (
    <svg className="tb-grid-preview" viewBox="0 0 240 160" aria-hidden="true" data-testid="grid-preview" data-contrast={contrast}>
      <rect width="240" height="160" fill="#4f6b45" />
      <rect x="80" y="40" width="80" height="80" fill="#c9b88f" />
      <rect x="0" y="120" width="120" height="40" fill="#3d5b6b" />
      <rect x="160" y="0" width="80" height="160" fill="#07080a" />
      {grid(gs.dark, gs.darkW, 'd')}
      {grid(gs.light, gs.lightW, 'l')}
    </svg>
  );
}

function SettingsForm({ initial, tab }: { initial: AppSettings; tab: 'general' | 'game' | 'sound' }) {
  const t = useT();
  const [s, setS] = useState(initial);
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);
  const menuAudio = useLoad((sig) => menuAudioPresent(sig), 'menu-audio');
  // D0-10: the menu under this modal hears every volume / mute change at once, also while a slider moves.
  // The user's own changes are published inside their input handler: Safari starts audio only from within
  // the gesture, an effect after the render is too late. The effect carries values the server returns.
  useEffect(() => { shareLevels(); publishAudio(s.audio); }, [s.audio]);      // this page may stand in a tab of its own beside the game
  const output = s.hardware.audio_output;                                     // also a reset and a refused save: open game windows follow live
  useEffect(() => { window.dispatchEvent(new CustomEvent('tb-audio-settings', { detail: { output } })); }, [output]);
  const audioInput = (audio: AppSettings['audio']): AppSettings => {
    publishAudio(audio);
    return { ...s, audio };
  };
  const put = useCallback(async (next: AppSettings) => {
    const prev = s;
    setS(next);
    try {
      const saved = await api.put<AppSettings>('/api/settings', next);
      setS(saved);
      setLanguage(saved.language);
      applyMotion(saved.motion?.reduced_motion, saved.motion?.dice_animation);
      setMsg({ kind: 'ok', text: t('settings.saved') });
    } catch (e) {
      setS(prev);
      setMsg({ kind: 'err', text: describeError(e) });
    }
  }, [s, t]);
  const gp = { show_moves: true, projector_correction: false, grid_contrast: 75, figure_highlight_s: 10, event_hide_grid: false, projector_text: true, projector_text_mode: 'auto' as Words['mode'], projector_text_size: 100, projector_text_back: 72, dice_look: 'bone' as DiceLook, ...(s.gameplay ?? {}) };
  const setGp = (p: Partial<typeof gp>, save = true) => {
    const next = { ...s, gameplay: { ...gp, ...p } };
    if (save) void put(next);
    else setS(next);
  };
  const vol = (k: 'master' | 'music' | 'ambience' | 'sfx' | 'voice') => {
    const value = Math.round((s.audio[k] ?? 0.8) * 100);
    // the menu's own fire, lake and answers are part of «Атмосфера» and «Эффекты»; the optional track is «Музыка»
    const track = menuAudio.data === undefined ? t('common.loading') : t(menuAudio.data ? 'settings.audio.menu_track_on' : 'settings.audio.menu_track_off', { path: MENU_AUDIO_SLOT });
    const hint = k === 'music' ? <span data-testid="menu-audio-slot">{track}</span> : k === 'master' ? undefined : t(`settings.audio.${k}_hint`);
    return (
      <Row key={k} label={t(`settings.audio.${k}`)} hint={hint} htmlFor={`vol-${k}`}>
        <div className="tb-range">
          <input id={`vol-${k}`} type="range" min={0} max={100} value={value} data-testid={`vol-${k}`}
            onChange={(e) => setS(audioInput({ ...s.audio, [k]: Number(e.target.value) / 100 }))}
            onPointerUp={() => void put(s)} onKeyUp={() => void put(s)} />
          <output>{value}%</output>
        </div>
      </Row>
    );
  };
  return (
    <section className="tb-set" data-testid={`settings-${tab}`}>
      {tab === 'general' && (
        <>
          <Row label={t('settings.language')} htmlFor="set-lang">
            <select id="set-lang" value={s.language} onChange={(e) => void put({ ...s, language: e.target.value as AppSettings['language'] })} data-testid="language">
              <option value="ru">{t('settings.lang.ru')}</option>
              <option value="en">{t('settings.lang.en')}</option>
            </select>
          </Row>
          <Row label={t('settings.motion')} hint={t('settings.motion_hint')} htmlFor="set-motion">
            <select id="set-motion" value={s.motion?.reduced_motion ?? 'system'} data-testid="setting-motion"
              onChange={(e) => void put({ ...s, motion: { dice_animation: s.motion?.dice_animation ?? true, reduced_motion: e.target.value as 'system' | 'on' | 'off' } })}>
              {(['system', 'on', 'off'] as const).map((m) => <option key={m} value={m}>{t(`settings.motion.${m}`)}</option>)}
            </select>
          </Row>
          <h3>{t('lan.title')}</h3>
          <LanPanel testPrefix="settings-lan" helpOpen />
        </>
      )}
      {tab === 'game' && (
        <>
          <Row label={t('settings.grid_contrast')} hint={t('settings.grid_contrast_hint')} htmlFor="set-grid">
            <div className="tb-range">
              <input id="set-grid" type="range" min={10} max={100} step={5} value={gp.grid_contrast} data-testid="setting-grid-contrast"
                onChange={(e) => setGp({ grid_contrast: Number(e.target.value) }, false)}
                onPointerUp={() => void put(s)} onKeyUp={() => void put(s)} />
              <output data-testid="setting-grid-contrast-value">{gp.grid_contrast}%</output>
            </div>
            <GridPreview contrast={gp.grid_contrast} />
          </Row>
          <Row label={t('settings.highlight_time')} hint={t('settings.highlight_time_hint')} htmlFor="set-hl">
            <select id="set-hl" value={gp.figure_highlight_s} onChange={(e) => setGp({ figure_highlight_s: Number(e.target.value) })} data-testid="setting-highlight-time">
              {HIGHLIGHT_CHOICES.map((n) => <option key={n} value={n}>{t('settings.seconds', { count: n })}</option>)}
            </select>
          </Row>
          <Row label={t('settings.gameplay.dice_look')} hint={t('settings.gameplay.dice_look_hint')}>
            <LookPick value={gp.dice_look} onPick={(dice_look) => setGp({ dice_look })} />
          </Row>
          <Row label={t('settings.gameplay.event_hide_grid')} hint={t('settings.gameplay.event_hide_grid_hint')}>
            <label className="toggle"><input type="checkbox" checked={gp.event_hide_grid} data-testid="setting-event-hide-grid"
              onChange={(e) => setGp({ event_hide_grid: e.target.checked })} /> {t(gp.event_hide_grid ? 'settings.on' : 'settings.off')}</label>
          </Row>
          <Row label={t('settings.gameplay.show_moves')} hint={t('settings.gameplay.show_moves_hint')}>
            <label className="toggle"><input type="checkbox" checked={gp.show_moves} data-testid="setting-show-moves"
              onChange={(e) => setGp({ show_moves: e.target.checked })} /> {t(gp.show_moves ? 'settings.on' : 'settings.off')}</label>
          </Row>
          <Row label={t('settings.gameplay.projector_correction')} hint={t('settings.gameplay.projector_correction_hint')}>
            <label className="toggle"><input type="checkbox" checked={gp.projector_correction} data-testid="setting-projector-correction"
              onChange={(e) => setGp({ projector_correction: e.target.checked })} /> {t(gp.projector_correction ? 'settings.on' : 'settings.off')}</label>
          </Row>
          <Row label={t('settings.gameplay.projector_text')} hint={t('settings.gameplay.projector_text_hint')}>
            <TableText words={wordsOf(gp)} onPick={(c) => setGp(c)} />
          </Row>
        </>
      )}
      {tab === 'sound' && (
        <>
          <p className="tb-hint">{t('settings.audio_hint')}</p>
          {(['master', 'music', 'ambience', 'sfx', 'voice'] as const).map(vol)}
          <Row label={t('settings.audio.muted')}>
            <label className="toggle"><input type="checkbox" checked={s.audio.muted} onChange={(e) => void put(audioInput({ ...s.audio, muted: e.target.checked }))} data-testid="audio-muted" /> {t('settings.audio.muted_on')}</label>
          </Row>
          <Row label={t('settings.audio.output')} hint={t('settings.audio.output_hint')} htmlFor="set-out">
            <select id="set-out" value={s.hardware.audio_output} onChange={(e) => {
              void put({ ...s, hardware: { ...s.hardware, audio_output: e.target.value as AppSettings['hardware']['audio_output'] } });
            }} data-testid="audio-output">
              <option value="game_window">{t('settings.audio.output.game_window')}</option>
              <option value="projector_window">{t('settings.audio.output.projector_window')}</option>
            </select>
          </Row>
        </>
      )}
      <div className="row">
        <button onClick={async () => {
          try {
            const r = await api.post<AppSettings>('/api/settings/reset');
            setS(r);
            setLanguage(r.language);
            applyMotion(r.motion?.reduced_motion, r.motion?.dice_animation);
            setMsg({ kind: 'ok', text: t('settings.reset_done') });
          } catch (e) {
            setMsg({ kind: 'err', text: describeError(e) });
          }
        }} data-testid="settings-reset">{t('settings.reset')}</button>
      </div>
      {msg && <div className={`notice ${msg.kind}`} role="status" data-testid="settings-msg">{msg.text}</div>}
    </section>
  );
}

interface Screen { index: number; x: number; y: number; width: number; height: number }
interface PyApi { screens?: () => Promise<Screen[]>; open_projector?: (i?: number) => Promise<unknown> }

/** The existing calibration flow (gm/CalibrationTab) on the live projection state; nothing re-implemented. */
function Projector() {
  const t = useT();
  const [note, setNote] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);
  const { state, status, displays, send, sessionId } = useSession('gm');
  const pub = useMemo(() => (state ? publicFromSession(state) : null), [state]);
  const notify = useCallback((kind: 'ok' | 'err', text: string) => setNote({ kind, text }), []);
  const run = useCallback(async (type: string, payload: object, okText?: string) => {
    const r = await send(type, payload);
    if (r.status === 'committed') { if (okText) notify('ok', okText); } else notify('err', calibrationErrorText(r));
    return r;
  }, [send, notify]);
  return (
    <div className="settings-projector">
      <Screens />
      {note && <div className={`notice ${note.kind}`} role="status" onClick={() => setNote(null)}>{note.text}</div>}
      {!state || !sessionId
        ? <p className="muted">{status === 'offline' ? t('settings.projector.offline') : status === 'unauthorized' ? t('settings.projector.unauthorized') : t('common.loading')}</p>
        : <div className="calibration-host"><CalibrationTab ctx={{ state, run, notify } as CalibrationCtx} pub={pub} displays={displays} /></div>}
    </div>
  );
}

function Screens() {
  const t = useT();
  const py = (window as unknown as { pywebview?: { api?: PyApi } }).pywebview?.api;
  const screens = useLoad(async () => (py?.screens ? await py.screens() : null), 'screens');
  if (!py?.screens) {
    return (
      <div className="notice" data-testid="screens-browser">
        {t('settings.projector.browser')}{' '}
        <button onClick={() => window.open('/display', 'tabletop-display', 'popup,width=960,height=540')}>{t('settings.projector.open_display')}</button>
      </div>
    );
  }
  return (
    <LoadState value={screens}>
      {(list) => (
        <div className="notice" data-testid="screens">
          <strong>{t('settings.projector.screens', { count: list?.length ?? 0 })}</strong>
          <ul className="mini-list">
            {(list ?? []).map((s) => (
              <li key={s.index}>
                {t('settings.projector.screen', { n: s.index + 1, w: s.width, h: s.height })}
                <button onClick={() => void py.open_projector?.(s.index)}>{t('settings.projector.open_here')}</button>
              </li>
            ))}
          </ul>
          {(list?.length ?? 0) < 2 && <p className="muted">{t('settings.projector.single')}</p>}
        </div>
      )}
    </LoadState>
  );
}

/** Candidate status endpoints for optional local modules; the first that exists is used. */
/** Status label of a module from the server's honest detection (GET /api/v2/modules). */
function moduleState(m: ModuleInfo): { key: string; tone: string } {
  if (m.status === 'installed' && m.available === true) return { key: 'available', tone: 'ok' };
  if (m.status === 'installed' && m.available === null) return { key: 'not_probed', tone: 'warn' };
  if (m.status === 'installed') return { key: 'installed_unused', tone: 'warn' };
  if (m.status === 'unavailable') return { key: 'unavailable', tone: 'offline' };
  return { key: 'not_installed', tone: '' };
}

const mb = (v: number | null | undefined) => (v == null ? '—' : `${Math.round(v / 1024 * 10) / 10}`);

function Modules() {
  const t = useT();
  const loaded = useLoad(() => v2.modules(true), 'modules');
  const hw = loaded.data?.hardware;
  return (
    <section className="page-narrow" data-testid="settings-modules">
      <div className="row">
        <p className="muted grow">{loaded.data?.core.detail ?? t('settings.modules.core')}</p>
        <button onClick={loaded.reload} disabled={loaded.loading} data-testid="modules-recheck">{t('settings.modules.recheck')}</button>
      </div>
      {loaded.error ? (
        <>
          {isMissing(loaded.error) ? <NotAvailable what="/api/v2/modules" /> : <div className="notice err" role="alert">{describeError(loaded.error)}</div>}
          <p className="muted">{t('settings.modules.no_api')}</p>
        </>
      ) : loaded.data === undefined ? <p className="muted" aria-busy="true">{t('common.loading')}</p> : (
        <>
          <ul className="module-list" data-testid="module-list">
            {loaded.data.modules.map((m) => {
              const st = moduleState(m);
              return (
                <li key={m.id} className="module" data-testid={`module-${m.id}`} data-status={m.status}>
                  <strong>{m.name || t(`settings.module.${m.id}`)}</strong>
                  <span className={`pill ${st.tone}`} data-testid={`module-${m.id}-status`}>{t(`settings.modules.state.${st.key}`)}</span>
                  {m.detail && <span className="muted">{m.detail}</span>}
                  {m.need && <span className="hint">{m.need}</span>}
                  {m.model && <span className="muted">{t('settings.modules.model', { model: m.model, endpoint: m.endpoint ?? '' })}</span>}
                  {m.size_mb != null && <span className="muted">{t('settings.modules.size', { mb: m.size_mb })}</span>}
                  {m.license && <span className="muted">{t('settings.modules.license', { license: m.license })}</span>}
                </li>
              );
            })}
          </ul>
          {hw && (
            <section className="card-section" data-testid="hardware">
              <h3>{t('settings.hw.title')}</h3>
              <dl className="summary">
                <dt>{t('settings.hw.os')}</dt><dd>{[hw.os, hw.os_release, hw.machine].filter(Boolean).join(' ')}</dd>
                <dt>{t('settings.hw.cpu')}</dt><dd>{hw.cpu_logical ?? '—'}</dd>
                <dt>{t('settings.hw.ram')}</dt><dd>{t('settings.hw.gb', { free: mb(hw.memory?.available_mb), total: mb(hw.memory?.total_mb) })}</dd>
                <dt>{t('settings.hw.disk')}</dt><dd>{t('settings.hw.gb', { free: mb(hw.disk_data_folder?.free_mb), total: mb(hw.disk_data_folder?.total_mb) })}</dd>
                <dt>{t('settings.hw.gpu')}</dt><dd>{hw.gpu?.detail ?? '—'}</dd>
              </dl>
              {hw.limits?.detail && <p className="muted">{hw.limits.detail}</p>}
            </section>
          )}
          {loaded.data.policy && <p className="hint" data-testid="modules-policy">{loaded.data.policy}</p>}
        </>
      )}
      <p className="hint">{t('settings.modules.policy')}</p>
    </section>
  );
}
