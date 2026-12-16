/**
 * `/workshop/...` — the Workshop: three sections only (Кампании / Карты и сцены / Игровой контент).
 * No separate media gallery: media ids are picked inside the entity card.
 */
import { linkTo, navigate, useRoute } from '../app/router';
import { Shell } from '../app/Shell';
import { useT } from '../i18n';
import { CampaignsSection } from './campaigns/CampaignsSection';
import { ContentSection } from './content/ContentSection';
import { MapsSection } from './maps/MapsSection';

const SECTIONS = ['campaigns', 'maps', 'content'] as const;
type Section = (typeof SECTIONS)[number];

export function WorkshopPage() {
  const t = useT();
  const route = useRoute();
  const section = route.parts[1] as Section | undefined;
  if (!section || !SECTIONS.includes(section)) {
    queueMicrotask(() => navigate('/workshop/campaigns', true));
    return null;
  }
  const nav = (
    <nav className="tabs" aria-label={t('menu.workshop')}>
      {SECTIONS.map((s) => (
        <a key={s} href={`/workshop/${s}`} onClick={linkTo(`/workshop/${s}`)} className={`button tab${s === section ? ' on' : ''}`}
          aria-current={s === section ? 'page' : undefined} data-testid={`ws-section-${s}`}>{t(`ws.section.${s}`)}</a>
      ))}
    </nav>
  );
  return (
    <Shell title={t('menu.workshop')} back="/" actions={nav} wide={section === 'maps' && !!route.parts[2]}>
      {section === 'campaigns' && <CampaignsSection />}
      {section === 'maps' && <MapsSection />}
      {section === 'content' && <ContentSection />}
    </Shell>
  );
}
