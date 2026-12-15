import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { DisplayPage } from './display/DisplayPage';
import { GmPage } from './gm/GmPage';
import { HomePage } from './home/HomePage';
import { loadLanguage, useT } from './i18n';
import './index.css';
import { PlayPage } from './play/PlayPage';
import { RemotePage } from './remote/RemotePage';

function Root() {
  const t = useT();
  const path = location.pathname.replace(/\/+$/, '');
  if (path === '/display') {
    document.body.classList.add('display-body');
    return <DisplayPage />;
  }
  if (path === '/gm') return <GmPage />;
  if (path === '/play') return <PlayPage />;
  if (path === '/remote') {
    document.body.classList.add('remote-body');
    return <RemotePage />;
  }
  if (path === '') return <HomePage />;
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
