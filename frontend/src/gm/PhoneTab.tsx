/**
 * GM remote on a phone: LAN access is OFF by default and enabled here explicitly.
 * Pairing = one-time QR code (10 min); each phone gets its own revocable token.
 */
import { useCallback, useEffect, useState } from 'react';
import type { GmCtx } from './ui';

interface Lan { enabled: boolean; port: number; urls: string[] }
interface Invite { urls: string[]; qr_svg: string | null; expires_at: string }
interface Device { id: string; name: string; created_at: string; last_seen_at: string | null; revoked: boolean }

export function PhoneTab({ ctx }: { ctx: GmCtx }) {
  const { notify } = ctx;
  const [lan, setLan] = useState<Lan | null>(null);
  const [invite, setInvite] = useState<Invite | null>(null);
  const [devices, setDevices] = useState<Device[]>([]);
  const [busy, setBusy] = useState(false);

  const loadDevices = useCallback(() => fetch('/api/remote/devices').then((r) => r.json()).then((b) => setDevices(b.devices), () => {}), []);
  useEffect(() => {
    fetch('/api/lan').then((r) => r.json()).then(setLan, () => {});
    loadDevices();
  }, [loadDevices]);
  useEffect(() => {
    if (!invite) return;
    const t = window.setInterval(loadDevices, 3000); // show the phone as soon as it pairs
    return () => window.clearInterval(t);
  }, [invite, loadDevices]);

  const toggle = async (enabled: boolean) => {
    setBusy(true);
    const r = await fetch('/api/lan', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled }) });
    const b = await r.json();
    setBusy(false);
    if (!r.ok) notify('err', `Не удалось включить доступ: ${b.error?.message ?? r.status}. Возможно, порт занят или его блокирует брандмауэр.`);
    else setLan(b);
    if (!enabled) setInvite(null);
  };

  const makeInvite = async () => {
    const r = await fetch('/api/remote/invitations', { method: 'POST' });
    const b = await r.json();
    if (!r.ok) notify('err', b.error?.message ?? 'Ошибка');
    else setInvite(b);
  };

  const revoke = async (d: Device) => {
    if (!window.confirm(`Отключить «${d.name}»? Телефону понадобится новый QR-код.`)) return;
    await fetch(`/api/remote/devices/${d.id}`, { method: 'DELETE' });
    loadDevices();
  };

  return (
    <div className="tab-page phone-tab">
      <section>
        <h3>Пульт на телефоне</h3>
        <p className="hint">
          Телефон должен быть в той же сети Wi‑Fi, что и этот компьютер. Через пульт можно затемнять стол, переключать этапы,
          запускать события и бросать кубики. Карта и скрытые детали на телефон не передаются.
        </p>
        <label className="row">
          <input type="checkbox" disabled={!lan || busy} checked={!!lan?.enabled} onChange={(e) => toggle(e.target.checked)} data-testid="lan-toggle" />
          Разрешить подключение по локальной сети
        </label>
        {lan?.enabled && (
          <>
            <p className="hint">Адрес: {lan.urls.join(', ') || 'не удалось определить IP-адрес этого компьютера'}</p>
            <p className="hint">Если Windows спросит про брандмауэр — разрешите доступ для частных сетей.</p>
            <button className="primary" onClick={makeInvite} data-testid="invite">Показать QR-код для телефона</button>
          </>
        )}
        {invite && (
          <div className="invite">
            {invite.qr_svg && <div className="qr" dangerouslySetInnerHTML={{ __html: invite.qr_svg }} />}
            <p>Наведите камеру телефона на код. Код одноразовый и действует 10 минут.</p>
            {invite.urls.map((u) => <code key={u} className="invite-url" data-testid="invite-url">{u}</code>)}
          </div>
        )}
      </section>
      <section>
        <h3>Подключённые телефоны</h3>
        {devices.length === 0 && <p className="hint">Пока ни одного.</p>}
        {devices.map((d) => (
          <div key={d.id} className="row">
            <span className="grow">{d.name}</span>
            <span className="muted">{d.last_seen_at ? `был: ${new Date(d.last_seen_at).toLocaleString()}` : 'не заходил'}</span>
            {d.revoked ? <span className="pill">отключён</span> : <button className="danger" onClick={() => revoke(d)} data-testid={`revoke-${d.name}`}>Отключить</button>}
          </div>
        ))}
      </section>
    </div>
  );
}
