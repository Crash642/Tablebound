/**
 * `/game` — the play screens (lobby, desktop GM/solo/group views) belong to the play agent.
 * Until they are routed here this page says so plainly instead of pretending to start a game.
 */
import { useT } from '../i18n';
import { useRoute } from './router';
import { Shell } from './Shell';
import { NotAvailable } from './ui';

export function GamePlaceholder() {
  const t = useT();
  const q = useRoute().query;
  return (
    <Shell title={t('game.title')} back="/start">
      <section className="page-narrow">
        <NotAvailable what={`/game?${q.toString()}`} />
        <p className="muted">{t('game.placeholder')}</p>
      </section>
    </Shell>
  );
}
