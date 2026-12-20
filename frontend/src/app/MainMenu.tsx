/**
 * `/` — main menu D0 «Northern Lights with the open book» (shared/DECISIONS.md, 20 Dec 2026; reference
 * menu-northern-lights.png). The picture is the owner's clean base without text (menu-blank.png → menu-book.webp):
 * the aurora, the lake, the campfire with two travellers on the left and the blue book open on a stone on the right.
 * Every word and control is a live element laid over it — nothing is baked into the picture:
 * - left: «TABLE / BOUND» in two lines; the full-screen control in the corner;
 * - the light page: the last save's picture in a framed plate (the illustration the server assigned — an explicit
 *   scene or campaign illustration, never a map background — else the neutral northern frame), campaign name, SHORT
 *   DESCRIPTION, location, every hero with their class, date and time; with no save, an invitation with the
 *   project's cover art;
 * - the dark page: «Продолжить игру», «Другие сохранения», «Начать игру», «Мастерская», «Настройки», «Выход».
 * The book is open from the start (no opening animation, no parallax, nothing follows the cursor); only a faint
 * aurora glow and the fire's light breathe, and reduced motion stills them. The whole composition is one stage with
 * the picture's proportions, scaled as a unit (text in container units), so nothing slides off a page; a narrow or
 * portrait window gets an honest stacked layout instead.
 *
 * 0.3.2 (owner's remark 2): ONE book. Root renders MenuHost once; the route components (`/start`, `/settings`, the
 * lobby, notices) render `<MainMenu modal=…/>`, which only claims the book and puts its step window into the book's
 * slot. So a step opening or closing never remounts the book, and its data (menuData.ts) is the last consistent
 * pair: no «Загрузка…» frame, no dark page without «Продолжить», no restarted glow or menu sound between clicks.
 */
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { type LaunchItem, type SaveSummary } from '../api/v2';
import { imageSrc } from '../game/api';
import { getLanguage, useT } from '../i18n';
import { useLibraryIndex } from '../workshop/libraryIndex';
import { exitFullscreen, useFullscreen } from './fullscreen';
import { CoverArt } from './menu/art';
import { claimMenu, refreshMenuData, releaseMenu, setMenuSlot, useMenuData, useMenuHost } from './menu/menuData';
import { Modal } from './menu/Modal';
import { useMenuAudio } from './menu/useMenuAudio';
import { linkTo, navigate, useRoute } from './router';
import { isMissing } from './ui';
import bookArt from './menu/menu-book.webp';
import bookArtSmall from './menu/menu-book-small.webp';
import northArt from './menu/menu-cover-north.webp';
import emptyArt from './menu/menu-empty-cover.webp';
import './menu/menu.css';
import './menu/book.css';

interface PyWebview { api?: { quit?: () => unknown } }
type T = ReturnType<typeof useT>;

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

/** Where the party is: the scene (once entered) or how many scenes were seen, combat, the outcome, unsaved progress. */
export function whereLine(s: SaveSummary, t: T): string {
  const p = s.progress;
  const bits = p ? [p.scene ?? (p.scenes_visited ? t('menu.scenes_visited', { count: p.scenes_visited }) : ''),
    p.combat ? t('menu.in_combat') : '', p.outcome ? t(`menu.outcome.${p.outcome}`) : ''] : [];
  if (s.unsaved_progress) bits.push(t('menu.unsaved_progress'));
  return bits.filter(Boolean).join(' · ');
}

/** Arrow keys move between the commands of the dark page (Tab still works); Home/End jump to the ends. */
function moveFocus(e: ReactKeyboardEvent<HTMLElement>) {
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) return;
  const items = [...e.currentTarget.querySelectorAll<HTMLElement>('a[href], button:not(:disabled)')];
  if (!items.length) return;
  const at = items.indexOf(document.activeElement as HTMLElement);
  const next = e.key === 'Home' ? 0 : e.key === 'End' ? items.length - 1
    : e.key === 'ArrowDown' ? (at + 1) % items.length : (at - 1 + items.length) % items.length;
  e.preventDefault();
  items[next].focus();
}

