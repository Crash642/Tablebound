/**
 * Package import (map / campaign zip from the export button): a dry run first; every conflict is
 * shown with the resolutions the server allows (rename / use existing / take the package's / new id) and nothing is
 * imported until all are resolved — never a silent overwrite, never a partial import.
 * W17: an import never publishes. What it left behind is read back from the store and said in words — a draft that is
 * not in «Новая игра» yet, a new version of a map, nothing new — with the way to the next step.
 */
import { useEffect, useRef, useState } from 'react';
import { ApiError, langHeaders } from '../api/http';
import { V2, v2, type PackageNote, type StoredCampaign, type StoredMap } from '../api/v2';
import { describeError } from '../app/ui';
import { useT } from '../i18n';
import { invalidateLibrary } from './libraryIndex';
import { LeftOut } from './transfer';

interface Conflict { entry: string; code: string; name: string; existing?: { id: string; name?: string }; resolutions: string[] }
interface Summary {
  kind?: string; root_id?: string; name?: string; definitions?: string[]; reused_definitions?: string[]; maps?: string[]; reused_maps?: string[];
  campaign?: string | null; media?: string[]; dry_run?: boolean;
  /** Files the package speaks of but does not carry and this computer does not have (worked out by the server). */
  left_out?: PackageNote[];
}
type Resolution = { action: string; name?: string };
const COPY = ['new_id', 'rename'];

/** The state of what has just been imported, as the store has it now. */
function Outcome({ summary, taken, copied, onOpen }: { summary: Summary; taken: number; copied: boolean; onOpen: (to: string) => void }) {
  const t = useT();
  const [camp, setCamp] = useState<StoredCampaign | null>(null);
  const [own, setOwn] = useState<StoredCampaign | null>(null);         // the campaign that was here before, when this one stands beside it
  const [map, setMap] = useState<StoredMap | null>(null);
  const [unknown, setUnknown] = useState(false);
  const cid = summary.kind === 'campaign' ? summary.campaign : null;
  const mid = summary.kind === 'map' ? summary.root_id : null;
  const before = copied && cid && summary.root_id !== cid ? summary.root_id : null;
  useEffect(() => {
    let live = true;
    const read = <T,>(p: Promise<T>, put: (v: T) => void) => p.then((v) => live && put(v), () => live && setUnknown(true));
    if (cid) void read(v2.campaigns.get(cid), setCamp);
    if (before) v2.campaigns.get(before).then((v) => live && setOwn(v), () => {});
    if (mid) void read(v2.maps.getStored(mid), setMap);
    return () => { live = false; };
  }, [cid, mid, before]);
  const added = (summary.maps ?? []).length > 0;
  return (
    <div className="stack" style={{ gap: 8, marginTop: 8 }} data-testid="import-outcome" data-state={camp ? (camp.latest_version ? 'published' : 'draft') : map ? (added ? 'map' : 'same') : ''}>
      {unknown && <span>{t('ws.import.after.unknown')}</span>}
      {camp && (
        <>
          <b>{camp.latest_version ? t('ws.import.after.published', { name: camp.name, v: camp.latest_version }) : t('ws.import.after.draft', { name: camp.name })}</b>
          {!camp.latest_version && <span>{t('ws.import.after.next')}</span>}
          {own && <span data-testid="import-own">{t(own.latest_version ? 'ws.import.after.own_published' : 'ws.import.after.own_draft', { name: own.name, v: own.latest_version ?? 0 })}</span>}
          <div className="row wrap">
            <button className="primary" onClick={() => onOpen(`/workshop/campaigns/${encodeURIComponent(camp.id)}?tab=check`)} data-testid="import-to-check">{t('ws.import.after.check')}</button>
            <button onClick={() => onOpen(`/workshop/campaigns/${encodeURIComponent(camp.id)}`)} data-testid="import-to-campaign">{t('ws.import.after.open')}</button>
          </div>
        </>
      )}
      {map && (
        <>
          <b>{t(!added ? 'ws.import.after.map_same' : (map.version ?? 1) > 1 ? 'ws.import.after.map_new_version' : 'ws.import.after.map', { name: map.name, v: map.version ?? 1 })}</b>
          <span>{t('ws.import.after.map_next')}</span>
          <div className="row"><button className="primary" onClick={() => onOpen(`/workshop/maps/${encodeURIComponent(map.id)}`)} data-testid="import-to-map">{t('d4.area.open_map')}</button></div>
        </>
      )}
      {taken > 0 && <span className="caption" data-testid="import-taken">{t('ws.import.after.taken', { count: taken })}</span>}
    </div>
  );
}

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

