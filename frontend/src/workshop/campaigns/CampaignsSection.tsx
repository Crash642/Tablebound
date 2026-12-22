/**
 * «Кампании» (D4 v3): the catalogue as a card grid (cover, status, name, description, players, duration,
 * scenes, setting · version, «Открыть редактор» and a copy), filters by setting / status / origin / players /
 * duration / tag and sort by name or date; the creation card (the «Настройки» of a new draft) and the workspace.
 */
import { useMemo, useState } from 'react';
import type { Campaign } from '../../api/types';
import { v2, type CampaignSummary } from '../../api/v2';
import { navigate, useRoute } from '../../app/router';
import { describeError, LoadState, useLoad } from '../../app/ui';
import { imageSrc } from '../../game/api';
import { useT } from '../../i18n';
import { newId } from '../ids';
import { leaveSaved, useWork } from '../session';
import { EditorTop, Empty, norm, Pill, showToast, tOr } from '../ui';
import { CampaignWorkspace } from './CampaignWorkspace';
import { ParamsForm, SETTINGS } from './ParamsForm';

export function CampaignsSection() {
  const route = useRoute();
  const sub = route.parts[2];
  if (sub === 'new') return <CampaignCreate />;
  if (sub) return <CampaignWorkspace key={sub} id={decodeURIComponent(sub)} />;
  return <CampaignCatalog />;
}

const DURATIONS = ['short', 'medium', 'long'];
const PREPS = ['manual', 'procedural', 'hybrid', 'ai'];

