import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import './app/app.css';
import { GamePlaceholder } from './app/GamePlaceholder';
import { MainMenu } from './app/MainMenu';
import { useRoute } from './app/router';
import { StartGame } from './app/StartGame';
import { DisplayPage } from './display/DisplayPage';
import { GmPage } from './gm/GmPage';
import { loadLanguage, useT } from './i18n';
import './index.css';
import { PlayPage } from './play/PlayPage';
import { RemotePage } from './remote/RemotePage';
import { SettingsPage } from './settings/SettingsPage';
import { WorkshopPage } from './workshop/WorkshopPage';

/**
 * Route table. New desktop shell (rules v2): `/` main menu, `/start` launch path, `/game` play
 * screens, `/workshop/...`, `/settings`. `/display` and `/remote` stay until the play screens
 * replace them; `/gm` and `/play` are the previous prototype screens, kept reachable meanwhile.
 */
function Root() {
  const t = useT();
  const { path, parts } = useRoute();
  if (path === '/display') {
    document.body.classList.add('display-body');
    return <DisplayPage />;
  }
  if (path === '/remote') {
    document.body.classList.add('remote-body');
    return <RemotePage />;
  }
  if (path === '/gm') return <GmPage />;
  if (path === '/play') return <PlayPage />;
  if (path === '/') return <MainMenu />;
  if (path === '/start') return <StartGame />;
  if (path === '/game') return <GamePlaceholder />;
  if (parts[0] === 'workshop') return <WorkshopPage />;
  if (path === '/settings') return <SettingsPage />;
  return (
    <p style={{ padding: 24 }}>
      {t('route.unknown')} <a href="/">{t('route.home')}</a>
    </p>
  );
}

// The computer's language (G0.1). /display and /remote do not wait for it: the table shows no text
// and the phone has no access to the settings.
void loadLanguage();

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
