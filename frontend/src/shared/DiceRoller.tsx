/**
 * Dice controls shared by the GM PC and the phone remote. Values ALWAYS come from the
 * server (digital roll) or are typed in from physical dice (manual entry, validated).
 */
import { useState } from 'react';
import { DICE_SIDES, rollNotation, type CommandResult, type RollResult } from './protocol';

type Send = (type: string, payload: object) => Promise<CommandResult>;

export function DiceRoller(props: { send: Send; onError: (text: string) => void; compact?: boolean }) {
  const [sides, setSides] = useState(20);
  const [count, setCount] = useState(1);
  const [modifier, setModifier] = useState(0);
  const [label, setLabel] = useState('');
  const [secret, setSecret] = useState(false);
  const [manual, setManual] = useState(false);
  const [values, setValues] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    const base = { sides, count, modifier, label: label.trim(), visibility: secret ? 'secret' : 'public' };
    let r: CommandResult;
    if (manual) {
      const vals = values.split(/[\s,;]+/).filter(Boolean).map(Number);
      r = await props.send('dice.record_manual', { ...base, count: vals.length || count, values: vals });
    } else r = await props.send('dice.roll', base);
    setBusy(false);
    if (r.status !== 'committed') props.onError(manual ? `Проверьте значения: нужно ${count} чисел от 1 до ${sides}` : (r.error?.message ?? 'Бросок не выполнен'));
    else if (manual) setValues('');
  };

  return (
    <div className={`dice-roller ${props.compact ? 'compact' : ''}`}>
      <div className="dice-buttons">
        {DICE_SIDES.map((s) => (
          <button key={s} className={sides === s ? 'on' : ''} onClick={() => setSides(s)} data-testid={`die-d${s}`}>d{s}</button>
        ))}
      </div>
      <div className="row">
        Кубиков:
        <button onClick={() => setCount(Math.max(1, count - 1))} aria-label="меньше">−</button>
        <strong data-testid="dice-count">{count}</strong>
        <button onClick={() => setCount(Math.min(20, count + 1))} aria-label="больше">+</button>
        Модификатор:
        <button onClick={() => setModifier(Math.max(-100, modifier - 1))} aria-label="модификатор меньше">−</button>
        <strong>{modifier > 0 ? `+${modifier}` : modifier}</strong>
        <button onClick={() => setModifier(Math.min(100, modifier + 1))} aria-label="модификатор больше">+</button>
      </div>
      <div className="row">
        <input value={label} maxLength={60} placeholder="Подпись (например, «Атака»)" onChange={(e) => setLabel(e.target.value)} />
      </div>
      <div className="row">
        <label><input type="checkbox" checked={secret} onChange={(e) => setSecret(e.target.checked)} data-testid="dice-secret" />Тайный бросок (не на столе)</label>
        <label><input type="checkbox" checked={manual} onChange={(e) => setManual(e.target.checked)} data-testid="dice-manual" />Ввести с настоящих кубиков</label>
      </div>
      {manual && (
        <div className="row">
          <input value={values} inputMode="numeric" placeholder={`например: ${Array.from({ length: count }, (_, i) => Math.min(sides, i + 3)).join(' ')}`}
            onChange={(e) => setValues(e.target.value)} data-testid="dice-values" />
        </div>
      )}
      <button className="primary big" disabled={busy} onClick={submit} data-testid="dice-roll">
        {manual ? 'Записать результат' : `Бросить ${rollNotation({ count, sides, modifier })}`}
      </button>
    </div>
  );
}

export function RollLine({ r, highlight }: { r: RollResult; highlight?: boolean }) {
  return (
    <div className={`roll-line ${highlight ? 'fresh' : ''}`} data-testid="roll-line">
      <span className="roll-total">{r.total}</span>
      <span className="grow">
        {r.label && <strong>{r.label}: </strong>}
        {rollNotation(r)} [{r.values.join(', ')}]
      </span>
      {r.visibility === 'secret' && <span className="pill warn">тайно</span>}
      {r.source === 'manual' && <span className="pill">вручную</span>}
      <span className="muted">{r.initiator.startsWith('remote') ? 'телефон' : 'ПК'}</span>
    </div>
  );
}
