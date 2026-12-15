import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { DisplayPage } from './display/DisplayPage';
import { GmPage } from './gm/GmPage';
import './index.css';

function Root() {
  const path = location.pathname.replace(/\/+$/, '');
  if (path === '/display') {
    document.body.classList.add('display-body');
    return <DisplayPage />;
  }
  if (path === '' || path === '/gm') return <GmPage />;
  return (
    <p style={{ padding: 24 }}>
      Неизвестный адрес. Откройте <a href="/gm">/gm</a> или <a href="/display">/display</a>.
    </p>
  );
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
