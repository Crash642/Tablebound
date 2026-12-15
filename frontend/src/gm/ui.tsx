import { useState } from 'react';
import type { CommandResult, SessionState } from '../shared/protocol';

export type Run = (type: string, payload: object, okText?: string) => Promise<CommandResult>;

export interface GmCtx {
  state: SessionState;
  sessionId: string;
  run: Run;
  notify: (kind: 'ok' | 'err', text: string) => void;
}

export const QUAD_ERRORS: Record<string, string> = {
  self_intersecting: 'углы перекрещены (переставлены точки)',
  wrong_order: 'неверный порядок: нужно ЛВ → ПВ → ПН → ЛН по часовой',
  not_convex: '4-угольник невыпуклый',
  degenerate: 'вырожденный 4-угольник',
  out_of_range: 'координата вне допустимого диапазона',
  non_finite: 'нечисловое значение',
  not_four_points: 'нужно ровно 4 точки',
  singular: 'матрица необратима',
};

/** Human message for a rejected command (server messages are already Russian). */
export function errorText(r: CommandResult): string {
  const code = r.error?.code ?? '';
  if (code.startsWith('quad_')) {
    return `Калибровка отклонена: ${QUAD_ERRORS[code.slice(5)] ?? code}. Сохранённый профиль не изменён.`;
  }
  if (code === 'invalid_payload') return `Недопустимое значение (${r.error?.message})`;
  return r.error?.message ?? 'Ошибка';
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

export function TextInput(props: { value: string; onCommit: (v: string) => void; placeholder?: string; maxLength?: number; testId?: string }) {
  const [text, setText] = useState(props.value);
  const [shown, setShown] = useState(props.value);
  if (shown !== props.value) {
    setShown(props.value);
    setText(props.value);
  }
  const commit = () => {
    const v = text.trim();
    if (v && v !== props.value) props.onCommit(v);
    else setText(props.value);
  };
  return (
    <input
      value={text}
      placeholder={props.placeholder}
      maxLength={props.maxLength ?? 80}
      data-testid={props.testId}
      onChange={(e) => setText(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => e.key === 'Enter' && commit()}
    />
  );
}
