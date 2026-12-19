/**
 * D20: local-network access for phones, switched from the app (settings and the lobby) — no config files.
 * Shows the real state, the address and port a phone opens, and a short diagnosis from the server
 * (no private address, loopback-only bind, listener not answering, last failure) and — P0-LAN — whether Windows
 * Firewall lets other devices reach this program, with an explicit, narrow «allow» (UAC) when it does not. LAN is off after every restart; turning it off disconnects phones.
 *
 * UXA-14/20: what a player needs stays on top (the switch, a blocking firewall, the invitation passed as children);
 * the addresses, network hints and technical causes (environment variable names) are under «Не подключается?».
 */
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { api } from '../api/http';
import { describeError } from '../app/ui';
import { useT } from '../i18n';

export interface LanStatus {
  enabled: boolean;
  /** GPT-04: phones are being disconnected and the port is not released yet */
  stopping?: boolean;
  port: number;
  addresses: string[];
  urls: string[];
  join_path: string;
  diagnostics: string[];
  checks: { address: string; ok: boolean }[];
  error: string | null;
  /** P7: adapter kind of every address (first = recommended) and the last request another device made */
  interfaces?: { address: string; name: string; kind: string; recommended: boolean }[];
  last_contact?: { from: string; via: string; seconds_ago: number } | null;
  /** P0-LAN: Windows Firewall for this program on the active network (null: not checked, e.g. LAN off) */
  firewall?: { state: 'allowed' | 'blocked' | 'no_rule' | 'off' | 'unknown'; network: string | null } | null;
}

