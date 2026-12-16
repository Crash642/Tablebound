/** «Кампании»: list of drafts (with published versions), the initial card, the workspace. */
import { useState } from 'react';
import type { Campaign } from '../../api/types';
import { v2, type CampaignSummary } from '../../api/v2';
import { linkTo, navigate, useRoute } from '../../app/router';
import { describeError, LoadState, useLoad } from '../../app/ui';
import { useT } from '../../i18n';
import { ImportPanel } from '../ImportPanel';
import { newId } from '../ids';
import { CampaignWorkspace } from './CampaignWorkspace';
import { ParamsForm } from './ParamsForm';

export function CampaignsSection() {
  const route = useRoute();
  const sub = route.parts[2];
  if (sub === 'new') return <CampaignCreate />;
  if (sub) return <CampaignWorkspace key={sub} id={decodeURIComponent(sub)} />;
  return <CampaignList />;
}

function CampaignList() {
  const t = useT();
  const list = useLoad((s) => v2.campaigns.list(s), 'campaigns');
  const [importing, setImporting] = useState(false);
  return (
    <div className="content-list">
      <div className="filters">
        <button onClick={() => setImporting((x) => !x)} aria-expanded={importing} data-testid="import-toggle">{t('ws.import.title')}</button>
        <span className="grow" />
        <a className="button primary" href="/workshop/campaigns/new" onClick={linkTo('/workshop/campaigns/new')} data-testid="campaign-create">{t('campaign.create')}</a>
      </div>
      {importing && <ImportPanel onDone={list.reload} />}
      <LoadState value={list} testId="campaigns">
        {(items) => <Items items={items} />}
      </LoadState>
    </div>
  );
}

function Items({ items }: { items: CampaignSummary[] }) {
  const t = useT();
  if (!items.length) return <p className="muted" data-testid="campaigns-empty">{t('campaign.empty')}</p>;
  return (
    <ul className="item-list" data-testid="campaign-items">
      {items.map((c) => (
        <li key={c.id}>
          <a className="item-link" href={`/workshop/campaigns/${encodeURIComponent(c.id)}`} onClick={linkTo(`/workshop/campaigns/${encodeURIComponent(c.id)}`)}>
            <span className="item-name">{c.name}</span>
            <span className="muted">
              {c.prep && t(`campaign.prep.${c.prep}`)}
              {c.updated_at && ` · ${t('campaign.updated', { when: new Date(c.updated_at).toLocaleString() })}`}
              {c.created_at && ` · ${t('campaign.created', { when: new Date(c.created_at).toLocaleDateString() })}`}
            </span>
            {c.latest_version ? <span className="pill ok">{t('campaign.published_v', { v: c.latest_version })}</span> : <span className="pill">{t('campaign.draft')}</span>}
          </a>
        </li>
      ))}
    </ul>
  );
}

/** Initial card (§5.2 step 1): name, description, premise, parameters. Then the workspace, maps first. */
function CampaignCreate() {
  const t = useT();
  const [c, setC] = useState<Campaign>({ id: '', name: '', description: '', premise: '', kind: 'story', prep: 'manual', duration: 'short',
    party: { min_heroes: 1, max_heroes: 2 }, setting: 'fantasy', sets: [], scenes: [], transitions: [], quests: [], texts: {}, seed: 0, tags: [] });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const create = async () => {
    setBusy(true);
    setErrors({});
    try {
      const body = { ...c, id: newId('campaign', c.name), seed: Math.floor(Math.random() * 2 ** 31) };
      const r = await v2.campaigns.create(body);
      navigate(`/workshop/campaigns/${encodeURIComponent(r?.id ?? body.id)}?tab=scenes`);
    } catch (e) {
      const msg = describeError(e);
      setErrors(/name/.test((e as { code?: string }).code ?? '') ? { name: msg } : { general: msg });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="def-card" data-testid="campaign-create-card">
      <header className="def-head"><h2>{t('campaign.new_title')}</h2></header>
      <p className="muted">{t('campaign.new_hint')}</p>
      <ParamsForm c={c} set={(p) => setC((x) => ({ ...x, ...p }))} errors={errors} />
      {errors.general && <div className="notice err" role="alert" data-testid="save-error">{errors.general}</div>}
      <footer className="def-foot">
        <button onClick={() => navigate('/workshop/campaigns')}>{t('common.cancel')}</button>
        <span className="grow" />
        <button className="primary" disabled={busy || !c.name.trim()} onClick={create} data-testid="campaign-create-save">{t('campaign.create_and_open')}</button>
      </footer>
    </div>
  );
}
