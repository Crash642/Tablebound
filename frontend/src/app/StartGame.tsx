/**
 * `/start` — the launch path as modals over the main menu (D1, approved TABLEBOUND_D1_modal_flow_FINAL):
 *   kind of game (0.3.0 rework, owner's decision U31/U27): «Кампания» (a prepared story) or «Свободный стол» (your own
 *   story on prepared maps; no GM and no phones required), the AI adventure visible but locked
 *   → for a campaign: with a GM / without a GM
 *   → catalog of compatible published content (search, heroes, origin, playthrough state, sort — only fields the
 *     backend really has) → the content card (picture, description, facts) → «Подготовить игру» opens the party
 *     parameters (`/game?campaign=…`, Lobby step 1). Drafts never appear: only published versions.
 */
import { useEffect, useMemo, useState } from 'react';
import { type LaunchItem } from '../api/v2';
import { useT } from '../i18n';
import { MainMenu } from './MainMenu';
import { CoverArt } from './menu/art';
import { refreshMenuData, useMenuData } from './menu/menuData';
import { Modal } from './menu/Modal';
import { navigate, useRoute } from './router';
import { LoadState, type Loaded } from './ui';

const MODES = ['gm', 'no_gm', 'free_table', 'ai_dynamic'] as const;
/** the first choice; a campaign then asks with or without a GM */
const KINDS = ['campaign', 'free_table', 'ai_dynamic'] as const;
const CAMPAIGN_MODES = ['no_gm', 'gm'] as const;
type IconKind = 'campaign' | (typeof MODES)[number];
export type StartMode = (typeof MODES)[number];

export function fits(item: LaunchItem, mode: StartMode): boolean {
  if (mode === 'free_table') return item.kind === 'free_table';
  if (item.kind === 'free_table') return false;
  if (mode === 'no_gm') return !item.modes || item.modes.includes('no_gm') || item.modes.includes('solo');
  return !item.modes || item.modes.includes(mode);
}

const RESULT_TONE = { victory: 'ok', neutral: 'ok', defeat: 'bad', never_finished: 'warn' } as const;

export function StartGame() {
  const q = useRoute().query;
  const raw = q.get('mode') ?? '';
  const mode = (MODES as readonly string[]).includes(raw) ? (raw as StartMode) : null;
  const campaign = q.get('campaign');
  const version = Number(q.get('version')) || null;
  let modal;
  if (raw === 'campaign') modal = <CampaignModeStep />;
  else if (!mode || mode === 'ai_dynamic') modal = <ModeStep />;
  else if (campaign) modal = <DetailStep mode={mode} campaign={campaign} version={version} />;
  else modal = <CatalogStep mode={mode} />;
  return <MainMenu modal={modal} />;
}

const toMenu = () => navigate('/');

/** The launch catalog from the menu's store (menuData.ts): a step shows the last good list at once (no «Загрузка…»
 * between catalog and card) and asks the server again; an error is shown only when there is nothing to show. */
function useCatalog(): Loaded<LaunchItem[]> {
  const d = useMenuData();
  useEffect(() => {
    void refreshMenuData();
  }, []);
  return { data: d.catalog, error: d.catalog === undefined ? d.catalogError : undefined, loading: d.catalog === undefined,
    reload: () => void refreshMenuData() };
}

function ModeIcon({ m }: { m: IconKind }) {
  const p = { stroke: 'currentColor', strokeWidth: 3.2, fill: 'none', strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const };
  return (
    <svg className="tb-mode-icon" viewBox="0 0 48 48" aria-hidden="true">
      {m === 'campaign' && <><path {...p} d="M10 8h22a6 6 0 0 1 6 6v26H16a6 6 0 0 1-6-6Z" /><path {...p} d="M10 34a6 6 0 0 1 6-6h22" /><path {...p} d="M18 15h12M18 21h8" /></>}
      {m === 'no_gm' && <><circle {...p} cx="17" cy="16" r="6" /><circle {...p} cx="33" cy="18" r="5" /><path {...p} d="M6 38c1-8 6-12 11-12s10 4 11 12M27 36c1-6 3-9 6-9 4 0 7 3 8 9" /></>}
      {m === 'gm' && <><path {...p} d="M14 10h20v24H14Z" /><path {...p} d="M19 16h10M19 22h10M19 28h6" /><path {...p} d="M34 30l6 6M10 38l6-6" /></>}
      {m === 'free_table' && <><path {...p} d="M6 14l12-4 12 4 12-4v24l-12 4-12-4-12 4Z" /><path {...p} d="M18 10v24M30 14v24" /></>}
      {m === 'ai_dynamic' && <><rect {...p} x="12" y="22" width="24" height="18" rx="4" /><path {...p} d="M17 22v-6a7 7 0 0 1 14 0v6" /><circle cx="24" cy="31" r="2.4" fill="currentColor" /></>}
    </svg>
  );
}