/**
 * What a route renders to be shown over the book: it claims the one book (MenuHost) and, with a step window, puts it
 * into the book's slot. The book itself is never rendered here, so switching between routes keeps it mounted.
 */
export function MainMenu({ modal }: { modal?: ReactNode }) {
  const owner = useRef<object>({}).current;
  const host = useMenuHost();
  const hasModal = modal !== undefined && modal !== null && modal !== false;
  useLayoutEffect(() => {
    claimMenu(owner, hasModal);
  }, [owner, hasModal]);
  useLayoutEffect(() => () => releaseMenu(owner), [owner]);
  return hasModal && host.slot ? createPortal(modal, host.slot) : null;
}

/** Root renders this once: the book while any route claims it. */
export function MenuHost() {
  const host = useMenuHost();
  return host.shown ? <MenuBook stepOpen={host.modal} /> : null;
}

function MenuBook({ stepOpen }: { stepOpen: boolean }) {
  const t = useT();
  const route = useRoute();
  const audio = useMenuAudio();
  const data = useMenuData();
  // each time the book comes on screen (first start, back from the game or the Workshop) it asks again; until both
  // answers are in it shows what it had — the very first start shows one stable «Загрузка…» page
  useEffect(() => {
    void refreshMenuData();
  }, []);
  const list = useMemo(() => sortSaves(data.saves ?? []), [data.saves]);
  const last = list[0];
  const showSaves = route.path === '/' && route.query.get('saves') === 'all';
  const modalOpen = stepOpen || showSaves;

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
  const fs = useFullscreen();
  // U03: Esc on the bare menu leaves full screen (a modal keeps Esc for closing itself)
  useEffect(() => {
    if (modalOpen || !fs.on) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') void exitFullscreen(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [modalOpen, fs.on]);

  const loading = data.status === 'initial';
  const empty = data.status === 'ready' && !last;
  const unreadable = data.status === 'error' && !isMissing(data.error);
  const [brandA, brandB] = splitLogo(t('menu.logo'));
  const item = last ? data.catalog?.find((i) => i.campaign_id === last.campaign_id) : undefined;
  // the first command takes the focus once the page knows what it holds; a closed step returns the focus to the
  // command that opened it (Modal), so nothing jumps when a window closes
  const firstRef = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (modalOpen || loading) return;
    const a = document.activeElement;
    if (!a || a === document.body || !document.contains(a)) firstRef.current?.focus({ preventScroll: true });
  }, [loading, modalOpen, last?.playthrough_id]);

  return (
    <div className={`tb-menu tb-book-menu${empty ? ' tb-menu-empty' : ''}`} data-testid="main-menu" data-menu-audio={audio}
      data-menu-state={data.status}>
      <div className="tb-book-backdrop" aria-hidden="true" style={{ backgroundImage: `url(${bookArtSmall})` }} />
      <div className="tb-book-stage" inert={modalOpen ? true : undefined}>
        <img className="tb-book-art" src={bookArt} srcSet={`${bookArtSmall} 1120w, ${bookArt} 1671w`}
          sizes="min(100vw, 177.6vh)" alt="" aria-hidden="true" draggable={false} />
        <div className="tb-glow" aria-hidden="true">
          <span className="tb-aurora a1" />
          <span className="tb-aurora a2" />
          <span className="tb-firelight" />
        </div>
        <header className="tb-book-logo">
          <h1 id="menu-title" className="tb-logo-text" aria-label={t('menu.logo')}>
            <span aria-hidden="true">{brandA}</span>{brandB && <span aria-hidden="true">{brandB}</span>}
          </h1>
          <span className="tb-logo-rule" aria-hidden="true"><Star /></span>
          <span className="tb-sr">{t('menu.scene_label')}</span>
        </header>

        <section className="tb-page tb-page-light" aria-label={t(last ? 'menu.last_save' : 'menu.empty.title')}>
          {loading && <div className="tb-page-wait" aria-busy="true">{t('common.loading')}</div>}
          {last && <LastSave s={last} item={item} />}
          {empty && (
            <div className="tb-empty" data-testid="saves-empty">
              <figure className="tb-page-picture" data-kind="invitation"><img src={emptyArt} alt="" draggable={false} /></figure>
              <h2 className="tb-page-title">{t('menu.empty.title')}</h2>
              <PageRule />
              <p className="tb-page-text">{t('menu.empty.text')}</p>
            </div>
          )}
          {unreadable && <p className="tb-page-line tb-warn" role="alert" data-testid="saves-unreadable">{t('menu.saves_unreadable')}</p>}
        </section>

        <main className="tb-page tb-page-dark" aria-labelledby="menu-title">
          <nav className="tb-menu-col tb-menu-nav" aria-label={t('menu.nav')} onKeyDown={moveFocus}>
            {last && (
              <>
                <button type="button" className="tb-book-cmd tb-book-primary" data-testid="continue"
                  ref={(el) => { firstRef.current = el; }} onClick={() => continueSave(last)}>
                  <span>{t(last.progress?.outcome ? 'menu.view_ending' : 'menu.continue')}</span>
                </button>
                <button type="button" className="tb-book-cmd tb-book-minor" data-testid="other-saves" disabled={list.length < 2}
                  title={list.length < 2 ? t('menu.no_other_saves') : undefined} onClick={() => navigate('/?saves=all')}>
                  <span>{t('menu.other_saves_btn')}</span>
                </button>
              </>
            )}
            <a className={`tb-book-cmd${empty ? ' tb-book-primary' : ''}`} href="/start" onClick={linkTo('/start')} data-testid="menu-start"
              ref={(el) => { if (!last) firstRef.current = el; }}>
              <span>{t('menu.start')}</span>
            </a>
            <a className="tb-book-cmd" href="/workshop" onClick={linkTo('/workshop')} data-testid="menu-workshop"><span>{t('menu.workshop')}</span></a>
            <a className="tb-book-cmd" href="/settings" onClick={linkTo('/settings')} data-testid="menu-settings"><span>{t('menu.settings')}</span></a>
            <button type="button" className="tb-book-cmd" onClick={exit} data-testid="menu-exit"><span>{t('menu.exit')}</span></button>
          </nav>
          {exitHint && <p className="tb-book-hint" role="status">{t('menu.exit_hint')}</p>}
        </main>

        {fs.available && (
          <button type="button" className="tb-fs-btn" onClick={fs.toggle} aria-pressed={fs.on} data-testid="menu-fullscreen"
            title={t(fs.on ? 'menu.fullscreen_off_hint' : 'menu.fullscreen_on_hint')}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d={fs.on ? 'M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5' : 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5'} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
            <span className="tb-sr">{t(fs.on ? 'menu.fullscreen_off' : 'menu.fullscreen_on')}</span>
          </button>
        )}
      </div>
      {showSaves && !stepOpen && <SavesModal list={list} catalog={data.catalog} />}
      {/* the step windows of the routes (portals of MainMenu) */}
      <div ref={setMenuSlot} className="tb-menu-slot" data-testid="menu-slot" />
    </div>
  );
}

/** «TABLE BOUND» → «TABLE» / «BOUND», the two lines of the reference logo. */
function splitLogo(text: string): [string, string] {
  const at = text.lastIndexOf(' ');
  return at > 0 ? [text.slice(0, at), text.slice(at + 1)] : [text, ''];
}

function heroLine(h: NonNullable<SaveSummary['heroes']>[number], className: (id: string) => string | undefined) {
  // the pinned class name from the save; older saves: the library name; never a raw id
  return { name: h.name ?? '?', cls: h.class_name ?? (h.class_id ? className(h.class_id) ?? null : null) };
}

const Star = () => (
  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 1 2.2 8.8L23 12l-8.8 2.2L12 23l-2.2-8.8L1 12l8.8-2.2Z" fill="currentColor" /></svg>
);
const PageRule = () => <span className="tb-page-rule" aria-hidden="true"><Star /></span>;

/**
 * The light page's framed plate. The server already chose the picture by its one rule (backend media.menu_picture:
 * the entered scene's or the campaign's explicit illustration, never a map background, minimap or board snapshot);
 * with none, or when it does not load, the neutral northern frame (a crop of the menu's own base picture). The plate
 * has a fixed place, so nothing jumps when a picture arrives or fails.
 */
export function BookPicture({ image }: { image?: string | null }) {
  const [failed, setFailed] = useState<string | null>(null);
  const src = image && failed !== image ? imageSrc(image) : null;
  return (
    <figure className="tb-page-picture" data-testid="last-save-picture" data-kind={src ? 'illustration' : 'neutral'}>
      <img src={src ?? northArt} alt="" draggable={false} onError={src ? () => setFailed(image ?? null) : undefined} />
    </figure>
  );
}

function LastSave({ s, item }: { s: SaveSummary; item?: LaunchItem }) {
  const t = useT();
  const idx = useLibraryIndex();
  const heroes = (s.heroes ?? []).map((h) => ({ ...heroLine(h, (id) => idx.byId(id)?.name), alive: h.alive !== false }));
  const where = whereLine(s, t);
  return (
    <div className="tb-save" data-testid="last-save">
      <BookPicture image={s.image} />
      <h2 className="tb-page-title" title={s.campaign_name}>{s.campaign_name}</h2>
      <PageRule />
      {item?.premise && <p className="tb-page-text tb-premise" data-testid="last-save-premise" title={item.premise}>{item.premise}</p>}
      {where && <p className="tb-page-line tb-where" data-testid="last-save-where" title={where}>{where}</p>}
      {heroes.length > 0 && (
        <ul className="tb-page-line tb-heroes" aria-label={t('menu.heroes')} data-testid="last-save-heroes" title={heroes.map((h) => (h.cls ? `${h.name} · ${h.cls}` : h.name)).join(', ')}>
          {heroes.map((h, i) => (
            <li key={i} className={h.alive ? '' : 'fallen'} title={h.alive ? undefined : t('menu.hero_fallen')}>
              {h.name}{h.cls && <> · {h.cls}</>}
              {!h.alive && <span className="tb-sr"> ({t('menu.hero_fallen')})</span>}
            </li>
          ))}
        </ul>
      )}
      <p className="tb-page-line"><span className="tb-sr">{t('menu.last_save')}: </span><span data-testid="last-save-when">{formatWhen(s.saved_at)}</span></p>
    </div>
  );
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
          const where = whereLine(s, t);
          return (
            <li key={s.playthrough_id} className="tb-save-row" data-testid={`save-${s.playthrough_id}`}>
              <CoverArt id={s.campaign_id ?? s.campaign_name} name={s.campaign_name} image={s.image} className="tb-cover tb-save-thumb" />
              <div className="grow">
                <strong>{s.campaign_name}</strong>
                <div className="tb-hint">{(s.heroes ?? []).map((h) => { const x = heroLine(h, (id) => idx.byId(id)?.name); return x.cls ? `${x.name} (${x.cls})` : x.name; }).join(', ')}</div>
                <div className="tb-hint">{formatWhen(s.saved_at)}</div>
                {item?.premise && <div className="tb-hint clamp">{item.premise}</div>}
                {where && <p className="tb-save-progress">{where}</p>}
              </div>
              <button className="tb-btn primary" onClick={() => continueSave(s)} data-testid="save-continue">{t(s.progress?.outcome ? 'menu.view_ending' : 'menu.continue')}</button>
            </li>
          );
        })}
      </ul>
    </Modal>
  );
}
