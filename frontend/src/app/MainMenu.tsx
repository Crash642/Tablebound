/**
 * `/` — main menu (D0, approved TABLEBOUND_D0_main_menu_FINAL): «TABLE BOUND», the northern night with an
 * aurora over the whole screen (animated, no mouse parallax), the idle camp scene on the left and the
 * functional half on the right — the last save (campaign picture, name, short description, heroes with their
 * classes, date and time) with «Продолжить» and «Другие сохранения», or an honest empty state; then «Начать
 * игру», «Мастерская», «Настройки», exit. Preparation and settings open as modals over this screen (D1):
 * `modal` is rendered on top and the menu behind it is inert.
 */
import { useEffect, useMemo, type ReactNode } from 'react';
import { v2, type LaunchItem, type SaveSummary } from '../api/v2';
import { getLanguage, useT } from '../i18n';
import { useLibraryIndex } from '../workshop/libraryIndex';
import { exitFullscreen, useFullscreen } from './fullscreen';
import { AuroraSky, CampaignArt, CampScene, HeroBadge, LogoMark } from './menu/art';
import { Modal } from './menu/Modal';
import { useMenuAudio } from './menu/useMenuAudio';
import { linkTo, navigate, useRoute } from './router';
import { isMissing, useLoad } from './ui';
import './menu/menu.css';

interface PyWebview { api?: { quit?: () => unknown } }

export function sortSaves(list: SaveSummary[]): SaveSummary[] {
  return [...list].sort((a, b) => (b.saved_at ?? '').localeCompare(a.saved_at ?? ''));
}

