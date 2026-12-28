import { lazy, StrictMode, Suspense } from 'react';
import { createRoot } from 'react-dom/client';
import './app/app.css';
import { installFullscreenKey } from './app/fullscreen';
import { MainMenu, MenuHost } from './app/MainMenu';
import { useRoute } from './app/router';
import { StartGame } from './app/StartGame';
import { DisplayPage } from './display/DisplayPage';
import { GameRoute } from './game/GameRoute';
import { PhonePage } from './game/PhonePage';
import './game/scene/flag';
import { TablePage } from './game/TablePage';
import { loadLanguage, useT } from './i18n';
import './index.css';
import { SettingsPage } from './settings/SettingsPage';
import { WorkshopPage } from './workshop/WorkshopPage';

/** B4: the panel of the tests, a window of its own; not a part of an ordinary start */
const ScenePanel = lazy(() => import('./game/scene/PanelPage'));

/**
 * Route table. New desktop shell (rules v2): `/` main menu, `/start` launch path, `/game` play
 * screens, `/table/<pid>` table view, `/phone` the mobile client, `/workshop/...`, `/settings`. `/display` is
 * the projector window of the calibration table session (Settings → Projector). The prototype `/gm`, `/play`
 * and `/remote` screens are removed with the G1 engine (ADR-0012).
 */
function Root() {
  const t = useT();
  const { path, parts } = useRoute();
  if (path === '/display') {
    document.body.classList.add('display-body');
    return <DisplayPage />;
  }
  if (path === '/') return <MainMenu />;
  if (path === '/start') return <StartGame />;
  if (path === '/game') return <GameRoute />;
  if (parts[0] === 'table' && parts[1]) return <TablePage pid={parts[1]} />;
  if (path === '/phone' || path === '/play/join') return <PhonePage />;
  if (parts[0] === 'workshop') return <WorkshopPage />;
  if (path === '/settings') return <SettingsPage />;
  if (path === '/b4') return <Suspense fallback={null}><ScenePanel /></Suspense>;
  return (
    <p style={{ padding: 24 }}>
      {t('route.unknown')} <a href="/">{t('route.home')}</a>
    </p>
  );
}

// The computer's language (G0.1). /display does not wait for it: the table shows no text.
void loadLanguage();
installFullscreenKey();

// 0.3.2: the one menu book lives beside the routes, so a step opening or closing never remounts it (MainMenu.tsx)
function App() {
  const { path } = useRoute();
  return (
    <>
      {path !== '/display' && path !== '/b4' && <MenuHost />}
      <Root />
    </>
  );
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
