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
import { CampaignArt, HeroIcon, LogoMark } from './menu/art';
import { NightScene } from './menu/scene';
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
  // "17 December 2026, 01:30": the date, a comma and the time, as the D0 reference writes them (no Russian year mark)
  const locale = getLanguage() === 'en' ? 'en-GB' : 'ru-RU';
  const date = new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'long', year: 'numeric' }).format(d).replace(/\s?\u0433\.$/, '');
  return `${date}, ${new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit' }).format(d)}`;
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

  const empty = saves.data !== undefined && !last;
  const [brandA, brandB] = splitLogo(t('menu.logo'));

  return (
    <div className={`tb-menu${empty ? ' tb-menu-empty' : ''}`} data-testid="main-menu" data-menu-audio={audio}>
      <NightScene />
      <div className="tb-menu-frame" inert={overlay ? true : undefined}>
        <section className="tb-scenery" aria-label={t('menu.scene_label')}>
          <header className="tb-logo">
            <LogoMark />
            <span id="menu-title" className="tb-logo-text">{brandA}{brandB && <> <strong>{brandB}</strong></>}</span>
          </header>
          {fs.available && (
            <button type="button" className="tb-fs-btn" onClick={fs.toggle} aria-pressed={fs.on} data-testid="menu-fullscreen"
              title={t(fs.on ? 'menu.fullscreen_off_hint' : 'menu.fullscreen_on_hint')}>
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d={fs.on ? 'M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5' : 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5'} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
              <span>{t(fs.on ? 'menu.fullscreen_off' : 'menu.fullscreen_on')}</span>
            </button>
          )}
        </section>
        <main className="tb-menu-side" aria-labelledby="menu-title">
          <div className="tb-menu-col">
            {saves.data === undefined && !saves.error && <div className="tb-save-card tb-skeleton" aria-busy="true">{t('common.loading')}</div>}
            {last && <LastSave s={last} item={catalog.data?.find((i) => i.campaign_id === last.campaign_id)} more={list.length > 1} />}
            {empty && (
              <section className="tb-empty" data-testid="saves-empty">
                <h1>{t('menu.empty.title')}</h1>
                <p>{t('menu.empty.text')}</p>
              </section>
            )}
            {saves.error !== undefined && !isMissing(saves.error) && <p className="tb-warn" role="alert">{t('menu.saves_unreadable')}</p>}
            <nav className="tb-menu-nav" aria-label={t('menu.nav')}>
              <div className="tb-actions">
                <a className={`tb-tile${empty ? ' primary' : ''}`} href="/start" onClick={linkTo('/start')} data-testid="menu-start">
                  <span className="tb-tile-icon"><Glyph kind="start" /></span><span><strong>{t('menu.start')}</strong><small>{t('menu.start.hint')}</small></span>
                </a>
                <a className="tb-tile" href="/workshop" onClick={linkTo('/workshop')} data-testid="menu-workshop">
                  <span className="tb-tile-icon"><Glyph kind="workshop" /></span><span><strong>{t('menu.workshop')}</strong><small>{t('menu.workshop.hint')}</small></span>
                </a>
              </div>
              <div className="tb-utility">
                <a className="tb-util" href="/settings" onClick={linkTo('/settings')} data-testid="menu-settings">
                  <Glyph kind="settings" />{t('menu.settings')}
                </a>
                <button type="button" className="tb-util" onClick={exit} data-testid="menu-exit">
                  <Glyph kind="exit" />{t('menu.exit')}
                </button>
              </div>
            </nav>
            {exitHint && <p className="tb-hint" role="status">{t('menu.exit_hint')}</p>}
          </div>
        </main>
      </div>
      {overlay}
    </div>
  );
}