export function formatWhen(iso: string | undefined): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return new Intl.DateTimeFormat(getLanguage() === 'en' ? 'en-GB' : 'ru-RU', { day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' }).format(d);
}

export function continueSave(s: SaveSummary) {
  navigate(`/game?playthrough=${encodeURIComponent(s.playthrough_id)}`);
}

export function MainMenu({ modal }: { modal?: ReactNode }) {
  const t = useT();
  const route = useRoute();
  const audio = useMenuAudio();
  const saves = useLoad((s) => v2.saves(s), 'saves');
  const catalog = useLoad((s) => v2.launchCatalog(s), 'catalog');
  const list = useMemo(() => sortSaves(saves.data ?? []), [saves.data]);
  const last = list[0];
  const showSaves = route.path === '/' && route.query.get('saves') === 'all';

  const exit = () => {
    const pw = (window as unknown as { pywebview?: PyWebview }).pywebview;
    if (pw?.api?.quit) {
      void pw.api.quit();
      return;
    }
    window.close();
    // a browser tab opened by the user cannot be closed by the page
    window.setTimeout(() => navigate('/?exit=hint', true), 150);
  };
  const exitHint = route.query.get('exit') === 'hint';
  const overlay = modal ?? (showSaves ? <SavesModal list={list} catalog={catalog.data} /> : null);
  const fs = useFullscreen();
  // U03: Esc on the bare menu leaves full screen (a modal keeps Esc for closing itself)
  useEffect(() => {
    if (overlay || !fs.on) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') void exitFullscreen(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [overlay, fs.on]);

  return (
    <div className="tb-menu" data-testid="main-menu" data-menu-audio={audio}>
      <AuroraSky />
      <div className="tb-menu-frame" inert={overlay ? true : undefined}>
        <header className="tb-logo">
          <LogoMark />
          <span id="menu-title" className="tb-logo-text">{t('menu.logo')}</span>
          {fs.available && (
            <button type="button" className="tb-fs-btn" onClick={fs.toggle} aria-pressed={fs.on} data-testid="menu-fullscreen"
              title={t(fs.on ? 'menu.fullscreen_off_hint' : 'menu.fullscreen_on_hint')}>
              <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d={fs.on ? 'M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5' : 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5'} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>
              <span>{t(fs.on ? 'menu.fullscreen_off' : 'menu.fullscreen_on')}</span>
            </button>
          )}
        </header>
        <div className="tb-menu-grid">
          <div className="tb-scene-col"><CampScene label={t('menu.scene_label')} /></div>
          <main className="tb-menu-col" aria-labelledby="menu-title">
            {saves.data === undefined && !saves.error && <div className="tb-card tb-save-card tb-skeleton" aria-busy="true">{t('common.loading')}</div>}
            {last && <LastSave s={last} item={catalog.data?.find((i) => i.campaign_id === last.campaign_id)} more={list.length > 1} />}
            {saves.data !== undefined && !last && (
              <section className="tb-card tb-empty" data-testid="saves-empty">
                <h2>{t('menu.empty.title')}</h2>
                <p>{t('menu.empty.text')}</p>
              </section>
            )}
            {saves.error !== undefined && !isMissing(saves.error) && <p className="tb-warn" role="alert">{t('menu.saves_unreadable')}</p>}
            <nav className="tb-menu-nav" aria-label={t('menu.nav')}>
              <a className={`tb-tile${last ? '' : ' primary'}`} href="/start" onClick={linkTo('/start')} data-testid="menu-start">
                <TileIcon kind="start" /><span><strong>{t('menu.start')}</strong><small>{t('menu.start.hint')}</small></span>
              </a>
              <a className="tb-tile" href="/workshop" onClick={linkTo('/workshop')} data-testid="menu-workshop">
                <TileIcon kind="workshop" /><span><strong>{t('menu.workshop')}</strong><small>{t('menu.workshop.hint')}</small></span>
              </a>
              <a className="tb-tile small" href="/settings" onClick={linkTo('/settings')} data-testid="menu-settings">
                <TileIcon kind="settings" /><strong>{t('menu.settings')}</strong>
              </a>
              <button type="button" className="tb-tile small" onClick={exit} data-testid="menu-exit">
                <TileIcon kind="exit" /><strong>{t('menu.exit')}</strong>
              </button>
            </nav>
            {exitHint && <p className="tb-hint" role="status">{t('menu.exit_hint')}</p>}
            <p className="tb-hint">{t('home.offline')}</p>
          </main>
        </div>
      </div>
      {overlay}
    </div>
  );
}

function heroLine(h: NonNullable<SaveSummary['heroes']>[number], className: (id: string) => string | undefined) {
  // the pinned class name from the save; older saves: the library name; never a raw id
  return { name: h.name ?? '?', cls: h.class_name ?? (h.class_id ? className(h.class_id) ?? null : null) };
}

function LastSave({ s, item, more }: { s: SaveSummary; item?: LaunchItem; more: boolean }) {
  const t = useT();
  const idx = useLibraryIndex();
  const when = formatWhen(s.saved_at);
  const heroes = (s.heroes ?? []).map((h) => ({ ...heroLine(h, (id) => idx.byId(id)?.name), alive: h.alive !== false }));
  return (
    <section className="tb-card tb-save-card" data-testid="last-save" aria-label={t('menu.last_save')}>
      <div className="tb-save-info">
        <h2 className="tb-save-title">{s.campaign_name}</h2>
        {heroes.length > 0 && (
          <ul className="tb-heroes" aria-label={t('menu.heroes')}>
            {heroes.map((h, i) => (
              <li key={i} className={h.alive ? '' : 'fallen'}>
                <HeroBadge seed={`${h.name}${h.cls ?? ''}`} />
                <span className="tb-hero-name">{h.name}</span>
                {h.cls && <span className="tb-hero-class">{h.cls}</span>}
              </li>
            ))}
          </ul>
        )}
        <div className="tb-save-when"><span>{t('menu.last_save')}</span><strong data-testid="last-save-when">{when}</strong></div>
        {item?.premise && <p className="tb-save-premise">{item.premise}</p>}
        <SaveProgress s={s} />
      </div>
      <div className="tb-save-side">
        <CampaignArt id={s.campaign_id ?? s.campaign_name} name={s.campaign_name} className="tb-cover tb-save-art" />
        <button className="tb-btn primary big" autoFocus onClick={() => continueSave(s)} data-testid="continue">{t(s.progress?.outcome ? 'menu.view_ending' : 'menu.continue')}</button>
        <button className="tb-btn big ghost" onClick={() => navigate('/?saves=all')} data-testid="other-saves" disabled={!more}
          title={more ? undefined : t('menu.no_other_saves')}>
          {t('menu.other_saves_btn')}
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M9 5l7 7-7 7" stroke="currentColor" strokeWidth="2.2" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
        </button>
      </div>
    </section>
  );
}

function SaveProgress({ s }: { s: SaveSummary }) {
  const t = useT();
  const p = s.progress;
  const bits = p ? [p.scene, p.scenes_visited ? t('menu.scenes_visited', { count: p.scenes_visited }) : '', p.combat ? t('menu.in_combat') : '',
    p.outcome ? t(`menu.outcome.${p.outcome}`) : ''].filter(Boolean) : [];
  if (s.unsaved_progress) bits.push(t('menu.unsaved_progress'));
  return bits.length ? <p className="tb-save-progress">{bits.join(' · ')}</p> : null;
}

function SavesModal({ list, catalog }: { list: SaveSummary[]; catalog?: LaunchItem[] }) {
  const t = useT();
  const idx = useLibraryIndex();
  return (
    <Modal title={t('menu.saves.title')} onClose={() => navigate('/')} testId="saves-modal" size="medium">
      {list.length === 0 && <p className="tb-hint">{t('menu.empty.text')}</p>}
      <ul className="tb-save-list save-list" data-testid="save-list">
        {list.map((s) => {
          const item = catalog?.find((i) => i.campaign_id === s.campaign_id);
          return (
            <li key={s.playthrough_id} className="tb-save-row" data-testid={`save-${s.playthrough_id}`}>
              <CampaignArt id={s.campaign_id ?? s.campaign_name} name={s.campaign_name} className="tb-cover tb-save-thumb" />
              <div className="grow">
                <strong>{s.campaign_name}</strong>
                <div className="tb-hint">{(s.heroes ?? []).map((h) => { const x = heroLine(h, (id) => idx.byId(id)?.name); return x.cls ? `${x.name} (${x.cls})` : x.name; }).join(', ')}</div>
                <div className="tb-hint">{formatWhen(s.saved_at)}</div>
                {item?.premise && <div className="tb-hint clamp">{item.premise}</div>}
                <SaveProgress s={s} />
              </div>
              <button className="tb-btn primary" onClick={() => continueSave(s)} data-testid="save-continue">{t(s.progress?.outcome ? 'menu.view_ending' : 'menu.continue')}</button>
            </li>
          );
        })}
      </ul>
    </Modal>
  );
}

function TileIcon({ kind }: { kind: 'start' | 'workshop' | 'settings' | 'exit' }) {
  const p = { stroke: 'currentColor', strokeWidth: 2, fill: 'none', strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const };
  return (
    <svg className="tb-tile-icon" viewBox="0 0 32 32" aria-hidden="true">
      {kind === 'start' && <><path {...p} d="M6 26 16 6l10 20Z" /><path {...p} d="M12 26l4-8 4 8" /></>}
      {kind === 'workshop' && <><path {...p} d="M7 25 19 13" /><path {...p} d="M18 6a6 6 0 0 0 8 8l-4 4-8-8Z" /><path {...p} d="M5 27l3-1-2-2Z" /></>}
      {kind === 'settings' && <><circle {...p} cx="16" cy="16" r="4" /><path {...p} d="M16 4v4M16 24v4M4 16h4M24 16h4M7.5 7.5l2.8 2.8M21.7 21.7l2.8 2.8M7.5 24.5l2.8-2.8M21.7 10.3l2.8-2.8" /></>}
      {kind === 'exit' && <><path {...p} d="M13 6H7v20h6" /><path {...p} d="M17 11l5 5-5 5M22 16H11" /></>}
    </svg>
  );
}
