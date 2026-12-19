/**
 * Small building blocks of the Workshop screens, shaped exactly like the D4 v3 reference: labelled fields
 * (`.field`), pills, the in-app dialog (never the browser's confirm), the editor top bar with the stable
 * «‹ Назад» on the left and save on the right, empty boxes and a toast.
 */
import { useEffect, useSyncExternalStore, type ReactNode } from 'react';
import { useT } from '../i18n';

export function Field({ label, help, error, full, children, testId }: {
  label: string; help?: ReactNode; error?: string | null; full?: boolean; children: ReactNode; testId?: string;
}) {
  return (
    <label className={`field${full ? ' full' : ''}`} data-testid={testId}>
      <span>{label}</span>
      {children}
      {help && <span className="help">{help}</span>}
      {error && <span className="help bad" role="alert">{error}</span>}
    </label>
  );
}

export function Pill({ tone, children, testId }: { tone?: '' | 'warn' | 'bad' | 'purple'; children: ReactNode; testId?: string }) {
  return <span className={`pill ${tone ?? ''}`} data-testid={testId}>{children}</span>;
}

export function Empty({ children, testId }: { children: ReactNode; testId?: string }) {
  return <div className="empty" data-testid={testId}>{children}</div>;
}

/** The reference's modal window: title, ×, content. Escape and a click on the backdrop close it. */
export function Dialog({ title, onClose, children, testId, wide }: { title: string; onClose: () => void; children: ReactNode; testId?: string; wide?: boolean }) {
  const t = useT();
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [onClose]);
  return (
    <div className="ws-dialog-back" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`ws-dialog${wide ? ' wide' : ''}`} role="dialog" aria-modal="true" aria-label={title} data-testid={testId}>
        <div className="row between">
          <h2>{title}</h2>
          <button className="icon ghost" onClick={onClose} aria-label={t('common.close')} data-testid="dialog-close">×</button>
        </div>
        {children}
      </div>
    </div>
  );
}

/** Editor header: «‹ Назад» (always on the left), title + subtitle, the editor's actions on the right. */
export function EditorTop({ onBack, title, sub, children, backTestId = 'ws-back' }: {
  onBack: () => void; title: ReactNode; sub?: ReactNode; children?: ReactNode; backTestId?: string;
}) {
  const t = useT();
  return (
    <div className="editor-top">
      <button className="ghost" onClick={onBack} data-testid={backTestId}>‹ {t('d4.back')}</button>
      <div className="grow">
        <h1 data-testid="editor-title">{title}</h1>
        {sub && (typeof sub === 'string' ? <p>{sub}</p> : sub)}
      </div>
      {children}
    </div>
  );
}

// ------------------------------------------------------------------ toast
let toast: { text: string; kind: 'ok' | 'err'; id: number } | null = null;
const subs = new Set<() => void>();
let timer: ReturnType<typeof setTimeout> | undefined;

export function showToast(text: string, kind: 'ok' | 'err' = 'ok'): void {
  toast = { text, kind, id: (toast?.id ?? 0) + 1 };
  subs.forEach((f) => f());
  clearTimeout(timer);
  timer = setTimeout(() => { toast = null; subs.forEach((f) => f()); }, kind === 'err' ? 6000 : 3500);
}

export function Toast() {
  const v = useSyncExternalStore((f) => (subs.add(f), () => subs.delete(f)), () => toast);
  if (!v) return null;
  return <div className={`ws-toast ${v.kind}`} role="status" data-testid="ws-toast">{v.text}</div>;
}

/** `t(key)` or a fallback when the catalog has no such key (subtype / setting names that are not fixed). */
export function tOr(t: (k: string) => string, key: string, fallback: string): string {
  const v = t(key);
  return v === key ? fallback : v;
}

export const norm = (s: string) => s.normalize('NFKC').trim().replace(/\s+/g, ' ').toLocaleLowerCase();
