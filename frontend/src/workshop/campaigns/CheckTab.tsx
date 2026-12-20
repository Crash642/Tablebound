/**
 * «Проверка и публикация» (D4 v3): the mandatory automatic check (errors / warnings, each with «Открыть» leading to
 * the tab and scene it is about), the optional debug launch of the CURRENT draft as a hidden test version, local
 * publication behind an in-app confirmation (never the browser's confirm) and the campaign export.
 */
import { useState } from 'react';
import { STATS, type Issue } from '../../api/types';
import { v2, type ValidationReport } from '../../api/v2';
import { ApiError } from '../../api/http';
import { navigate } from '../../app/router';
import { describeError, isMissing, LoadState, NotAvailable, useLoad } from '../../app/ui';
import { useT } from '../../i18n';
import { Stats, useRowKeys } from '../forms/fields';
import { useLibraryIndex } from '../libraryIndex';
import { Dialog, Pill, showToast } from '../ui';
import { useWorkspace, type Tab } from './CampaignWorkspace';
import { SceneChooser } from './parts';

interface ExportWarning { code: string; asset_id?: string | null; map?: string | null }

/** One line per reason: how many and which (an uploaded file's sha is shortened, pack and map ids are readable). */
function groupWarnings(list: ExportWarning[]): [string, string[]][] {
  const by = new Map<string, string[]>();
  for (const w of list) {
    const id = w.asset_id ?? w.map ?? '';
    const ids = by.get(w.code) ?? [];
    ids.push(/^[0-9a-f]{64}$/.test(id) ? `${id.slice(0, 10)}…` : id);
    by.set(w.code, ids);
  }
  return [...by.entries()];
}

/** What the export left out: the server lists it in X-Export-Warnings, which a plain download link never shows. */
async function exportWarnings(url: string): Promise<ExportWarning[] | null> {
  try {
    const r = await fetch(url);
    if (!r.ok) return null;
    const list = JSON.parse(r.headers.get('X-Export-Warnings') || '[]');
    return Array.isArray(list) ? list : null;
  } catch { return null; }
}

/** Where an issue leads: the tab and scene of the thing it names (a transition, a placement, a point, a trigger…). */
export function issueTarget(c: ReturnType<typeof useWorkspace>['c'], i: Issue, isEntity: (id: string) => boolean): { tab: Tab; scene?: string | null; entity?: string } | null {
  const scenes = c.scenes ?? [];
  const ref = i.ref ?? (typeof i.params?.ref === 'string' ? i.params.ref : null);
  if (ref) {
    const tr = (c.transitions ?? []).find((x) => x.id === ref);
    if (tr) return { tab: 'scenes', scene: tr.from_scene };
    const sp = scenes.find((s) => (s.narrative ?? []).some((x) => x.id === ref));
    if (sp) return { tab: 'points', scene: sp.id };
    const pl = scenes.find((s) => (s.placements ?? []).some((p) => p.id === ref));
    if (pl) return { tab: 'links', scene: pl.id };
    const st = scenes.find((s) => (s.triggers ?? []).some((x) => x.id === ref));
    if (st) return { tab: 'links', scene: st.id };
    if ((c.quests ?? []).some((q) => q.quest === ref)) return { tab: 'story' };
    if (scenes.some((s) => s.id === ref)) return { tab: 'scenes', scene: ref };
    if (isEntity(ref)) return { tab: 'links', entity: ref };
  }
  if (i.scene) return { tab: 'scenes', scene: i.scene };
  if (/name|party|premise|setting|duration/.test(i.code)) return { tab: 'params' };
  if (/transition|start|terminal|reach|dead/.test(i.code)) return { tab: 'scenes' };
  return null;
}

