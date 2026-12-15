import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { DisplayPage } from './display/DisplayPage';
import { GmPage } from './gm/GmPage';
import { HomePage } from './home/HomePage';
import './index.css';
import { PlayPage } from './play/PlayPage';
import { RemotePage } from './remote/RemotePage';

function Root() {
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
      Неизвестный адрес. Откройте <a href="/">начальную страницу</a>.
    </p>
  );
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
