/**
 * What a package takes along and what stays at home. The same block is shown before a download — in the campaign's
 * workspace, in the sidebar's «Экспорт данных» and in the map editor — and, from the other side, before an import is
 * confirmed: every file by name, where it is seen, why it is not in the package and what the game will show instead.
 */
import { useState } from 'react';
import { v2, type PackageNote } from '../api/v2';
import { LoadState, useLoad } from '../app/ui';
import { useT } from '../i18n';
import { isUpload, Rights } from './rights';
import { tOr } from './ui';

const SHOWN = 6;

/** The browser's own download of a server file, exactly as a click on a link with `download`. */
export function startDownload(url: string) {
  const a = document.createElement('a');
  a.href = url;
  a.download = '';
  document.body.append(a);
  a.click();
  a.remove();
}

function size(t: ReturnType<typeof useT>, bytes: number): string {
  return bytes < 1024 * 1024 ? t('transfer.kb', { n: Math.max(1, Math.round(bytes / 1024)) }) : t('transfer.mb', { n: (bytes / 1024 / 1024).toFixed(1) });
}

function LeftFile({ note, side, onRights }: { note: PackageNote; side: 'export' | 'import'; onRights?: () => void }) {
  const t = useT();
  const uses = note.used_in ?? [];
  const where = uses.map((u) => t(`transfer.use.${u.use}`, { name: u.name })).join(', ');
  const then = note.ref ? [] : [...new Set(note.code === 'map_missing' ? ['map_missing'] : uses.map((u) => (u.use === 'background' || u.use === 'card' ? u.use : 'other')))];
  return (
    <div className="left-file" data-testid="left-out-file" data-asset={note.asset_id ?? note.map ?? note.ref ?? ''}>
      <span>{[note.file, where].filter(Boolean).join(' · ') || t('transfer.unused')}</span>
      {then.map((k) => <span key={k} className="caption">{t(`transfer.then.${side}.${k}`)}</span>)}
      {side === 'export' && note.code === 'media_license_unknown' && isUpload(note.asset_id) && <Rights id={note.asset_id} onChange={onRights} />}
    </div>
  );
}

/** The files a package does not carry, one entry per reason; an import with nothing missing shows nothing. */
export function LeftOut({ notes, side, onRights }: { notes: PackageNote[]; side: 'export' | 'import'; onRights?: () => void }) {
  const t = useT();
  const [all, setAll] = useState(false);
  if (!notes.length) return side === 'export' ? <span className="caption" data-testid="campaign-export-clean">{t('campaign.export_warn.none')}</span> : null;
  const by = new Map<string, PackageNote[]>();
  for (const n of all ? notes : notes.slice(0, SHOWN)) by.set(n.code, [...(by.get(n.code) ?? []), n]);
  return (
    <div className="notice warn" role="status" data-testid={side === 'export' ? 'campaign-export-warnings' : 'import-left-out'}>
      <b>{t(`transfer.left.${side}`, { n: notes.length })}</b>
      <ul className="left-out">{[...by].map(([code, list]) => (
        <li key={code} data-code={code} data-count={list.length}>
          {tOr(t, `transfer.why.${side}.${code}`, t(`transfer.why.${side}.other`))}
          {list.map((n) => <LeftFile key={n.asset_id ?? n.map ?? n.ref ?? n.code} note={n} side={side} onRights={onRights} />)}
        </li>
      ))}</ul>
      {!all && notes.length > SHOWN && <button type="button" className="small" onClick={() => setAll(true)} data-testid="left-out-all">{t('transfer.show_all', { n: notes.length })}</button>}
    </div>
  );
}

/** `stamp`: changes when the stored document changes, so the answer is always about what will be downloaded. */
export function ExportPreview({ kind, id, stamp = '' }: { kind: 'campaign' | 'map'; id: string; stamp?: string | number }) {
  const t = useT();
  const load = useLoad((s) => (kind === 'campaign' ? v2.campaigns.exportPreview(id, s) : v2.mapExportPreview(id, s)), `${kind}-${id}-${stamp}`);
  return (
    <LoadState value={load} testId="export-preview-load">
      {(p) => (
        <div className="stack" style={{ gap: 8 }} data-testid="export-preview">
          <span className="caption">{t('transfer.goes', { maps: p.maps, defs: p.definitions, media: p.media, size: size(t, p.bytes) })}</span>
          <LeftOut notes={p.warnings} side="export" onRights={load.reload} />
        </div>
      )}
    </LoadState>
  );
}
