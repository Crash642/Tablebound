/** B5.2: the teller's words on the table: by themselves, off, or always at one edge; how large they are and how dark the ground
 * behind them is. The same choice in the session menu, in the middle of a phrase too, and in Settings → Game. */
import { useEffect, useRef, useState } from 'react';
import { useT } from '../i18n';
import type { Words } from './Subtitles';
import './tableText.css';

const MODES: readonly Words['mode'][] = ['auto', 'hide', 'top', 'bottom'];
export type TextChoice = Partial<{ projector_text: boolean; projector_text_mode: Words['mode']; projector_text_size: number; projector_text_back: number }>;

export function TableText({ words, onPick, disabled }: { words: Words; onPick: (c: TextChoice) => void; disabled?: boolean }) {
  const t = useT();
  return (
    <div className="table-text" data-testid="table-text" data-mode={words.mode}>
      <div className="table-text-modes" role="radiogroup" aria-label={t('settings.gameplay.projector_text')}>
        {MODES.map((m) => (
          <label key={m}>
            <input type="radio" name="table-text" value={m} checked={m === words.mode} disabled={disabled} data-testid={`table-text-${m}`}
              onChange={() => onPick({ projector_text: m !== 'hide', projector_text_mode: m })} />
            {t(`table_text.${m}`)}
          </label>
        ))}
      </div>
      <Slide id="size" min={70} max={160} step={5} value={Math.round(words.size * 100)} onDone={(v) => onPick({ projector_text_size: v })} off={words.mode === 'hide'} />
      <Slide id="back" min={0} max={100} step={5} value={Math.round(words.back * 100)} onDone={(v) => onPick({ projector_text_back: v })} off={words.mode === 'hide'} />
    </div>
  );
}

/** The table follows while the handle is being drawn, without a request for every step of it. */
function Slide({ id, min, max, step, value, onDone, off }: { id: 'size' | 'back'; min: number; max: number; step: number; value: number; onDone: (v: number) => void; off: boolean }) {
  const t = useT(), [own, setOwn] = useState<number | null>(null), late = useRef<number | undefined>(undefined), now = own ?? value;
  useEffect(() => { setOwn(null); }, [value]);
  useEffect(() => () => window.clearTimeout(late.current), []);
  return (
    <label className="table-text-slide">
      <span>{t(`table_text.${id}`)}</span>
      <input type="range" min={min} max={max} step={step} value={now} disabled={off} data-testid={`table-text-${id}`}
        onChange={(e) => { const v = Number(e.target.value); setOwn(v); window.clearTimeout(late.current); late.current = window.setTimeout(() => onDone(v), 160); }} />
      <output>{now} %</output>
    </label>
  );
}
