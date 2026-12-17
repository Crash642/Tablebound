/**
 * `/settings` (§6.5): Общие (language, shared audio volume/output — the existing /api/settings),
 * Проектор (the existing calibration flow, reused as is), Модули (local LLM/TTS shown honestly:
 * only what the backend can actually report; «не установлен/недоступен» otherwise — no fake
 * install, no fake sliders). Technical settings never change game outcomes.
 */
import { useCallback, useMemo, useState } from 'react';
import { api } from '../api/http';
import { v2, type ModuleInfo } from '../api/v2';
import { setQuery, useRoute } from '../app/router';
import { Shell } from '../app/Shell';
import { describeError, isMissing, Labeled, LoadState, NotAvailable, useLoad } from '../app/ui';
import { CalibrationTab } from '../gm/CalibrationTab';
import { LanPanel } from '../game/LanPanel';
import { errorText as gmErrorText, type GmCtx } from '../gm/ui';
import { setLanguage, useT } from '../i18n';
import { publicFromSession } from '../shared/protocol';
import { useSession } from '../state/session';

const TABS = ['general', 'projector', 'modules'] as const;
type Tab = (typeof TABS)[number];

interface AppSettings {
  schema: number;
  language: 'ru' | 'en';
  ui_scale: number;
  audio: { master: number; music: number; ambience: number; sfx: number; muted: boolean };
  hardware: { default_profile_id: string; projector_display_hint: string | null; audio_output: 'game_window' | 'projector_window' };
  gameplay?: { show_moves: boolean; projector_correction: boolean };
  [k: string]: unknown;
}

export function SettingsPage() {
  const t = useT();
  const route = useRoute();
  const tab: Tab = (TABS as readonly string[]).includes(route.query.get('tab') ?? '') ? (route.query.get('tab') as Tab) : 'general';
  const nav = (
    <nav className="tabs" role="tablist">
      {TABS.map((x) => (
        <button key={x} role="tab" aria-selected={tab === x} className={tab === x ? 'on' : ''} onClick={() => setQuery('tab', x)} data-testid={`settings-tab-${x}`}>{t(`settings.tab.${x}`)}</button>
      ))}
    </nav>
  );
  return (
    <Shell title={t('menu.settings')} back="/" actions={nav} wide={tab === 'projector'}>
      {tab === 'general' && <General />}
      {tab === 'projector' && <Projector />}
      {tab === 'modules' && <Modules />}
    </Shell>
  );
}

function General() {
  const loaded = useLoad((s) => api.get<AppSettings>('/api/settings', s), 'settings');
  return <LoadState value={loaded} testId="settings">{(s) => <GeneralForm initial={s} />}</LoadState>;
}

function GeneralForm({ initial }: { initial: AppSettings }) {
  const t = useT();
  const [s, setS] = useState(initial);
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);
  const put = useCallback(async (next: AppSettings) => {
    const prev = s;
    setS(next);
    try {
      const saved = await api.put<AppSettings>('/api/settings', next);
      setS(saved);
      setLanguage(saved.language);
      setMsg({ kind: 'ok', text: t('settings.saved') });
    } catch (e) {
      setS(prev);
      setMsg({ kind: 'err', text: describeError(e) });
    }
  }, [s, t]);
  const vol = (k: 'master' | 'music' | 'ambience' | 'sfx') => (
    <Labeled key={k} label={t(`settings.audio.${k}`)}>
      <div className="row nowrap">
        <input type="range" min={0} max={100} value={Math.round(s.audio[k] * 100)} aria-label={t(`settings.audio.${k}`)} data-testid={`vol-${k}`}
          onChange={(e) => setS({ ...s, audio: { ...s.audio, [k]: Number(e.target.value) / 100 } })}
          onPointerUp={() => void put(s)} onKeyUp={() => void put(s)} />
        <span className="muted num-out">{Math.round(s.audio[k] * 100)}%</span>
      </div>
    </Labeled>
  );
  return (
    <section className="page-narrow form-grid" data-testid="settings-general">
      <Labeled label={t('settings.language')}>
        <select value={s.language} onChange={(e) => void put({ ...s, language: e.target.value as AppSettings['language'] })} data-testid="language">
          <option value="ru">{t('settings.lang.ru')}</option>
          <option value="en">{t('settings.lang.en')}</option>
        </select>
      </Labeled>
      <h3>{t('settings.gameplay')}</h3>
      <Labeled label={t('settings.gameplay.show_moves')} hint={t('settings.gameplay.show_moves_hint')}>
        <label className="toggle"><input type="checkbox" checked={s.gameplay?.show_moves ?? true} data-testid="setting-show-moves"
          onChange={(e) => void put({ ...s, gameplay: { show_moves: e.target.checked, projector_correction: s.gameplay?.projector_correction ?? false } })} /> {t('settings.on')}</label>
      </Labeled>
      <Labeled label={t('settings.gameplay.projector_correction')} hint={t('settings.gameplay.projector_correction_hint')}>
        <label className="toggle"><input type="checkbox" checked={s.gameplay?.projector_correction ?? false} data-testid="setting-projector-correction"
          onChange={(e) => void put({ ...s, gameplay: { show_moves: s.gameplay?.show_moves ?? true, projector_correction: e.target.checked } })} /> {t('settings.on')}</label>
      </Labeled>
      <h3>{t('lan.title')}</h3>
      <LanPanel testPrefix="settings-lan" />
      <h3>{t('settings.audio')}</h3>
      <p className="muted">{t('settings.audio_hint')}</p>
      {(['master', 'music', 'ambience', 'sfx'] as const).map(vol)}
      <Labeled label={t('settings.audio.muted')}>
        <label className="toggle"><input type="checkbox" checked={s.audio.muted} onChange={(e) => void put({ ...s, audio: { ...s.audio, muted: e.target.checked } })} /> {t('settings.audio.muted_on')}</label>
      </Labeled>
      <Labeled label={t('settings.audio.output')} hint={t('settings.audio.output_hint')}>
        <select value={s.hardware.audio_output} onChange={(e) => void put({ ...s, hardware: { ...s.hardware, audio_output: e.target.value as AppSettings['hardware']['audio_output'] } })} data-testid="audio-output">
          <option value="game_window">{t('settings.audio.output.game_window')}</option>
          <option value="projector_window">{t('settings.audio.output.projector_window')}</option>
        </select>
      </Labeled>
      <div className="row">
        <button onClick={async () => {
          try {
            const r = await api.post<AppSettings>('/api/settings/reset');
            setS(r);
            setLanguage(r.language);
            setMsg({ kind: 'ok', text: t('settings.reset_done') });
          } catch (e) {
            setMsg({ kind: 'err', text: describeError(e) });
          }
        }}>{t('settings.reset')}</button>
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
    if (r.status === 'committed') { if (okText) notify('ok', okText); } else notify('err', gmErrorText(r));
    return r;
  }, [send, notify]);
  return (
    <div className="settings-projector">
      <Screens />
      {note && <div className={`notice ${note.kind}`} role="status" onClick={() => setNote(null)}>{note.text}</div>}
      {!state || !sessionId
        ? <p className="muted">{status === 'offline' ? t('settings.projector.offline') : status === 'unauthorized' ? t('settings.projector.unauthorized') : t('common.loading')}</p>
        : <div className="calibration-host"><CalibrationTab ctx={{ state, sessionId, run, notify } as GmCtx} pub={pub} displays={displays} /></div>}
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
