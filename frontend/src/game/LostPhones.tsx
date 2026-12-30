/**
 * A phone of the party is gone: the computer names its hero and may play on with it. It is asked first, by name, and the
 * question is about this very moment — a phone that comes back takes the question away (the server judges once more).
 * A quiet player whose phone is connected is never offered here. Leaving somebody out of ONE question is another thing
 * and stays with that question (`GoWithout`).
 */
import { useEffect, useState } from 'react';
import { api } from '../api/http';
import { describeError } from '../app/ui';
import { useT } from '../i18n';
import { play } from './api';
import { lostPhones, phoneIsBack } from './heroes';
import { charName } from './panels';
import type { GameView } from './types';
import type { GameHandle } from './useGame';

/** The network is off after every start of the program, and then no phone can come back by itself: said beside the lost ones, with the
 * switch. Nothing is shown while it is on, and on a device that may not ask (a remote master). */
function LanOff() {
  const t = useT();
  const [off, setOff] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    const ask = () => api.get<{ enabled: boolean }>('/api/lan').then((s) => { if (live) setOff(!s.enabled); }, () => { if (live) setOff(false); });
    void ask();
    const id = window.setInterval(() => void ask(), 4000);
    return () => { live = false; window.clearInterval(id); };
  }, []);
  if (!off) return null;
  const on = async () => {
    setBusy(true);
    setErr(null);
    try { setOff(!(await api.post<{ enabled: boolean }>('/api/lan', { enabled: true })).enabled); } catch (e) { setErr(describeError(e)); } finally { setBusy(false); }
  };
  return (
    <div className="row party-lost" data-testid="lost-lan">
      <span className="grow">{t('lost.lan_off')}{err && <span className="danger-text small"> {err}</span>}</span>
      <button className="primary" disabled={busy} onClick={() => void on()} data-testid="lost-lan-on">{t('lan.turn_on')}</button>
    </div>
  );
}

export function LostPhones({ pid, g, view }: { pid: string; g: GameHandle; view: GameView }) {
  const t = useT();
  const [ask, setAsk] = useState<string | null>(null);
  const [back, setBack] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const lost = lostPhones(g.lobby, view);
  if (ask && !lost.includes(ask)) {          // the phone is back, or the hero is taken: nothing to confirm (a new loss asks anew)
    setBack(phoneIsBack(g.lobby, ask) ? ask : null);
    setAsk(null);
  }
  if (back && lost.includes(back)) setBack(null);
  const sure = ask && lost.includes(ask) ? ask : null;
  const take = async (hero: string) => {
    setBusy(true);
    setErr(null);
    try {
      await play.takeOver(pid, hero);
      await g.refresh();
    } catch (e) {
      setErr(describeError(e));
      await g.refreshLobby();
    } finally {
      setBusy(false);
      setAsk(null);
    }
  };
  if (!lost.length && !err && !back) return null;
  return (
    <section className="lost-phones" data-testid="lost-phones" aria-label={t('lost.title')}>
      {sure ? (
        <div className="party-without" role="alertdialog" aria-label={t('lost.take', { hero: charName(view, sure) })} data-testid="take-over-ask">
          <p>{t('lost.ask', { hero: charName(view, sure) })}</p>
          <p className="muted small">{t('lost.what')}</p>
          <div className="row">
            <button disabled={busy} onClick={() => void take(sure)} data-testid="take-over-yes">{t('lost.yes', { hero: charName(view, sure) })}</button>
            <button className="primary" disabled={busy} onClick={() => setAsk(null)} data-testid="take-over-no">{t('lost.no')}</button>
          </div>
        </div>
      ) : lost.map((h) => (
        <div key={h} className="row party-lost" data-testid={`lost-phone-${h}`}>
          <span className="grow">{t('play.party.lost', { hero: charName(view, h) })}</span>
          <button disabled={busy} onClick={() => setAsk(h)} data-testid={`take-over-${h}`}>{t('lost.take', { hero: charName(view, h) })}</button>
        </div>
      ))}
      {lost.length > 0 && !sure && <LanOff />}
      {back && <p className="muted" role="status" data-testid="take-over-back">{t('lost.back', { hero: charName(view, back) })}</p>}
      {err && <div className="notice err" role="alert" data-testid="take-over-error">{err}</div>}
    </section>
  );
}
