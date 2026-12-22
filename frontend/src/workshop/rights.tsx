/**
 * The right to pass a picture on. An uploaded image carries no licence, so a package leaves it at home
 * (`media_license_unknown`) until the author says where it comes from: their own work, or somebody else's under an
 * open licence (CC BY needs the author's name). Used wherever a picture is attached — a card, a map's background —
 * and in the export preview. Nothing is assumed, and a licence once given is never taken back silently.
 */
import { useEffect, useState } from 'react';
import { api } from '../api/http';
import { describeError, useLoad } from '../app/ui';
import { useT } from '../i18n';
import { tOr } from './ui';

interface LicenseInfo { id: string; license: string | null; exportable: boolean }

const OPEN = ['cc0-1.0', 'public-domain', 'cc-by-4.0', 'cc-by-sa-4.0'];

/** Only a file uploaded here has a right to confirm: the game's own pictures have readable ids and travel by name. */
export const isUpload = (id?: string | null): id is string => !!id && /^[0-9a-f]{64}$/.test(id);

export function Rights({ id, onChange }: { id: string; onChange?: () => void }) {
  const t = useT();
  const info = useLoad<LicenseInfo>(() => api.get(`/api/v2/assets/${id}/license`), id);
  const [err, setErr] = useState<string | null>(null);
  const [sending, setSending] = useState(false);          // the tick answers the press at once and goes back if the server refuses
  const [open, setOpen] = useState(false);
  const [license, setLicense] = useState(OPEN[0]);
  const [who, setWho] = useState('');
  useEffect(() => setSending(false), [info.data]);
  if (!info.data) return null;
  if (info.data.exportable) {
    const l = info.data.license ?? '';
    return <span className="caption" data-testid="media-license" data-exportable="true">{t('d4.media.exportable', { license: tOr(t, `d4.media.lic.${l}`, l) })}</span>;
  }
  const put = async (body: { license: string; attribution?: string }) => {
    setErr(null);
    setSending(true);
    try {
      await api.put(`/api/v2/assets/${id}/license`, body);
      info.reload();
      onChange?.();
    } catch (x) { setErr(describeError(x)); setSending(false); }
  };
  return (
    <div className="rights" data-testid="media-license" data-exportable="false">
      <label className="row">
        <input type="checkbox" checked={sending} disabled={sending} data-testid="media-own" onChange={(e) => { if (e.target.checked) void put({ license: 'original' }); }} />
        <span>{t('d4.media.own')}</span>
      </label>
      {!open && <button type="button" className="small" onClick={() => setOpen(true)} data-testid="media-open-license">{t('d4.media.open_license')}</button>}
      {open && (
        <div className="row wrap">
          <select aria-label={t('d4.media.license')} value={license} onChange={(e) => setLicense(e.target.value)} data-testid="media-license-pick">
            {OPEN.map((l) => <option key={l} value={l}>{t(`d4.media.lic.${l}`)}</option>)}
          </select>
          <input aria-label={t('d4.media.attribution')} placeholder={t('d4.media.attribution')} value={who} maxLength={300} onChange={(e) => setWho(e.target.value)} data-testid="media-license-who" />
          <button type="button" className="small" disabled={sending || (license.startsWith('cc-by') && !who.trim())} data-testid="media-license-ok"
            onClick={() => void put({ license, attribution: who.trim() })}>{t('d4.media.license_ok')}</button>
        </div>
      )}
      <span className="caption" role={err ? 'alert' : undefined}>{err ?? t('d4.media.own_hint')}</span>
    </div>
  );
}
