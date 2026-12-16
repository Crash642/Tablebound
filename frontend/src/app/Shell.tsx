/**
 * Frame of the desktop screens: a slim bar with the way back and the screen title; the page
 * scrolls inside so long forms stay keyboard/scroll friendly on a laptop.
 */
import type { ReactNode } from 'react';
import { useT } from '../i18n';
import { linkTo } from './router';

export function Shell({ title, back, actions, children, wide }: { title: string; back?: string; actions?: ReactNode; children: ReactNode; wide?: boolean }) {
  const t = useT();
  return (
    <div className="shell">
      <header className="shell-bar">
        <a className="shell-home" href="/" onClick={linkTo('/')} title={t('menu.to_menu')}>{t('app.name')}</a>
        {back && back !== '/' && <a className="button" href={back} onClick={linkTo(back)} data-testid="shell-back">{t('common.back')}</a>}
        <h1 className="shell-title">{title}</h1>
        <span className="grow" />
        {actions}
      </header>
      <div className={`shell-body${wide ? ' wide' : ''}`}>{children}</div>
    </div>
  );
}
