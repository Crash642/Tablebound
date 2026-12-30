/**
 * Session menu (Escape) of the desktop play screens (§6.2, §6.4): save and finish (the one save of this
 * playthrough, refused by the server during a pending check / half a transition — the reason is shown),
 * exit without saving (explicit confirmation: unsaved progress since the last save is lost), the table
 * display window, and the screen-specific extras (pairing, projector/blackout).
 *
 * S3: the same menu is the answer to the system «Back» on a running game — with «back to the game» under the finger.
 * Pressed again, «Back» closes it; the game under it is never unmounted.
 */
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { api, type ApiError } from '../api/http';
import { useBack } from '../app/router';
import { describeError } from '../app/ui';
import { holdWindow } from '../app/windowGuard';
import { useT } from '../i18n';
import { useFullscreen } from '../app/fullscreen';
import { hold } from './hold';
import { play } from './api';
import { lookOf, type DiceLook } from './dice/cast';
import { LookPick } from './dice/LookPick';
import { toMenu } from './leave';
import { wordsOf, type Words } from './Subtitles';
import { TableText, type TextChoice } from './TableText';
import type { GameView } from './types';

/** `live`: a running game, whose unsaved progress neither a system «Back» nor the cross of the program's window may drop
 * without a question. */
export function useEscapeMenu(live = false): [boolean, (v: boolean) => void] {
  const t = useT();
  const [open, setOpen] = useState(false);
  const question = live ? t('session.window_close') : '';
  useEffect(() => (question ? holdWindow(question) : undefined), [question]);
  useBack(live, () => setOpen(true), true);
  useBack(open, () => setOpen(false));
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

export function SessionMenu({ pid, revision, onClose, children, display }: { pid: string; revision: number; onClose: () => void; children?: ReactNode; display?: GameView['display'] }) {
  const t = useT();
  const [confirmExit, setConfirmExit] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const first = useRef<HTMLButtonElement>(null);
  useEffect(() => hold(pid), [pid]);          // B5.4: the pictures and the sound of the game stand still under it
  // like the windows of the main menu: Tab goes round the commands of the open menu, and the focus returns to where it was
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    first.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      const el = box.current;
      if (e.key !== 'Tab' || !el) return;
      const items = [...el.querySelectorAll<HTMLElement>('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled])')].filter((n) => n.offsetParent !== null);
      const now = document.activeElement;
      if (items.length === 0 || (el.contains(now) && now !== items[e.shiftKey ? 0 : items.length - 1])) return;
      e.preventDefault();
      items[e.shiftKey ? items.length - 1 : 0].focus();
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      if (before?.isConnected) before.focus({ preventScroll: true });
    };
  }, []);
  useBack(confirmExit, () => setConfirmExit(false));

  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      await play.saveAndFinish(pid, revision);
      await toMenu();
    } catch (e) {
      setErr(describeError(e));
    } finally {
      setBusy(false);
    }
  };

  // S1: the game is left only when the server has closed it; without its answer the party stays on the screen
  const exit = async () => {
    setBusy(true);
    setErr(null);
    try {
      await play.exit(pid);
      await toMenu();
    } catch (e) {
      if ((e as ApiError).status === 404) await toMenu();
      else setErr(describeError(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="g-modal-back" onClick={onClose}>
      <div ref={box} className="g-modal" role="dialog" aria-modal="true" aria-label={t('session.title')} onClick={(e) => e.stopPropagation()} data-testid="session-menu">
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
            {display && <p className="muted small" data-testid="session-correction" data-on={display.projector_correction ? '1' : '0'}>
              {t(display.projector_correction ? 'session.correction_on' : 'session.correction_off')}</p>}
            {display && <TableTextItem words={wordsOf(display)} onError={setErr} />}
            {display && <DiceLookItem look={lookOf(display.dice_look)} onError={setErr} />}
            <FullscreenItem />
            {children}
          </div>
        ) : (
          <div className="g-menu-buttons">
            <p className="notice">{t('session.exit_confirm')}</p>
            <button className="danger" disabled={busy} onClick={() => void exit()} data-testid="session-exit-confirm">{t('session.exit_confirm_yes')}</button>
            <button disabled={busy} onClick={() => setConfirmExit(false)} data-testid="session-exit-back">{t('common.back')}</button>
          </div>
        )}
        {err && <div className="notice err" role="alert" data-testid="session-error">{err}</div>}
        <p className="muted small">{t('session.no_autosave')}</p>
      </div>
    </div>
  );
}

/** The teller's words on the table window, changed in the middle of a game: the same settings as in Settings → Game. The menu shows
 * what was chosen at once; two choices made quickly go one after the other, so that the later one stays. */
function TableTextItem({ words, onError }: { words: Words; onError: (text: string | null) => void }) {
  const t = useT();
  const [now, setNow] = useState(words), queue = useRef<Promise<void>>(Promise.resolve());
  const pick = (c: TextChoice) => {
    setNow((w) => ({ mode: c.projector_text_mode ?? w.mode, size: c.projector_text_size !== undefined ? c.projector_text_size / 100 : w.size, back: c.projector_text_back !== undefined ? c.projector_text_back / 100 : w.back }));
    onError(null);
    queue.current = queue.current.then(async () => {
      const s = await api.get<{ gameplay?: Record<string, unknown> }>('/api/settings');
      await api.put('/api/settings', { ...s, gameplay: { ...s.gameplay, ...c } });
    }).catch((e) => { setNow(words); onError(describeError(e)); });
  };
  return (
    <div className="g-menu-part">
      <span className="muted small">{t('settings.gameplay.projector_text')}</span>
      <TableText words={now} onPick={pick} />
    </div>
  );
}

/** The dice of the open rolls, in the middle of a game: the same setting as in Settings → Game, from the next roll on. */
function DiceLookItem({ look, onError }: { look: DiceLook; onError: (text: string | null) => void }) {
  const [now, setNow] = useState(look), [busy, setBusy] = useState(false);
  const pick = async (dice_look: DiceLook) => {
    setBusy(true);
    onError(null);
    try {
      const s = await api.get<{ gameplay?: Record<string, unknown> }>('/api/settings');
      await api.put('/api/settings', { ...s, gameplay: { ...s.gameplay, dice_look } });
      setNow(dice_look);
    } catch (e) {
      onError(describeError(e));
    } finally {
      setBusy(false);
    }
  };
  return <LookPick value={now} disabled={busy} onPick={(k) => void pick(k)} />;
}

/** U03: the game's own way to enter/leave full screen (F11 works too). */
function FullscreenItem() {
  const t = useT();
  const fs = useFullscreen();
  if (!fs.available) return null;
  return <button onClick={fs.toggle} aria-pressed={fs.on} data-testid="session-fullscreen">{t(fs.on ? 'menu.fullscreen_off' : 'menu.fullscreen_on')}</button>;
}
