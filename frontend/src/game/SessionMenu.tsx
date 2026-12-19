/**
 * Session menu (Escape) of the desktop play screens (§6.2, §6.4): save and finish (the one save of this
 * playthrough, refused by the server during a pending check / half a transition — the reason is shown),
 * exit without saving (explicit confirmation: unsaved progress since the last save is lost), the table
 * display window, and the screen-specific extras (pairing, projector/blackout).
 */
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { navigate } from '../app/router';
import { describeError } from '../app/ui';
import { useT } from '../i18n';
import { useFullscreen } from '../app/fullscreen';
import { play } from './api';

export function useEscapeMenu(): [boolean, (v: boolean) => void] {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        setOpen((o) => !o);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
  return [open, setOpen];
}

export function SessionMenu({ pid, revision, onClose, children, correction }: { pid: string; revision: number; onClose: () => void; children?: ReactNode; correction?: boolean | null }) {
  const t = useT();
  const [confirmExit, setConfirmExit] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const first = useRef<HTMLButtonElement>(null);
  useEffect(() => first.current?.focus(), []);

  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      await play.saveAndFinish(pid, revision);
      navigate('/');
    } catch (e) {
      setErr(describeError(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="g-modal-back" onClick={onClose}>
      <div className="g-modal" role="dialog" aria-modal="true" aria-label={t('session.title')} onClick={(e) => e.stopPropagation()} data-testid="session-menu">
        <h2>{t('session.title')}</h2>
        {!confirmExit ? (
          <div className="g-menu-buttons">
            <button ref={first} onClick={onClose} data-testid="session-resume">{t('session.resume')}</button>
            <button className="primary" disabled={busy} onClick={() => void save()} data-testid="session-save">{t('session.save_finish')}</button>
            <button onClick={() => setConfirmExit(true)} data-testid="session-exit">{t('session.exit_nosave')}</button>
            <a className="button" href={`/table/${encodeURIComponent(pid)}`} target="tb-table" rel="noopener" data-testid="session-table">{t('session.open_table')}</a>
            {/* D22: calibration is an action — open the projector setup in another window (the game keeps running);
                whether the table window is corrected is the shared setting shown here, changed in Settings → Game */}
            <a className="button" href="/settings?tab=projector" target="tb-settings" rel="noopener" data-testid="session-calibrate">{t('session.calibrate')}</a>
            {correction != null && <p className="muted small" data-testid="session-correction" data-on={correction ? '1' : '0'}>
              {t(correction ? 'session.correction_on' : 'session.correction_off')}</p>}
            <FullscreenItem />
            {children}
          </div>
        ) : (
          <div className="g-menu-buttons">
            <p className="notice">{t('session.exit_confirm')}</p>
            <button className="danger" onClick={() => void play.exit(pid).catch(() => null).then(() => navigate('/'))} data-testid="session-exit-confirm">{t('session.exit_confirm_yes')}</button>
            <button onClick={() => setConfirmExit(false)}>{t('common.back')}</button>
          </div>
        )}
        {err && <div className="notice err" role="alert" data-testid="session-error">{err}</div>}
        <p className="muted small">{t('session.no_autosave')}</p>
      </div>
    </div>
  );
}

/** U03: the game's own way to enter/leave full screen (F11 works too). */
function FullscreenItem() {
  const t = useT();
  const fs = useFullscreen();
  if (!fs.available) return null;
  return <button onClick={fs.toggle} aria-pressed={fs.on} data-testid="session-fullscreen">{t(fs.on ? 'menu.fullscreen_off' : 'menu.fullscreen_on')}</button>;
}