export function LanPanel({ onChange, testPrefix = 'lan', children, helpOpen }: {
  onChange?: (enabled: boolean) => void; testPrefix?: string; children?: ReactNode;
  /** the network settings page shows the details open; the lobby keeps them under «Не подключается?» */
  helpOpen?: boolean;
}) {
  const t = useT();
  const [st, setSt] = useState<LanStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [fwMsg, setFwMsg] = useState<{ result: string } | null>(null);
  const load = useCallback(async () => {
    try { setSt(await api.get<LanStatus>('/api/lan')); } catch (e) { setErr(describeError(e)); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  // P7: while LAN is on, the panel shows whether a device has actually reached this computer (address check
  // independent of the QR): refreshed every few seconds
  useEffect(() => {
    if (!st?.enabled) return;
    const id = window.setInterval(() => { void load(); }, 4000);
    return () => window.clearInterval(id);
  }, [st?.enabled, load]);
  const [stopping, setStopping] = useState(false);
  const toggle = async (on: boolean) => {
    setBusy(true); setErr(null); setStopping(!on);
    try {
      const next = await api.post<LanStatus>('/api/lan', { enabled: on });
      setSt(next);
      onChange?.(next.enabled);
    } catch (e) {
      setErr(describeError(e));
      void load();
    } finally { setBusy(false); setStopping(false); }
  };
  const allowFirewall = async () => {
    setBusy(true); setErr(null); setFwMsg(null);
    try {
      const r = await api.post<{ result: string; lan: LanStatus }>('/api/lan/firewall', {});
      setSt(r.lan);
      setFwMsg({ result: r.result });
    } catch (e) {
      setErr(describeError(e));
    } finally { setBusy(false); }
  };
  const blocked = st?.diagnostics.includes('firewall_blocked') ?? false;
  const diags = (st?.diagnostics ?? []).filter((d) => (d !== 'last_error' || !st?.enabled) && d !== 'firewall_blocked');
  if (!st) return err ? <div className="notice err" role="alert">{err}</div> : null;
  return (
    <div className="card-section lan-panel" data-testid={`${testPrefix}-panel`} data-enabled={st.enabled}>
      <div className="row">
        <span className="grow"><strong>{t('lan.title')}</strong>{' '}
          <span className={`pill ${st.enabled ? 'ok' : ''}`} data-testid={`${testPrefix}-state`}>{stopping || st.stopping ? t('lan.stopping') : st.enabled ? t('lan.on') : t('lan.off')}</span></span>
        <button className={st.enabled ? '' : 'primary'} disabled={busy} onClick={() => void toggle(!st.enabled)} data-testid={`${testPrefix}-toggle`}>
          {st.enabled ? t('lan.turn_off') : t('lan.turn_on')}
        </button>
      </div>
      {!st.enabled && <div className="muted small">{t('lan.off_hint')}</div>}
      {blocked && (
        <div className="notice err lan-fw" role="alert" data-testid={`${testPrefix}-firewall`} data-state={st.firewall?.state}>
          <p>{t('lan.diag.firewall_blocked')}</p>
          <button className="primary" disabled={busy} onClick={() => void allowFirewall()} data-testid={`${testPrefix}-firewall-allow`}>{t('lan.fw.allow')}</button>
          <p className="small">{t('lan.fw.allow_hint')}</p>
        </div>
      )}
      {fwMsg && <div className={`notice small ${fwMsg.result === 'done' ? '' : 'err'}`} role="status" data-testid={`${testPrefix}-firewall-result`} data-result={fwMsg.result}>{t(`lan.fw.result.${fwMsg.result}`)}</div>}
      {diags.map((d) => (
        <div key={d} className="notice small" data-testid={`${testPrefix}-diag-${d}`}>{d === 'last_error' && st.error ? st.error : t(`lan.diag.${d}`)}</div>
      ))}
      {err && <div className="notice err small" role="alert" data-testid={`${testPrefix}-error`}>{err}</div>}
      {children}
      <details className="lan-help" open={helpOpen} data-testid={`${testPrefix}-help`}>
        <summary>{t('lan.help')}</summary>
        {st.enabled && (
          <>
            <div className="muted small">{t('lan.open_on_phone')}</div>
            <ul className="lan-urls" data-testid={`${testPrefix}-urls`}>
              {st.urls.map((u) => {
                const ok = st.checks.find((c) => u.includes(`//${c.address}:`))?.ok;
                const iface = st.interfaces?.find((i) => u.includes(`//${i.address}:`));
                return <li key={u}><code>{u}{st.join_path}</code>{iface && <span className="muted small"> {iface.name ? `${iface.name} · ` : ''}{t(`lobby.address_kind.${iface.kind}`)}</span>}
                  {iface?.recommended && <>{' '}</>}{iface?.recommended && <span className="pill ok">{t('lobby.address_recommended')}</span>}
                  {ok === false && <span className="pill err">{t('lan.not_answering')}</span>}
                  {ok === true && <span className="muted small" data-testid={`${testPrefix}-check-local`}> · {t('lan.check_local')}</span>}</li>;
              })}
            </ul>
            <div className={`small ${st.last_contact ? 'ok-text' : 'muted'}`} data-testid={`${testPrefix}-contact`}>
              {st.last_contact ? t('lan.contact_seen', { from: st.last_contact.from, via: st.last_contact.via, s: st.last_contact.seconds_ago }) : t('lan.contact_none')}
            </div>
            {!blocked && (st.firewall?.state === 'allowed' || st.firewall?.state === 'off') && (
              <div className="small ok-text" data-testid={`${testPrefix}-firewall-ok`}>{t(`lan.fw.state.${st.firewall.state}`)}</div>
            )}
          </>
        )}
        <div className="muted small">{t('lan.hint_same_network')}</div>
        {!st.firewall || st.firewall.state === 'unknown' ? <div className="muted small">{t('lan.hint_firewall', { port: st.port })}</div> : null}
        {st.enabled && <div className="muted small">{t('lan.hint_check_local')}</div>}
        <div className="muted small">{t('lan.hint_more')}</div>
        {diags.includes('loopback_only') && <div className="muted small" data-testid={`${testPrefix}-tech`}>{t('lan.tech.loopback_only')}</div>}
      </details>
    </div>
  );
}
