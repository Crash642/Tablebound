/**
 * A phone of the party is gone: the computer names its hero and may play on with it. It is asked first, by name, and the
 * question is about this very moment — a phone that comes back takes the question away (the server judges once more).
 * A quiet player whose phone is connected is never offered here. Leaving somebody out of ONE question is another thing
 * and stays with that question (`GoWithout`).
 */
import { useState } from 'react';
import { describeError } from '../app/ui';
import { useT } from '../i18n';
import { play } from './api';
import { lostPhones } from './heroes';
import { charName } from './panels';
import type { GameView } from './types';
import type { GameHandle } from './useGame';

export function LostPhones({ pid, g, view }: { pid: string; g: GameHandle; view: GameView }) {
  const t = useT();
  const [ask, setAsk] = useState<string | null>(null);
  const [back, setBack] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const lost = lostPhones(g.lobby, view);
  if (ask && !lost.includes(ask)) {          // the phone is back, or the hero is taken: nothing to confirm (a new loss asks anew)
    setBack(view.heroes.some((h) => h.id === ask && h.by_pc) ? null : ask);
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
      {back && <p className="muted" role="status" data-testid="take-over-back">{t('lost.back', { hero: charName(view, back) })}</p>}
      {err && <div className="notice err" role="alert" data-testid="take-over-error">{err}</div>}
    </section>
  );
}