function ModeCards({ list, first }: { list: readonly IconKind[]; first: IconKind }) {
  const t = useT();
  return (
    <div className="tb-modes" role="list">
      {list.map((m) => (
        <button key={m} role="listitem" className="tb-mode mode-card" disabled={m === 'ai_dynamic'} data-autofocus={m === first ? true : undefined}
          onClick={() => navigate(`/start?mode=${m}`)} data-testid={`mode-${m}`} aria-describedby={`mode-${m}-hint`}>
          <ModeIcon m={m} />
          <span>
            <strong>{t(`start.mode.${m}`)}</strong>
            <span className="tb-mode-text" id={`mode-${m}-hint`}>{t(`start.mode.${m}.hint`)}</span>
            {m === 'ai_dynamic' && (
              <span className="tb-lock">
                <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><rect x="5" y="11" width="14" height="10" rx="2" fill="none" stroke="currentColor" strokeWidth="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" fill="none" stroke="currentColor" strokeWidth="2" /></svg>
                {t('start.locked')}
              </span>
            )}
          </span>
        </button>
      ))}
    </div>
  );
}

function ModeStep() {
  const t = useT();
  return (
    <Modal title={t('start.choose_kind')} onClose={toMenu} testId="start-modes">
      <ModeCards list={KINDS} first="campaign" />
    </Modal>
  );
}

/** Inside «Кампания»: the same story with a live GM or without one. */
function CampaignModeStep() {
  const t = useT();
  return (
    <Modal title={t('start.choose_mode')} onClose={toMenu} testId="start-campaign-modes"
      back={{ label: t('start.back.kinds'), onClick: () => navigate('/start'), testId: 'start-back' }}
      crumbs={<b>{t('start.mode.campaign')}</b>}>
      <ModeCards list={CAMPAIGN_MODES} first="no_gm" />
    </Modal>
  );
}

type Sort = 'new' | 'name' | 'heroes';
type Progress = 'all' | 'new' | 'in_progress' | 'done';

function modeName(t: ReturnType<typeof useT>, mode: StartMode) {
  return mode === 'free_table' ? t('start.mode.free_table') : `${t('start.mode.campaign')} / ${t(`start.mode.${mode}`)}`;
}