/** «TABLE BOUND» → «TABLE» and the accented «BOUND», as in the reference logo. */
function splitLogo(text: string): [string, string] {
  const at = text.lastIndexOf(' ');
  return at > 0 ? [text.slice(0, at), text.slice(at + 1)] : [text, ''];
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
    <section className="tb-save-card" data-testid="last-save" aria-label={t('menu.last_save')}>
      <div className="tb-save-info">
        <h2 className="tb-save-title" title={s.campaign_name}>{s.campaign_name}</h2>
        {heroes.length > 0 && (
          <ul className="tb-heroes" aria-label={t('menu.heroes')}>
            {heroes.map((h, i) => (
              <li key={i} className={h.alive ? '' : 'fallen'}>
                <HeroIcon index={i} />
                <span className="tb-hero-details">
                  <strong className="tb-hero-name">{h.name}</strong>
                  {h.cls && <span className="tb-hero-class">{h.cls}</span>}
                </span>
              </li>
            ))}
          </ul>
        )}
        <div className="tb-save-when">
          <Glyph kind="clock" />
          <div><span>{t('menu.last_save')}</span><strong data-testid="last-save-when">{when}</strong></div>
        </div>
        {item?.premise && <p className="tb-save-premise">{item.premise}</p>}
        <SaveProgress s={s} />
      </div>
      <div className="tb-save-side">
        <CampaignArt id={s.campaign_id ?? s.campaign_name} name={s.campaign_name} className="tb-cover tb-save-art" />
        <button className="tb-btn primary tb-save-btn" autoFocus onClick={() => continueSave(s)} data-testid="continue">
          <Glyph kind="play" />{t(s.progress?.outcome ? 'menu.view_ending' : 'menu.continue')}
        </button>
        <button className="tb-btn tb-save-btn tb-save-secondary" onClick={() => navigate('/?saves=all')} data-testid="other-saves" disabled={!more}
          title={more ? undefined : t('menu.no_other_saves')}>
          {t('menu.other_saves_btn')}
          <Glyph kind="chevron" />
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

/** Line icons of the D0 reference (compass, workshop, settings, exit, play, chevron, clock). */
function Glyph({ kind }: { kind: 'start' | 'workshop' | 'settings' | 'exit' | 'play' | 'chevron' | 'clock' }) {
  const p = { stroke: 'currentColor', strokeWidth: 1.7, fill: 'none', strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const };
  return (
    <svg className={`tb-glyph tb-glyph-${kind}`} viewBox="0 0 24 24" aria-hidden="true">
      {kind === 'start' && <g {...p}><circle cx="12" cy="12" r="9" /><path d="m16 8-2.5 5.5L8 16l2.5-5.5L16 8Z" /><path d="M12 3v2m0 14v2m9-9h-2M5 12H3" /></g>}
      {kind === 'workshop' && <g {...p}><path d="m14.5 6 4.5 4.5M3 21l8-8m-4 3 3 3M12 3l9 9-3 3-9-9 3-3Z" /><path d="M4 6h3M5.5 4.5v3M17 19h4m-2-2v4" /></g>}
      {kind === 'settings' && <g {...p}><path d="m9.6 3-.7 2.4-2 .9-2.2-1-2 3.4 1.8 1.7v2.3l-1.8 1.7 2 3.4 2.2-1 2 .9.7 2.3h4.1l.7-2.3 2-.9 2.2 1 2-3.4-1.8-1.7v-2.3l1.8-1.7-2-3.4-2.2 1-2-.9-.7-2.4H9.6Z" /><circle cx="11.65" cy="11.5" r="3.2" /></g>}
      {kind === 'exit' && <path {...p} strokeWidth={1.8} d="M10 4H4v16h6m4-4 4-4-4-4m4 4H9" />}
      {kind === 'play' && <path d="M8 5.5 19 12 8 18.5Z" fill="currentColor" />}
      {kind === 'chevron' && <path {...p} strokeWidth={1.9} d="m9 5 7 7-7 7" />}
      {kind === 'clock' && <g {...p}><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></g>}
    </svg>
  );
}
