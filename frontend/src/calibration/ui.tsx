import { useState } from 'react';
import { t } from '../i18n';
import type { CommandResult, SessionState } from '../shared/protocol';

export type Run = (type: string, payload: object, okText?: string) => Promise<CommandResult>;

export interface CalibrationCtx {
  state: SessionState;
  run: Run;
  notify: (kind: 'ok' | 'err', text: string) => void;
}

/** Why a quadrilateral is refused, in the current language. */
export function quadError(code: string): string {
  const key = `calib.quad.${code}`;
  const text = t(key);
  return text === key ? code : text;
}

/** Human message for a rejected command. */
export function errorText(r: CommandResult): string {
  const code = r.error?.code ?? '';
  if (code.startsWith('quad_')) return t('calib.rejected', { reason: quadError(code.slice(5)) });
  if (code === 'invalid_payload') return t('calib.invalid_value', { detail: r.error?.message ?? '' });
  return r.error?.message ?? t('calib.error');
}

export function NumberInput(props: {
  value: number; min: number; max: number; onCommit: (v: number) => void; step?: number; title?: string; testId?: string;
}) {
  const [text, setText] = useState(String(props.value));
  const [shown, setShown] = useState(props.value);
  if (shown !== props.value) {
    setShown(props.value);
    setText(String(props.value));
  }
  const commit = () => {
    const v = Number(text.replace(',', '.'));
    if (Number.isFinite(v) && v >= props.min && v <= props.max) {
      if (v !== props.value) props.onCommit(v);
    } else setText(String(props.value));
  };
  return (
    <input
      className="num"
      inputMode="decimal"
      title={props.title}
      value={text}
      data-testid={props.testId}
      onChange={(e) => setText(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => e.key === 'Enter' && commit()}
    />
  );
}