export function ImportPanel({ onDone, onOpen }: { onDone: () => void; onOpen: (to: string) => void }) {
  const t = useT();
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [conflicts, setConflicts] = useState<Conflict[]>([]);
  const [res, setRes] = useState<Record<string, Resolution>>({});
  const [summary, setSummary] = useState<Summary | null>(null);
  const [err, setErr] = useState<{ text: string; then: string } | null>(null);
  const [cancelled, setCancelled] = useState(false);
  const [busy, setBusy] = useState(false);
  const turn = useRef(0);       // the newest question: an answer about a package picked before it is not shown under this one

  const run = async (f: File, dryRun: boolean, resolutions = res) => {
    const mine = ++turn.current;
    setBusy(true);
    setErr(null);
    try {
      const s = await send(f, resolutions, dryRun);
      if (mine === turn.current) {
        setConflicts([]);
        setSummary(s);
      }
      if (!dryRun) {
        invalidateLibrary();
        onDone();
      }
    } catch (e) {
      if (mine !== turn.current) return;
      const c = e instanceof ApiError ? (e.params.conflicts as unknown as Conflict[] | undefined) : undefined;
      if (c && c.length) {
        setConflicts(c);
        setSummary(((e as ApiError).params.summary as unknown as Summary) ?? null);
      } else {
        // a refusal of the server is whole: nothing was written. When the answer never came, only the lists can tell
        const sure = dryRun || (e instanceof ApiError && e.code !== 'offline');
        setErr({ text: describeError(e), then: t(sure ? 'ws.import.nothing' : 'ws.import.maybe') });
      }
    } finally {
      if (mine === turn.current) setBusy(false);
    }
  };
  const resolved = conflicts.every((c) => res[c.entry] && (['use_existing', 'take'].includes(res[c.entry].action) || (res[c.entry].name ?? '').trim()));

  const cancel = () => {
    turn.current++;                          // an answer still on its way is about a package nobody wants any more
    setBusy(false);
    setFile(null);
    setRes({});
    setConflicts([]);
    setSummary(null);
    setErr(null);
    setCancelled(true);
  };
  const reused = (summary?.reused_definitions?.length ?? 0) + (summary?.reused_maps?.length ?? 0);

  return (
    <div className="sub-card" data-testid="import-panel">
      <div className="row">
        <button disabled={busy && !!summary} onClick={() => fileRef.current?.click()} data-testid="import-pick">{t('ws.import.pick')}</button>
        <input ref={fileRef} type="file" accept=".zip,application/zip" hidden onChange={(e) => {
          const f = e.target.files?.[0];
          if (!f) return;
          setFile(f);
          e.target.value = '';                 // the same file, corrected on the disk, may be picked again
          setRes({});
          setConflicts([]);
          setSummary(null);
          setCancelled(false);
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
              {(['use_existing', 'take'] as const).filter((a) => c.resolutions.includes(a)).map((a) => (
                <label key={a} className="toggle"><input type="checkbox" checked={res[c.entry]?.action === a} data-testid={`import-${a}`}
                  onChange={(e) => setRes({ ...res, [c.entry]: { action: e.target.checked ? a : '' } })} /> {t(`ws.import.${a}`)}</label>
              ))}
              {(c.resolutions.includes('rename') || c.resolutions.includes('new_id')) && (
                <input placeholder={t('ws.import.new_name')} value={res[c.entry]?.name ?? ''} data-testid="import-rename"
                  onChange={(e) => setRes({ ...res, [c.entry]: { action: c.resolutions.includes('rename') ? 'rename' : 'new_id', name: e.target.value } })} />
              )}
              {c.resolutions.length === 0 && <span className="warn-text">{t('ws.import.unresolvable')}</span>}
            </div>
          ))}
          <div className="row">
            <button disabled={!file || busy || !resolved} onClick={() => file && run(file, true)} data-testid="import-recheck">{t('ws.import.recheck')}</button>
            <button disabled={busy} onClick={cancel} data-testid="import-cancel">{t('common.cancel')}</button>
          </div>
          <span className="caption">{t('ws.import.nothing')}</span>
        </div>
      )}
      {summary && conflicts.length === 0 && (
        <div className={`notice ${summary.dry_run ? '' : 'ok'}`} data-testid="import-summary">
          <div>{summary.dry_run ? t('ws.import.ready', { name: summary.name ?? '' }) : t('ws.import.done', { name: summary.name ?? '' })}</div>
          <div className="muted">{[
            t('ws.import.counts', { defs: summary.definitions?.length ?? 0, maps: summary.maps?.length ?? 0 }),
            t('ws.import.pictures', { n: summary.media?.length ?? 0 }),
            ...(reused ? [t('ws.import.reused', { n: reused })] : []),
          ].join(', ')}</div>
          <LeftOut notes={summary.left_out ?? []} side="import" />
          {summary.dry_run && (
            <div className="stack" style={{ gap: 8, marginTop: 8 }}>
              <span data-testid="import-before">{t(summary.kind === 'campaign' ? 'ws.import.before.campaign' : 'ws.import.before.map')}</span>
              <div className="row">
                <button className="primary" disabled={busy} onClick={() => file && run(file, false)} data-testid="import-commit">{t('ws.import.commit')}</button>
                <button disabled={busy} onClick={cancel} data-testid="import-cancel">{t('common.cancel')}</button>
              </div>
            </div>
          )}
          {!summary.dry_run && <Outcome summary={summary} taken={Object.entries(res).filter(([k, r]) => k.startsWith('definition:') && r.action === 'take').length}
            copied={COPY.includes(res[`campaign:${summary.root_id}`]?.action ?? '')} onOpen={onOpen} />}
        </div>
      )}
      {cancelled && <div className="notice" role="status" data-testid="import-cancelled">{t('ws.import.cancelled')}</div>}
      {err && <div className="notice err" role="alert" data-testid="import-error">{err.text}<div>{err.then}</div></div>}
    </div>
  );
}