function CatalogStep({ mode }: { mode: StartMode }) {
  const t = useT();
  const cat = useCatalog();
  const [q, setQ] = useState('');
  const [heroes, setHeroes] = useState(0);
  const [origin, setOrigin] = useState('');
  const [progress, setProgress] = useState<Progress>('all');
  const [sort, setSort] = useState<Sort>('new');
  const compatible = useMemo(() => (cat.data ?? []).filter((i) => fits(i, mode)), [cat.data, mode]);
  const maxHeroes = Math.max(1, ...compatible.map((i) => i.players?.max ?? 1));
  const origins = [...new Set(compatible.map((i) => i.origin).filter(Boolean))] as string[];
  return (
    <Modal title={t(mode === 'free_table' ? 'start.catalog.free_table' : 'start.catalog.title')} onClose={toMenu} testId="start-catalog"
      back={{ label: t(mode === 'free_table' ? 'start.back.kinds' : 'start.back.modes'), onClick: () => navigate(mode === 'free_table' ? '/start' : '/start?mode=campaign'), testId: 'start-back' }}
      crumbs={<><b>{modeName(t, mode)}</b> / {t('start.crumb.catalog')}</>}>
      <div className="tb-filters" role="search">
        <label>{t('start.filter.search')}
          <input type="search" placeholder={t('start.filter.search_ph')} value={q} onChange={(e) => setQ(e.target.value)} data-testid="catalog-search" data-autofocus />
        </label>
        <label>{t('start.players')}
          <select value={heroes} onChange={(e) => setHeroes(Number(e.target.value))} data-testid="catalog-heroes">
            <option value={0}>{t('start.filter.any_count')}</option>
            {Array.from({ length: maxHeroes }, (_, i) => i + 1).map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </label>
        <label>{t('start.filter.origin')}
          <select value={origin} onChange={(e) => setOrigin(e.target.value)} data-testid="catalog-origin">
            <option value="">{t('start.filter.any_origin')}</option>
            {origins.map((o) => <option key={o} value={o}>{t(`origin.${o}`)}</option>)}
          </select>
        </label>
        <label>{t('start.filter.progress')}
          <select value={progress} onChange={(e) => setProgress(e.target.value as Progress)} data-testid="catalog-progress">
            {(['all', 'new', 'in_progress', 'done'] as const).map((p) => <option key={p} value={p}>{t(`start.filter.progress.${p}`)}</option>)}
          </select>
        </label>
        <label>{t('start.filter.sort')}
          <select value={sort} onChange={(e) => setSort(e.target.value as Sort)} data-testid="catalog-sort">
            {(['new', 'name', 'heroes'] as const).map((s) => <option key={s} value={s}>{t(`start.filter.sort.${s}`)}</option>)}
          </select>
        </label>
      </div>
      <LoadState value={cat} testId="catalog">
        {() => <CatalogList items={compatible} mode={mode} q={q} heroes={heroes} origin={origin} progress={progress} sort={sort} />}
      </LoadState>
    </Modal>
  );
}

function played(i: LaunchItem): Progress {
  if (i.completion === 'in_progress') return 'in_progress';
  if (i.completion === 'completed' || (i.result && i.result !== 'not_started' && i.result !== 'never_finished')) return 'done';
  return 'new';
}

function CatalogList({ items, mode, q, heroes, origin, progress, sort }: {
  items: LaunchItem[]; mode: StartMode; q: string; heroes: number; origin: string; progress: Progress; sort: Sort;
}) {
  const t = useT();
  const shown = useMemo(() => {
    const needle = q.trim().toLocaleLowerCase();
    const list = items.filter((i) => (!needle || i.name.toLocaleLowerCase().includes(needle))
      && (!heroes || ((i.players?.min ?? 1) <= heroes && heroes <= (i.players?.max ?? 1)))
      && (!origin || i.origin === origin)
      && (progress === 'all' || played(i) === progress));
    return list.sort((a, b) => sort === 'name' ? a.name.localeCompare(b.name)
      : sort === 'heroes' ? (b.players?.max ?? 1) - (a.players?.max ?? 1) || a.name.localeCompare(b.name)
        : (b.published_at ?? '').localeCompare(a.published_at ?? ''));
  }, [items, q, heroes, origin, progress, sort]);
  if (items.length === 0) return <p className="tb-empty-list" data-testid="catalog-empty">{t('start.empty')}</p>;
  return (
    <>
      <p className="tb-found" role="status" data-testid="catalog-found">{t('start.found', { count: shown.length })}</p>
      {shown.length === 0
        ? <p className="tb-empty-list" data-testid="catalog-none">{t('start.none_match')}</p>
        : (
          <ul className="tb-catalog catalog" data-testid="catalog-list">
            {shown.map((i) => (
              <li key={`${i.campaign_id}@${i.version}`}>
                <button className="tb-cat-card" data-testid="catalog-choose"
                  onClick={() => navigate(`/start?mode=${mode}&campaign=${encodeURIComponent(i.campaign_id)}&version=${i.version}`)}>
                  <CoverArt id={i.campaign_id} name={i.name} image={i.cover} />
                  <span className="tb-cat-body">
                    <strong>{i.name}</strong>
                    {i.premise && <p>{i.premise}</p>}
                    <span className="tb-cat-meta">
                      <span>{t('start.heroes_range', { min: i.players?.min ?? 1, max: i.players?.max ?? 1 })}</span>
                      {i.duration && <span>{t(`campaign.duration.${i.duration}`)}</span>}
                    </span>
                    <span className="tb-cat-tags"><Tags i={i} /></span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
    </>
  );
}

function Tags({ i }: { i: LaunchItem }) {
  const t = useT();
  return (
    <>
      {i.result && i.result !== 'not_started'
        ? <span className={`tb-tag ${RESULT_TONE[i.result]}`} data-testid="catalog-result" data-result={i.result}
            title={i.results ? t('start.results', { victory: i.results.victory, defeat: i.results.defeat, open: i.results.never_finished }) : undefined}>{t(`start.result.${i.result}`)}</span>
        : i.completion === 'completed' && <span className="tb-tag ok">{t('start.completion.completed')}</span>}
      {i.completion === 'in_progress' && <span className="tb-tag" data-testid="catalog-saved">{t('start.completion.in_progress')}</span>}
      {(!i.result || i.result === 'not_started') && i.completion !== 'in_progress' && i.completion !== 'completed' && <span className="tb-tag">{t('start.completion.new')}</span>}
    </>
  );
}

function DetailStep({ mode, campaign, version }: { mode: StartMode; campaign: string; version: number | null }) {
  const t = useT();
  const cat = useCatalog();
  const item = cat.data?.find((i) => i.campaign_id === campaign && (!version || i.version === version)) ?? cat.data?.find((i) => i.campaign_id === campaign);
  const back = () => navigate(`/start?mode=${mode}`);
  return (
    <Modal title={t(mode === 'free_table' ? 'start.detail.free_table' : 'start.detail.title')} onClose={toMenu} testId="start-detail"
      back={{ label: t('start.back.catalog'), onClick: back, testId: 'start-back' }}
      crumbs={<><b>{modeName(t, mode)}</b> / {item?.name ?? campaign}</>}
      footer={item && (
        <>
          <span className="tb-hint">{t('start.detail.next_hint')}</span>
          <button className="tb-btn primary big" style={{ width: 'auto' }} data-autofocus data-testid="detail-prepare"
            onClick={() => navigate(`/game?campaign=${encodeURIComponent(item.campaign_id)}&version=${item.version}&mode=${mode}`)}>
            {t('start.detail.prepare')}
            <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M9 5l7 7-7 7" stroke="currentColor" strokeWidth="2.4" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
          </button>
        </>
      )}>
      <LoadState value={cat} testId="detail">
        {() => !item ? <p className="tb-empty-list" data-testid="detail-missing">{t('start.detail.missing')}</p> : (
          <div className="tb-detail" data-testid="campaign-detail">
            <div className="tb-detail-art"><CoverArt id={item.campaign_id} name={item.name} image={item.cover} /></div>
            <div className="tb-detail-text">
              <h3>{item.name}</h3>
              {item.premise ? <p className="tb-premise">{item.premise}</p> : <p className="tb-premise tb-hint">{t('start.detail.no_premise')}</p>}
              <dl className="tb-facts">
                <div><dt>{t('start.fact.heroes')}</dt><dd>{(item.players?.min ?? 1) === (item.players?.max ?? 1) ? item.players?.min ?? 1 : `${item.players?.min ?? 1}–${item.players?.max ?? 1}`}</dd></div>
                <div><dt>{t('start.fact.duration')}</dt><dd>{item.duration ? t(`campaign.duration.${item.duration}`) : t('start.fact.unknown')}</dd></div>
                <div><dt>{t('start.fact.origin')}</dt><dd>{item.origin ? t(`origin.${item.origin}`) : t('start.fact.unknown')}</dd></div>
                <div><dt>{t('start.fact.published')}</dt><dd>{item.published_at ? new Date(item.published_at).toLocaleDateString() : t('start.fact.unknown')}</dd></div>
                <div><dt>{t('start.fact.version')}</dt><dd>{item.version}{item.versions && item.versions > 1 ? ` (${t('start.fact.versions', { count: item.versions })})` : ''}</dd></div>
                {mode !== 'gm' && mode !== 'free_table' && <div><dt>{t('start.fact.voice')}</dt><dd data-testid="detail-voice">{item.voice?.voiced ? t('start.fact.voice_some', { n: item.voice.voiced, m: item.voice.points }) : t('start.fact.voice_none')}</dd></div>}
                <div><dt>{t('start.fact.progress')}</dt><dd className="tb-cat-tags"><Tags i={item} /></dd></div>
              </dl>
            </div>
          </div>
        )}
      </LoadState>
    </Modal>
  );
}
