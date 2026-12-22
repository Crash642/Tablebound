/**
 * D1: every preparation step and the general settings open as a large modal over the main menu (dimmed
 * backdrop, a «back» step and a close cross). Escape closes; Tab stays inside; the focus returns to where it
 * was. The body scrolls inside the dialog and the footer (main action) stays visible on short screens.
 * The dim, the sound of the page and the focus of a flow of several steps are counted in windows.ts.
 */
import { useEffect, useId, useLayoutEffect, useRef, type ReactNode } from 'react';
import { useT } from '../../i18n';
import { leaveFrame, windowMounted, windowUnmounted } from './windows';

export function Modal({ title, onClose, back, crumbs, footer, children, size = 'large', testId }: {
  title: string;
  onClose: () => void;
  back?: { label: string; onClick: () => void; testId?: string };
  crumbs?: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
  size?: 'medium' | 'large' | 'full';
  testId?: string;
}) {
  const t = useT();
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);
  useEffect(() => {
    closeRef.current = onClose;
  });

  useLayoutEffect(() => {
    const el = box.current;
    windowMounted();
    return () => {
      leaveFrame(el);
      windowUnmounted();
    };
  }, []);

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const el = box.current;
    // focus the first field/action of the step, else the dialog itself (never the close cross first)
    const first = el?.querySelector<HTMLElement>('[data-autofocus], input:not([type=hidden]):not([disabled]), select, textarea');
    (first ?? el)?.focus({ preventScroll: true });
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.defaultPrevented) {
        // a nested overlay (enlarged QR) handles its own Escape
        if (document.querySelector('.qr-overlay')) return;
        e.preventDefault();
        closeRef.current();
        return;
      }
      if (e.key !== 'Tab' || !el) return;
      const items = [...el.querySelectorAll<HTMLElement>('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])')]
        .filter((n) => n.offsetParent !== null);
      if (items.length === 0) return;
      const a = items[0], z = items[items.length - 1];
      if (e.shiftKey && document.activeElement === a) {
        e.preventDefault();
        z.focus();
      } else if (!e.shiftKey && document.activeElement === z) {
        e.preventDefault();
        a.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      if (before && document.contains(before)) before.focus({ preventScroll: true });
    };
    // the dialog is one step: focus once per mount
  }, []);

  return (
    <div className="tb-modal-back" data-testid="modal-backdrop">
      <div ref={box} className={`tb-modal tb-modal-${size}`} role="dialog" aria-modal="true" aria-labelledby={`${id}-t`} tabIndex={-1} data-testid={testId ?? 'modal'}>
        <header className="tb-modal-head">
          <h2 id={`${id}-t`} className="tb-modal-title">{title}</h2>
          <button type="button" className="tb-icon-btn" onClick={onClose} aria-label={t('common.close')} data-testid="modal-close">
            <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" /></svg>
          </button>
        </header>
        {(back || crumbs) && (
          <div className="tb-modal-nav">
            {back && (
              <button type="button" className="tb-back" onClick={back.onClick} data-testid={back.testId ?? 'modal-back'}>
                <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M15 5l-7 7 7 7" stroke="currentColor" strokeWidth="2.2" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
                {back.label}
              </button>
            )}
            <span className="grow" />
            {crumbs && <span className="tb-crumbs">{crumbs}</span>}
          </div>
        )}
        <div className="tb-modal-body">{children}</div>
        {footer && <footer className="tb-modal-foot">{footer}</footer>}
      </div>
    </div>
  );
}
