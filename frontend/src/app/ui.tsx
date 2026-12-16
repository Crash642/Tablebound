/**
 * Shared building blocks of the new desktop shell: data loading with honest error states,
 * the "not available yet" notice for endpoints the backend does not have, toasts.
 */
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { ApiError } from '../api/http';
import { errorText, useT } from '../i18n';

export function describeError(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.missing) return errorText({ code: 'endpoint_missing', params: { path: String(e.params.path ?? '') } });
    if (e.code === 'offline') return errorText({ code: 'offline' });
    return errorText({ code: e.code, message: e.message || undefined, params: e.params });
  }
  return errorText({ code: 'client', message: (e as Error)?.message });
}

export interface Loaded<T> {
  data: T | undefined;
  error: unknown;
  loading: boolean;
  reload: () => void;
}

/** Runs `fn` on mount and whenever `key` changes; stale responses are dropped. */
export function useLoad<T>(fn: (signal: AbortSignal) => Promise<T>, key: string): Loaded<T> {
  const [state, setState] = useState<{ key: string; data?: T; error?: unknown; done: boolean }>({ key, done: false });
  const [tick, setTick] = useState(0);
  const fnRef = useRef(fn);
  useLayoutEffect(() => {
    fnRef.current = fn;
  });
  useEffect(() => {
    const ctl = new AbortController();
    fnRef.current(ctl.signal).then(
      (data) => setState({ key, data, done: true }),
      (error) => {
        if ((error as Error)?.name !== 'AbortError') setState({ key, error, done: true });
      },
    );
    return () => ctl.abort();
  }, [key, tick]);
  const reload = useCallback(() => setTick((x) => x + 1), []);
  const fresh = state.key === key;
  return { data: fresh ? state.data : undefined, error: fresh ? state.error : undefined, loading: !fresh || !state.done, reload };
}

export const isMissing = (e: unknown) => e instanceof ApiError && e.missing;

/** Error/missing/loading wrapper: renders children only with data. */
export function LoadState<T>({ value, children, testId }: { value: Loaded<T>; children: (data: T) => ReactNode; testId?: string }) {
  const t = useT();
  if (value.error) {
    return isMissing(value.error)
      ? <NotAvailable error={value.error} />
      : <div className="notice err" role="alert" data-testid={testId ? `${testId}-error` : undefined}>{describeError(value.error)} <button onClick={value.reload}>{t('common.retry')}</button></div>;
  }
  if (value.data === undefined) return <p className="muted" aria-busy="true">{t('common.loading')}</p>;
  return <>{children(value.data)}</>;
}

/** Honest "this backend build does not have the endpoint yet" state; never a fake result. */
export function NotAvailable({ error, what }: { error?: unknown; what?: string }) {
  const t = useT();
  const path = error instanceof ApiError ? String(error.params.path ?? '') : what ?? '';
  return (
    <div className="notice missing" role="status" data-testid="not-available">
      <strong>{t('common.not_available')}</strong>
      <span className="muted">{t('common.not_available_hint', { path })}</span>
    </div>
  );
}

export interface Toast { kind: 'ok' | 'err'; text: string }

export function useToast(): [Toast | null, (kind: Toast['kind'], text: string) => void, ReactNode] {
  const [toast, setToast] = useState<Toast | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const show = useCallback((kind: Toast['kind'], text: string) => {
    setToast({ kind, text });
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setToast(null), kind === 'err' ? 9000 : 3500);
  }, []);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const node = toast ? <div className={`toast ${toast.kind}`} onClick={() => setToast(null)} role="status" data-testid="toast">{toast.text}</div> : null;
  return [toast, show, node];
}

export function Labeled({ label, hint, children, error, htmlFor }: { label: string; hint?: string; children: ReactNode; error?: string | null; htmlFor?: string }) {
  return (
    <div className={`field${error ? ' has-error' : ''}`}>
      <label className="field-label" htmlFor={htmlFor}>{label}</label>
      <div className="field-control">{children}</div>
      {hint && <div className="field-hint">{hint}</div>}
      {error && <div className="field-error" role="alert">{error}</div>}
    </div>
  );
}
