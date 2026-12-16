/**
 * `/` — main menu (master task §6.1): the last saved playthrough with quick continue only when a
 * save exists, then «Начать игру», «Мастерская», «Настройки», exit. No library/editor in the play path.
 */
import { useState } from 'react';
import { v2, type SaveSummary } from '../api/v2';
import { useT } from '../i18n';
import { useLibraryIndex } from '../workshop/libraryIndex';
import { linkTo, navigate } from './router';
import { isMissing, useLoad } from './ui';

interface PyWebview { api?: { quit?: () => unknown } }

export function MainMenu() {
  const t = useT();
  const saves = useLoad((s) => v2.saves(s), 'saves');
  const [showAll, setShowAll] = useState(false);
  const [exitHint, setExitHint] = useState(false);
  const list = saves.data ?? [];
  const last = [...list].sort((a, b) => (b.saved_at ?? '').localeCompare(a.saved_at ?? ''))[0];

  const exit = () => {
    const pw = (window as unknown as { pywebview?: PyWebview }).pywebview;
    if (pw?.api?.quit) {
      void pw.api.quit();
      return;
    }
    window.close();
    setExitHint(true); // a browser tab opened by the user cannot be closed by the page
  };

  return (
    <div className="menu-screen">
      <main className="menu" aria-labelledby="menu-title">
        <h1 id="menu-title" className="menu-title">{t('app.name')}</h1>
        {last && (
          <section className="save-card" data-testid="last-save" aria-label={t('menu.last_save')}>
            <div className="muted">{t('menu.last_save')}</div>
            <SaveLine s={last} />
            <div className="row">
              <button className="primary big" autoFocus onClick={() => continueSave(last)} data-testid="continue">{t('menu.continue')}</button>
            </div>
            {list.length > 1 && (
              <button className="link" onClick={() => setShowAll((x) => !x)} aria-expanded={showAll} data-testid="other-saves">
                {t('menu.other_saves', { count: list.length - 1 })}
              </button>
            )}
            {showAll && (
              <ul className="save-list">
                {list.filter((s) => s !== last).map((s) => (
                  <li key={s.playthrough_id}>
                    <SaveLine s={s} />
                    <button onClick={() => continueSave(s)}>{t('menu.continue')}</button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}
        {saves.error !== undefined && !isMissing(saves.error) && <p className="warn-text">{t('menu.saves_unreadable')}</p>}
        <nav className="menu-buttons" aria-label={t('menu.nav')}>
          <a className="menu-button" href="/start" onClick={linkTo('/start')} data-testid="menu-start" autoFocus={!last}>{t('menu.start')}</a>
          <a className="menu-button" href="/workshop" onClick={linkTo('/workshop')} data-testid="menu-workshop">{t('menu.workshop')}</a>
          <a className="menu-button" href="/settings" onClick={linkTo('/settings')} data-testid="menu-settings">{t('menu.settings')}</a>
          <button className="menu-button" onClick={exit} data-testid="menu-exit">{t('menu.exit')}</button>
        </nav>
        {exitHint && <p className="hint" role="status">{t('menu.exit_hint')}</p>}
        <p className="hint">{t('home.offline')}</p>
      </main>
    </div>
  );
}

function continueSave(s: SaveSummary) {
  navigate(`/game?playthrough=${encodeURIComponent(s.playthrough_id)}`);
}

function SaveLine({ s }: { s: SaveSummary }) {
  const t = useT();
  const idx = useLibraryIndex();
  const when = s.saved_at ? new Date(s.saved_at).toLocaleString() : '';
  const p = s.progress;
  const progress = p ? [p.scene, p.scenes_visited ? t('menu.scenes_visited', { count: p.scenes_visited }) : '', p.combat ? t('menu.in_combat') : '',
    p.outcome ? t(`menu.outcome.${p.outcome}`) : ''].filter(Boolean).join(' · ') : '';
  return (
    <div className="save-line">
      <strong>{s.campaign_name}</strong>
      {s.heroes && s.heroes.length > 0 && (
        <span className="muted"> · {s.heroes.map((h) => (h.class_id ? `${h.name ?? '?'} (${idx.byId(h.class_id)?.name ?? h.class_id})` : h.name ?? '?')).join(', ')}</span>
      )}
      <div className="muted">{[progress, when && t('menu.saved_at', { when }), s.unsaved_progress ? t('menu.unsaved_progress') : ''].filter(Boolean).join(' · ')}</div>
    </div>
  );
}