function CampaignCatalog() {
  const t = useT();
  const list = useLoad((s) => v2.campaigns.list(s), 'campaigns');
  const [f, setF] = useState({ q: '', setting: '', status: '', prep: '', players: '', duration: '', tag: '', sort: 'name' });
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  return (
    <div className="page" data-testid="campaign-catalog">
      <div className="heading">
        <div><h1>{t('ws.section.campaigns')}</h1><p>{t('d4.lead.campaigns')}</p></div>
        <button className="primary headline-btn" onClick={() => navigate('/workshop/campaigns/new')} data-testid="campaign-create">+ {t('d4.create')}</button>
      </div>
      <div className="toolbar" role="search">
        <input type="search" placeholder={t('d4.search_name')} value={f.q} onChange={set('q')} aria-label={t('d4.search_name')} data-testid="campaign-search" />
        <select value={f.setting} onChange={set('setting')} aria-label={t('d4.setting')}>
          <option value="">{t('ws.all_settings')}</option>
          {SETTINGS.map((s) => <option key={s} value={s}>{tOr(t, `ws.setting.${s}`, s)}</option>)}
        </select>
        <select value={f.status} onChange={set('status')} aria-label={t('d4.status')} data-testid="campaign-filter-status">
          <option value="">{t('d4.all_statuses')}</option>
          <option value="draft">{t('d4.drafts')}</option>
          <option value="published">{t('d4.published_many')}</option>
        </select>
        <select value={f.prep} onChange={set('prep')} aria-label={t('d4.origin')}>
          <option value="">{t('d4.any_origin')}</option>
          {PREPS.map((p) => <option key={p} value={p}>{t(`campaign.prep.${p}`)}</option>)}
        </select>
        <select value={f.players} onChange={set('players')} aria-label={t('d4.players')}>
          <option value="">{t('d4.players')}</option>
          {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
        <select value={f.duration} onChange={set('duration')} aria-label={t('d4.camp.duration')}>
          <option value="">{t('d4.camp.duration')}</option>
          {DURATIONS.map((d) => <option key={d} value={d}>{t(`campaign.duration.${d}`)}</option>)}
        </select>
        <input placeholder={t('d4.tag')} value={f.tag} onChange={set('tag')} style={{ maxWidth: 130 }} aria-label={t('d4.tag')} />
        <select value={f.sort} onChange={set('sort')} aria-label={t('ws.sort')} data-testid="campaign-sort">
          <option value="name">{t('d4.sort.name')}</option>
          <option value="date">{t('d4.sort.date')}</option>
        </select>
        <LoadState value={list}>{(items) => <span className="caption" data-testid="result-count">{t('d4.n_of', { n: filterCampaigns(items, f).length, total: items.length })}</span>}</LoadState>
      </div>
      <LoadState value={list} testId="campaigns">
        {(items) => <Tiles items={filterCampaigns(items, f)} all={items} reload={list.reload} />}
      </LoadState>
    </div>
  );
}

function filterCampaigns(items: CampaignSummary[], f: Record<string, string>): CampaignSummary[] {
  const q = norm(f.q), tag = norm(f.tag);
  return items.filter((c) => {
    if (q && !norm(`${c.name} ${c.description ?? ''} ${c.premise ?? ''}`).includes(q)) return false;
    if (tag && !(c.tags ?? []).some((x) => norm(x).includes(tag))) return false;
    if (f.setting && c.setting !== f.setting) return false;
    if (f.status === 'published' && !c.latest_version) return false;
    if (f.status === 'draft' && c.latest_version) return false;
    if (f.prep && c.prep !== f.prep) return false;
    if (f.duration && c.duration !== f.duration) return false;
    if (f.players && c.players && !(c.players.min <= Number(f.players) && c.players.max >= Number(f.players))) return false;
    return true;
  }).sort((a, b) => (f.sort === 'date' ? String(b.updated_at ?? '').localeCompare(String(a.updated_at ?? '')) : a.name.localeCompare(b.name)));
}

function Tiles({ items, all, reload }: { items: CampaignSummary[]; all: CampaignSummary[]; reload: () => void }) {
  const t = useT();
  const [busy, setBusy] = useState<string | null>(null);
  const names = useMemo(() => new Set(all.map((c) => norm(c.name))), [all]);
  if (!items.length) return <Empty testId="campaigns-empty">{all.length ? t('d4.nothing_found') : t('campaign.empty')}</Empty>;
  const copy = async (c: CampaignSummary) => {
    setBusy(c.id);
    try {
      const r = await v2.campaigns.get(c.id);
      let name = t('d4.copy_name', { name: c.name });
      for (let i = 2; names.has(norm(name)); i++) name = t('d4.copy_name_n', { name: c.name, n: i });
      const body: Campaign = { ...r.campaign, id: newId('campaign', name), name };
      const made = await v2.campaigns.create(body);
      showToast(t('d4.copied', { name }));
      reload();
      navigate(`/workshop/campaigns/${encodeURIComponent(made?.id ?? body.id)}`);
    } catch (e) {
      showToast(describeError(e), 'err');
    } finally { setBusy(null); }
  };
  return (
    <div className="catalog-grid" data-testid="campaign-items">
      {items.map((c) => {
        const open = () => navigate(`/workshop/campaigns/${encodeURIComponent(c.id)}`);
        return (
          <article className="tile" key={c.id} data-testid="campaign-tile">
            <div className={`heroimg${c.cover ? '' : ' noimg'}`} style={c.cover ? { backgroundImage: `url('${imageSrc(c.cover)}')` } : undefined}>
              {!c.cover && <span className="glyph-big" aria-hidden="true">▤</span>}
              {c.latest_version ? <Pill>{t('d4.published_v', { v: c.latest_version })}</Pill> : <Pill tone="warn">{t('campaign.draft')}</Pill>}
            </div>
            <div className="tilebody">
              <h2 className="item-name">{c.name}</h2>
              <p>{c.description || c.premise || t('d4.no_description')}</p>
              <div className="tilemeta">
                {c.players && <span>{t('d4.players_range', { min: c.players.min, max: c.players.max })}</span>}
                {c.duration && <span>{t(`d4.duration_short.${c.duration}`)}</span>}
                <span>{t('d4.scenes_n', { count: c.scenes ?? 0 })}</span>
              </div>
              <div className="tilemeta">
                {tOr(t, `ws.setting.${c.setting ?? 'fantasy'}`, c.setting ?? '')}{c.prep ? ` · ${t(`campaign.prep.${c.prep}`)}` : ''}
                {c.updated_at ? ` · ${new Date(c.updated_at).toLocaleDateString()}` : ''}
              </div>
              <div className="tilefoot">
                <button className="primary" onClick={open} data-testid="campaign-open">{t('d4.open_editor')}</button>
                <button onClick={() => void copy(c)} disabled={busy === c.id} title={t('d4.make_copy')} aria-label={`${t('d4.make_copy')}: ${c.name}`} data-testid="campaign-copy">⧉</button>
              </div>
            </div>
          </article>
        );
      })}
    </div>
  );
}

/** A new draft starts on the settings card (D4 step 1); saving opens the workspace on «Карты и переходы». */
function CampaignCreate() {
  const t = useT();
  const [c, setC] = useState<Campaign>({ id: '', name: '', description: '', premise: '', kind: 'story', prep: 'manual', duration: 'short',
    party: { min_heroes: 1, max_heroes: 2 }, setting: 'fantasy', sets: [], scenes: [], transitions: [], quests: [], texts: {}, seed: 0, tags: [] });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  /** Stores the draft; null: refused, the card says why. */
  const store = async (): Promise<string | null> => {
    if (!c.name.trim()) {
      setErrors({ name: t('d4.camp.name_required') });
      return null;
    }
    setBusy(true);
    setErrors({});
    try {
      const body = { ...c, id: newId('campaign', c.name), seed: Math.floor(Math.random() * 2 ** 31) };
      return (await v2.campaigns.create(body))?.id ?? body.id;
    } catch (e) {
      const msg = describeError(e);
      setErrors(/name/.test((e as { code?: string }).code ?? '') ? { name: msg } : { general: msg });
      return null;
    } finally {
      setBusy(false);
    }
  };
  const create = async () => {
    const id = await store();
    if (id) leaveSaved(`/workshop/campaigns/${encodeURIComponent(id)}?tab=scenes`, true);
  };
  // what is typed here is work like a map or a card: the menu, «Back» and a reload ask before it is thrown away
  useWork({ title: c.name || t('d4.camp.new'), what: t('ws.what.campaign'), href: '/workshop/campaigns/new', dirty }, async () => !!(await store()));
  return (
    <div className="page" data-testid="campaign-create-card">
      <EditorTop onBack={() => navigate('/workshop/campaigns')} title={c.name || t('d4.camp.new')}
        sub={<div className="row wrap" style={{ marginTop: 5 }}><Pill tone="warn">{t('campaign.draft')}</Pill><span className="caption">{t('campaign.new_hint')}</span></div>}>
        <button className="primary" disabled={busy || !c.name.trim()} onClick={create} data-testid="campaign-create-save">{t('d4.camp.save_draft')}</button>
      </EditorTop>
      <div className="editor-tabs">
        {(['params', 'scenes', 'story', 'links', 'points', 'check'] as const).map((x) => (
          <button key={x} className={x === 'params' ? 'active' : ''} disabled={x !== 'params'}>{t(`d4.camp.tab.${x}`)}</button>
        ))}
      </div>
      <ParamsForm c={c} set={(p) => { setC((x) => ({ ...x, ...p })); setDirty(true); }} errors={errors} />
      {errors.general && <div className="notice error" role="alert" data-testid="save-error" style={{ marginTop: 12 }}>{errors.general}</div>}
      <div className="row" style={{ justifyContent: 'flex-end', marginTop: 14 }}>
        <button className="primary" disabled={busy || !c.name.trim()} onClick={create} data-testid="campaign-create-next">{t('d4.camp.to_maps')} ›</button>
      </div>
    </div>
  );
}
