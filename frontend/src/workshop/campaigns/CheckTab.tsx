/**
 * «Проверка и публикация»: the mandatory automatic check (ERROR / WARNING / checked items) with
 * click-through to the scene or entity, local publication (disabled while errors exist or the
 * draft changed since the check), optional debug/test launch. Manual playtest is never required.
 */
import { useState } from 'react';
import type { Issue } from '../../api/types';
import { v2, type ValidationReport } from '../../api/v2';
import { ApiError } from '../../api/http';
import { navigate } from '../../app/router';
import { describeError, isMissing, LoadState, NotAvailable, useLoad } from '../../app/ui';
import { useT } from '../../i18n';
import { IssueList } from '../content/DefinitionCard';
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
  const test = async () => {
    setTestState(null);
    try {
      if (ws.dirty && !(await ws.save())) return;
      const latest = Math.max(0, published?.version ?? 0, ...(versions.data ?? []).map((v) => v.version));
      if (!latest) {
        setTestState(new Error(t('campaign.test_needs_publish')));
        return;
      }
      const mode = ws.c.party?.modes?.[0] ?? 'solo';
      const r = await v2.playthroughs.create({ campaign_id: ws.id, version: latest, mode, test: true, setup: ws.scene ? { scene: ws.scene } : {} });
      navigate(`/game?playthrough=${encodeURIComponent(r.id)}&test=1`);
    } catch (e) {
      setTestState(e);
    }
  };
  const open = (i: Issue) => {
    const scenes = ws.c.scenes ?? [];
    if (i.ref) {
      const tr = (ws.c.transitions ?? []).find((x) => x.id === i.ref);
      if (tr) return ws.openTab('scenes', tr.from_scene);
      const sc = scenes.find((s) => (s.placements ?? []).some((p) => p.id === i.ref));
      if (sc) return ws.openTab('events', sc.id);
      const st = scenes.find((s) => (s.triggers ?? []).some((x) => x.id === i.ref) || (s.narrative ?? []).some((x) => x.id === i.ref));
      if (st) return ws.openTab('story', st.id);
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
        <button onClick={test} data-testid="test-launch">{t('campaign.test_btn')}</button>
        {testState !== null && (isMissing(testState) ? <NotAvailable error={testState} /> : <div className="notice err" role="alert">{describeError(testState)}</div>)}
      </section>
    </div>
  );
}
