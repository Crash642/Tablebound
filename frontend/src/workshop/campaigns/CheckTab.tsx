/**
 * «Проверка и публикация»: the mandatory automatic check (ERROR / WARNING / checked items) with
 * click-through to the scene or entity, local publication (disabled while errors exist or the
 * draft changed since the check), optional debug/test launch. Manual playtest is never required.
 */
import { useState } from 'react';
import { STATS, type Issue } from '../../api/types';
import { v2, type ValidationReport } from '../../api/v2';
import { ApiError } from '../../api/http';
import { navigate } from '../../app/router';
import { describeError, isMissing, LoadState, NotAvailable, useLoad } from '../../app/ui';
import { useT } from '../../i18n';
import { IssueList } from '../content/IssueList';
import { Stats } from '../forms/fields';
import { useLibraryIndex } from '../libraryIndex';
import { useWorkspace } from './CampaignWorkspace';

export function CheckTab() {
  const t = useT();
  const ws = useWorkspace();
  const idx = useLibraryIndex();
  const [report, setReport] = useState<ValidationReport | null>(null);
  const [checkedAt, setCheckedAt] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [published, setPublished] = useState<{ version: number } | null>(null);
  const [testState, setTestState] = useState<unknown>(null);
  const [testIssues, setTestIssues] = useState<Issue[] | null>(null);
  const versions = useLoad((s) => v2.campaigns.versions(ws.id).catch((e) => { if (isMissing(e)) return []; throw e; }).then((x) => (s.aborted ? [] : x)), `versions-${ws.id}-${published?.version ?? 0}`);

  const snapshot = JSON.stringify(ws.c);
  const stale = !report || checkedAt !== snapshot || ws.dirty;
  const errors = report?.issues.filter((i) => i.level === 'error').length ?? 0;
  const warnings = report?.issues.filter((i) => i.level === 'warning').length ?? 0;

  const check = async () => {
    setBusy(true);
    setErr(null);
    try {
      if (ws.dirty && !(await ws.save())) return;
      setReport(await v2.campaigns.validate(ws.id));
      setCheckedAt(snapshot);
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  const publish = async () => {
    setBusy(true);
    setErr(null);
    try {
      const r = await v2.campaigns.publish(ws.id);
      setPublished({ version: r.version });
    } catch (e) {
      // a refused publication brings its issues: show them instead of a bare error
      const issues = e instanceof ApiError ? ((e.body as { error?: { params?: { issues?: Issue[] } } })?.error?.params?.issues) : undefined;
      if (issues) setReport({ issues });
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  const test = async (heroes: Record<string, unknown>[]) => {
    setTestState(null);
    setTestIssues(null);
    try {
      if (ws.dirty && !(await ws.save())) return;
      // the CURRENT DRAFT becomes a hidden test version (never in the catalog), started with the test heroes
      const r = await v2.playthroughs.testFromDraft({ campaign_id: ws.id, heroes, ...(ws.scene ? { scene: ws.scene } : {}) });
      if (r.start && r.start.status !== 'committed') {
        const e = (r.start.error ?? {}) as { code?: string; message?: string; params?: Record<string, string | number> };
        setTestState(new ApiError(422, e.code ?? 'start_rejected', e.message ?? '', e.params ?? {}, false, r.start));
        return;
      }
      navigate(`/game?playthrough=${encodeURIComponent(r.id)}`);
    } catch (e) {
      const issues = e instanceof ApiError ? ((e.body as { error?: { params?: { issues?: Issue[] } } })?.error?.params?.issues) : undefined;
      if (issues?.length) setTestIssues(issues);
      setTestState(e);
    }
  };
  const open = (i: Issue) => {
    const scenes = ws.c.scenes ?? [];
    if (i.ref) {
      const tr = (ws.c.transitions ?? []).find((x) => x.id === i.ref);
      if (tr) return ws.openTab('scenes', tr.from_scene);
      const sc = scenes.find((s) => (s.placements ?? []).some((p) => p.id === i.ref));
      if (sc) return ws.openTab('points', sc.id);
      const sp = scenes.find((s) => (s.narrative ?? []).some((x) => x.id === i.ref));
      if (sp) return ws.openTab('points', sp.id);
      const st = scenes.find((s) => (s.triggers ?? []).some((x) => x.id === i.ref));
      if (st) return ws.openTab('links', st.id);
      if (idx.byId(i.ref)) return navigate(`/workshop/content/${encodeURIComponent(i.ref)}`); // draft is saved before checking
    }
    if (i.scene) ws.openTab('scenes', i.scene);
  };

  return (
    <div className="col">
      <section className="card-section">
        <div className="row">
          <h3 className="grow">{t('campaign.check')}</h3>
          <button className="primary" disabled={busy} onClick={check} data-testid="validate">{t('campaign.run_check')}</button>
        </div>
        <p className="muted">{t('campaign.check_hint')}</p>
        {err !== null && (isMissing(err) ? <NotAvailable error={err} /> : <div className="notice err" role="alert" data-testid="check-error">{describeError(err)}</div>)}
        {report && (
          <>
            <div className="row">
              <span className={`pill ${errors ? 'offline' : 'ok'}`} data-testid="error-count">{t('campaign.errors', { count: errors })}</span>
              <span className={`pill ${warnings ? 'warn' : ''}`}>{t('campaign.warnings', { count: warnings })}</span>
              {stale && <span className="warn-text">{t('campaign.check_stale')}</span>}
            </div>
            <IssueList issues={report.issues} onOpen={open} />
          </>
        )}
      </section>
      <section className="card-section">
        <h3>{t('campaign.publish')}</h3>
        <p className="muted">{t('campaign.publish_hint')}</p>
        <div className="row">
          <button className="primary" disabled={busy || stale || errors > 0} onClick={publish} data-testid="publish"
            title={errors > 0 ? t('campaign.publish_blocked') : stale ? t('campaign.check_first') : ''}>{t('campaign.publish_btn')}</button>
          {errors > 0 && <span className="warn-text">{t('campaign.publish_blocked')}</span>}
          {!errors && warnings > 0 && !stale && <span className="warn-text">{t('campaign.publish_with_warnings')}</span>}
        </div>
        {published && <div className="notice ok" role="status" data-testid="published">{t('campaign.published', { v: published.version })}</div>}
        <LoadState value={versions}>
          {(list) => list.length > 0 ? (
            <ul className="mini-list" data-testid="versions">
              {list.map((v) => <li key={v.version}>v{v.version}{v.created_at ? ` · ${new Date(v.created_at).toLocaleString()}` : ''}</li>)}
            </ul>
          ) : null}
        </LoadState>
      </section>
      <section className="card-section">
        <h3>{t('campaign.test')}</h3>
        <p className="muted">{t('campaign.test_hint')}</p>
        <TestHeroes onLaunch={(h) => void test(h)} />
        {testState !== null && (isMissing(testState) ? <NotAvailable error={testState} /> : <div className="notice err" role="alert" data-testid="test-error">{describeError(testState)}</div>)}
        {testIssues && <IssueList issues={testIssues} onOpen={open} />}
      </section>
    </div>
  );
}

type TestHero = { pick: string; name: string; stats: Record<string, number> };

/** Test heroes from the campaign's party rules: a hero template, or a class with explicit stats (the server validates). */
function TestHeroes({ onLaunch }: { onLaunch: (heroes: Record<string, unknown>[]) => void }) {
  const t = useT();
  const ws = useWorkspace();
  const idx = useLibraryIndex();
  const party = ws.c.party ?? {};
  const options = [
    ...(party.hero_templates ?? []).map((id) => ({ v: `tpl:${id}`, label: t('campaign.test_template', { name: idx.byId(id)?.name ?? id }) })),
    ...(party.allowed_classes ?? []).map((id) => ({ v: `cls:${id}`, label: t('campaign.test_class', { name: idx.byId(id)?.name ?? id }) })),
  ];
  const max = Math.max(1, party.max_heroes ?? 2);
  const [heroes, setHeroes] = useState<TestHero[]>([]);
  const list: TestHero[] = heroes.length ? heroes : options.length ? [{ pick: options[0].v, name: t('campaign.test_hero_name', { n: 1 }), stats: {} }] : [];
  const setAt = (i: number, h: TestHero) => setHeroes(list.map((x, j) => (j === i ? h : x)));
  if (!options.length) return <div className="notice warn" data-testid="test-needs-party">{t('campaign.test_needs_party')}</div>;
  const launch = () => onLaunch(list.map((h, i) => {
    const [k, id] = [h.pick.slice(0, 3), h.pick.slice(4)];
    if (k === 'tpl') return { id: `t${i + 1}`, name: h.name, template_id: id };
    // stats left untouched: the server picks legal ones (class minimums included); typed stats are validated as given
    return Object.keys(h.stats).length
      ? { id: `t${i + 1}`, name: h.name, class_id: id, base_stats: Object.fromEntries(STATS.map((s) => [s, h.stats[s] ?? 0])) }
      : { id: `t${i + 1}`, name: h.name, class_id: id };
  }));
  return (
    <div className="col" data-testid="test-heroes">
      {list.map((h, i) => (
        <div key={i} className="card-section">
          <div className="row wrap">
            <input value={h.name} maxLength={40} aria-label={t('campaign.test_hero_name_label')} onChange={(e) => setAt(i, { ...h, name: e.target.value })} data-testid={`test-hero-name-${i}`} />
            <select value={h.pick} onChange={(e) => setAt(i, { ...h, pick: e.target.value })} aria-label={t('campaign.test_hero_pick')} data-testid={`test-hero-pick-${i}`}>
              {options.map((o) => <option key={o.v} value={o.v}>{o.label}</option>)}
            </select>
            {list.length > 1 && <button className="small" onClick={() => setHeroes(list.filter((_, j) => j !== i))}>{t('common.remove')}</button>}
          </div>
          {h.pick.startsWith('cls:') && (
            <>
              <p className="muted small">{t('campaign.test_stats_hint')}</p>
              <Stats value={h.stats} all min={-3} max={10} onChange={(v) => setAt(i, { ...h, stats: v as Record<string, number> })} />
            </>
          )}
        </div>
      ))}
      <div className="row">
        {list.length < max && <button onClick={() => setHeroes([...list, { pick: options[0].v, name: t('campaign.test_hero_name', { n: list.length + 1 }), stats: {} }])} data-testid="test-hero-add">{t('campaign.test_hero_add')}</button>}
        <span className="grow" />
        <button className="primary" disabled={list.some((h) => !h.name.trim())} onClick={launch} data-testid="test-launch">{t('campaign.test_btn')}</button>
      </div>
    </div>
  );
}