export function CheckTab() {
  const t = useT();
  const ws = useWorkspace();
  const idx = useLibraryIndex();
  const [report, setReport] = useState<ValidationReport | null>(null);
  const [checkedAt, setCheckedAt] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [testState, setTestState] = useState<unknown>(null);
  const [testIssues, setTestIssues] = useState<Issue[] | null>(null);
  const [exportWarn, setExportWarn] = useState<ExportWarning[] | null>(null);
  const versions = useLoad((s) => v2.campaigns.versions(ws.id).catch((e) => { if (isMissing(e)) return []; throw e; }).then((x) => (s.aborted ? [] : x)), `versions-${ws.id}-${ws.published ?? 0}`);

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
      setCheckedAt(JSON.stringify(ws.c));
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  const publish = async () => {
    setConfirm(false);
    setBusy(true);
    setErr(null);
    try {
      const r = await v2.campaigns.publish(ws.id);
      ws.setPublished(r.version);
      showToast(t('d4.camp.published_toast', { v: r.version }));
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
      const r = await v2.playthroughs.testFromDraft({ campaign_id: ws.id, heroes, ...(ws.scene ? { scene: ws.scene.id } : {}) });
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
    const to = issueTarget(ws.c, i, (id) => !!idx.byId(id));
    if (!to) return;
    if (to.entity) return navigate(`/workshop/content/${encodeURIComponent(to.entity)}`);   // the draft is saved before checking
    ws.openTab(to.tab, to.scene);
  };

  return (
    <div className="split">
      <div className="card stack" data-testid="check-card">
        <h2>{t('d4.camp.check_title')}</h2>
        <button className="primary" disabled={busy} onClick={check} data-testid="validate">{t('d4.camp.run_check')}</button>
        {err !== null && (isMissing(err) ? <NotAvailable error={err} /> : <div className="notice error" role="alert" data-testid="check-error">{describeError(err)}</div>)}
        {report && (
          <div className={`notice${errors ? ' error' : warnings ? '' : ''}`} data-testid="check-summary">
            <b><span data-testid="error-count">{t('campaign.errors', { count: errors })}</span> · {t('campaign.warnings', { count: warnings })}</b>
            <div>{errors ? t('campaign.publish_blocked') : stale ? t('campaign.check_stale') : t('d4.camp.check_passed')}</div>
          </div>
        )}
        {report && <IssueRows issues={report.issues} onOpen={open} />}
        {!report && <p className="caption">{t('campaign.check_hint')}</p>}
      </div>
      <div className="stack sticky">
        <div className="card stack" data-testid="debug-card">
          <h3>{t('d4.camp.debug_title')}</h3>
          <p className="caption">{t('campaign.test_hint')}</p>
          {(ws.c.scenes ?? []).length > 0 && <SceneChooser testId="debug-scene" />}
          <TestHeroes onLaunch={(h) => void test(h)} />
          {testState !== null && (isMissing(testState) ? <NotAvailable error={testState} /> : <div className="notice error" role="alert" data-testid="test-error">{describeError(testState)}</div>)}
          {testIssues && <IssueRows issues={testIssues} onOpen={open} />}
        </div>
        <div className="card stack" data-testid="publish-card">
          <h3>{t('campaign.publish')}</h3>
          <p>{ws.published ? t('d4.camp.last_snapshot', { v: ws.published }) : t('d4.camp.snapshot_after_check')}</p>
          <button className="primary" disabled={busy || stale || errors > 0} onClick={() => setConfirm(true)} data-testid="publish"
            title={errors > 0 ? t('campaign.publish_blocked') : stale ? t('campaign.check_first') : ''}>{t('d4.camp.publish_btn')}</button>
          {stale && !errors && <span className="caption">{t('campaign.check_first')}</span>}
          {!errors && warnings > 0 && !stale && <span className="caption warn-text">{t('campaign.publish_with_warnings')}</span>}
          {ws.published && <div className="notice" role="status" data-testid="published">{t('campaign.published', { v: ws.published })}</div>}
          <a className="button btnlink" href={v2.campaigns.exportUrl(ws.id)} download data-testid="campaign-export"
            onClick={() => void exportWarnings(v2.campaigns.exportUrl(ws.id)).then(setExportWarn)}>{t('campaign.export')}</a>
          {exportWarn && exportWarn.length > 0 && (
            <div className="notice warn" role="status" data-testid="campaign-export-warnings">
              <b>{t('campaign.export_warn.title')}</b>
              <ul>{groupWarnings(exportWarn).map(([code, ids]) => (
                <li key={code} data-code={code} data-count={ids.length}>
                  {t(`campaign.export_warn.${code}`, { n: ids.length })} <span className="caption">{ids.join(', ')}</span>
                </li>
              ))}</ul>
            </div>
          )}
          {exportWarn && exportWarn.length === 0 && <span className="caption" data-testid="campaign-export-clean">{t('campaign.export_warn.none')}</span>}
          <LoadState value={versions}>
            {(list) => list.length > 0 ? (
              <div className="mini-list" data-testid="versions">
                {list.map((v) => <span key={v.version} className="caption">v{v.version}{v.created_at ? ` · ${new Date(v.created_at).toLocaleString()}` : ''}</span>)}
              </div>
            ) : null}
          </LoadState>
        </div>
      </div>
      {confirm && (
        <Dialog title={t('d4.camp.publish_confirm_title')} onClose={() => setConfirm(false)} testId="publish-confirm">
          <div className="stack">
            <p>{t('d4.camp.publish_confirm_text', { name: ws.c.name, v: (ws.published ?? 0) + 1 })}</p>
            {warnings > 0 && <div className="notice warning">{t('campaign.publish_with_warnings')}</div>}
            <div className="row" style={{ justifyContent: 'flex-end' }}>
              <button onClick={() => setConfirm(false)} data-testid="publish-cancel">{t('common.cancel')}</button>
              <button className="primary" onClick={() => void publish()} data-testid="publish-confirm-ok" autoFocus>{t('d4.camp.publish_btn')}</button>
            </div>
          </div>
        </Dialog>
      )}
    </div>
  );
}

function IssueRows({ issues, onOpen }: { issues: Issue[]; onOpen: (i: Issue) => void }) {
  const t = useT();
  const ws = useWorkspace();
  const idx = useLibraryIndex();
  const shown = issues.filter((i) => i.level !== 'ok');
  if (!shown.length) return null;
  return (
    <div className="stack" style={{ gap: 8 }} data-testid="issues">
      {shown.map((i, k) => {
        const to = issueTarget(ws.c, i, (id) => !!idx.byId(id));
        const sc = to?.scene ? (ws.c.scenes ?? []).find((s) => s.id === to.scene)?.name : null;
        return (
          <div key={k} className="list-row" data-testid="issue" data-level={i.level}>
            <Pill tone={i.level === 'error' ? 'bad' : 'warn'}>{t(i.level === 'error' ? 'd4.camp.level.error' : 'd4.camp.level.warning')}</Pill>
            <div className="grow">
              <div>{i.text || i.message}</div>
              {(sc || to) && <div className="caption">{to ? t(`d4.camp.tab.${to.tab}`) : ''}{sc ? ` · ${sc}` : ''}</div>}
            </div>
            <button className="small" disabled={!to} onClick={() => onOpen(i)} data-testid="issue-open">{t('d4.camp.open')}</button>
          </div>
        );
      })}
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
  const rk = useRowKeys();
  const keys = rk.keys('heroes', list.length);
  if (!options.length) return <div className="notice warning" data-testid="test-needs-party">{t('campaign.test_needs_party')}</div>;
  const launch = () => onLaunch(list.map((h, i) => {
    const [k, id] = [h.pick.slice(0, 3), h.pick.slice(4)];
    if (k === 'tpl') return { id: `t${i + 1}`, name: h.name, template_id: id };
    // stats left untouched: the server picks legal ones (class minimums included); typed stats are validated as given
    return Object.keys(h.stats).length
      ? { id: `t${i + 1}`, name: h.name, class_id: id, base_stats: Object.fromEntries(STATS.map((s) => [s, h.stats[s] ?? 0])) }
      : { id: `t${i + 1}`, name: h.name, class_id: id };
  }));
  return (
    <>
      <details className="stack" data-testid="test-heroes">
        <summary className="caption">{t('d4.camp.test_heroes', { names: list.map((h) => h.name).join(', ') })}</summary>
        <div className="stack" style={{ marginTop: 8 }}>
          {list.map((h, i) => (
            <div key={keys[i]} className="stack" style={{ gap: 6 }}>
              <input value={h.name} maxLength={40} aria-label={t('campaign.test_hero_name_label')} onChange={(e) => setAt(i, { ...h, name: e.target.value })} data-testid={`test-hero-name-${i}`} />
              <select value={h.pick} onChange={(e) => setAt(i, { ...h, pick: e.target.value })} aria-label={t('campaign.test_hero_pick')} data-testid={`test-hero-pick-${i}`}>
                {options.map((o) => <option key={o.v} value={o.v}>{o.label}</option>)}
              </select>
              {list.length > 1 && <button className="small" onClick={() => { rk.drop('heroes', i); setHeroes(list.filter((_, j) => j !== i)); }}>{t('common.remove')}</button>}
              {h.pick.startsWith('cls:') && (
                <details>
                  <summary className="caption">{t('campaign.test_stats_hint')}</summary>
                  <Stats value={h.stats} all min={-3} max={10} onChange={(v) => setAt(i, { ...h, stats: v as Record<string, number> })} />
                </details>
              )}
            </div>
          ))}
          {list.length < max && <button className="small" onClick={() => setHeroes([...list, { pick: options[0].v, name: t('campaign.test_hero_name', { n: list.length + 1 }), stats: {} }])} data-testid="test-hero-add">+ {t('campaign.test_hero_add')}</button>}
        </div>
      </details>
      <button disabled={list.some((h) => !h.name.trim())} onClick={launch} data-testid="test-launch">{t('d4.camp.debug_run')}</button>
    </>
  );
}
