/**
 * Package import (map / campaign zip from the export button): a dry run first; every conflict is
 * shown with the resolutions the server allows (rename / use existing / new id) and nothing is
 * imported until all are resolved — never a silent overwrite, never a partial import.
 */
import { useRef, useState } from 'react';
import { ApiError, langHeaders } from '../api/http';
import { V2, type PackageNote } from '../api/v2';
import { describeError } from '../app/ui';
import { useT } from '../i18n';
import { invalidateLibrary } from './libraryIndex';
import { LeftOut } from './transfer';

interface Conflict { entry: string; code: string; name: string; existing?: { id: string; name?: string }; resolutions: string[] }
interface Summary {
  kind?: string; name?: string; definitions?: string[]; reused_definitions?: string[]; maps?: string[]; reused_maps?: string[];
  campaign?: string | null; media?: string[]; dry_run?: boolean;
  /** Files the package speaks of but does not carry and this computer does not have (worked out by the server). */
  left_out?: PackageNote[];
}
type Resolution = { action: string; name?: string };

async function send(file: File, resolutions: Record<string, Resolution>, dryRun: boolean): Promise<Summary> {
  const fd = new FormData();
  fd.append('file', file);
  fd.append('resolutions', JSON.stringify(resolutions));
  fd.append('dry_run', dryRun ? 'true' : 'false');
  const r = await fetch(`${V2}/import`, { method: 'POST', body: fd, headers: langHeaders() });
  const body = await r.json().catch(() => null);
  if (!r.ok) {
    const e = body?.error ?? {};
    throw new ApiError(r.status, e.code ?? `http_${r.status}`, e.message ?? '', e.params ?? {}, r.status === 404 || r.status === 405, body);
  }
  return body as Summary;
}

export function ImportPanel({ onDone }: { onDone: () => void }) {
  const t = useT();
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [conflicts, setConflicts] = useState<Conflict[]>([]);
  const [res, setRes] = useState<Record<string, Resolution>>({});
  const [summary, setSummary] = useState<Summary | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const run = async (f: File, dryRun: boolean, resolutions = res) => {
    setBusy(true);
    setErr(null);
    try {
      const s = await send(f, resolutions, dryRun);
      setConflicts([]);
      setSummary(s);
      if (!dryRun) {
        invalidateLibrary();
        onDone();
      }
    } catch (e) {
      const c = e instanceof ApiError ? (e.params.conflicts as unknown as Conflict[] | undefined) : undefined;
      if (c && c.length) {
        setConflicts(c);
        setSummary(((e as ApiError).params.summary as unknown as Summary) ?? null);
      } else setErr(describeError(e));
    } finally {
      setBusy(false);
    }
  };
  const resolved = conflicts.every((c) => res[c.entry] && (res[c.entry].action === 'use_existing' || (res[c.entry].name ?? '').trim()));

  const reused = (summary?.reused_definitions?.length ?? 0) + (summary?.reused_maps?.length ?? 0);

  return (
    <div className="sub-card" data-testid="import-panel">
      <div className="row">
        <button onClick={() => fileRef.current?.click()} data-testid="import-pick">{t('ws.import.pick')}</button>
        <input ref={fileRef} type="file" accept=".zip,application/zip" hidden onChange={(e) => {
          const f = e.target.files?.[0];
          if (!f) return;
          setFile(f);
          setRes({});
          setSummary(null);
          void run(f, true, {});
        }} data-testid="import-file" />
        {file && <span className="muted">{file.name}</span>}
      </div>
      {conflicts.length > 0 && (
        <div className="col" data-testid="import-conflicts">
          <strong>{t('ws.import.conflicts', { count: conflicts.length })}</strong>
          {conflicts.map((c) => (
            <div key={c.entry} className="row">
              <span>{c.name}</span>
              <span className="muted">{c.entry} · {t(`ws.import.code.${c.code}`)}</span>
              {c.resolutions.includes('use_existing') && (
                <label className="toggle"><input type="checkbox" checked={res[c.entry]?.action === 'use_existing'}
                  onChange={(e) => setRes({ ...res, [c.entry]: e.target.checked ? { action: 'use_existing' } : { action: '' } })} /> {t('ws.import.use_existing')}</label>
              )}
              {(c.resolutions.includes('rename') || c.resolutions.includes('new_id')) && (
                <input placeholder={t('ws.import.new_name')} value={res[c.entry]?.name ?? ''} data-testid="import-rename"
                  onChange={(e) => setRes({ ...res, [c.entry]: { action: c.resolutions.includes('rename') ? 'rename' : 'new_id', name: e.target.value } })} />
              )}
              {c.resolutions.length === 0 && <span className="warn-text">{t('ws.import.unresolvable')}</span>}
            </div>
          ))}
          <button disabled={!file || busy || !resolved} onClick={() => file && run(file, true)}>{t('ws.import.recheck')}</button>
        </div>
      )}
      {summary && conflicts.length === 0 && (
        <div className={`notice ${summary.dry_run ? '' : 'ok'}`} data-testid="import-summary">
          <span>{summary.dry_run ? t('ws.import.ready', { name: summary.name ?? '' }) : t('ws.import.done', { name: summary.name ?? '' })}</span>
          <span className="muted">{[
            t('ws.import.counts', { defs: summary.definitions?.length ?? 0, maps: summary.maps?.length ?? 0 }),
            t('ws.import.pictures', { n: summary.media?.length ?? 0 }),
            ...(reused ? [t('ws.import.reused', { n: reused })] : []),
          ].join(', ')}</span>
          <LeftOut notes={summary.left_out ?? []} side="import" />
          {summary.dry_run && <button className="primary" disabled={busy} onClick={() => file && run(file, false)} data-testid="import-commit">{t('ws.import.commit')}</button>}
        </div>
      )}
      {err && <div className="notice err" role="alert">{err}</div>}
    </div>
  );
}
