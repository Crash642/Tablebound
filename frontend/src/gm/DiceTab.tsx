import { useCallback, useEffect, useState } from 'react';
import { DiceRoller, RollLine } from '../shared/DiceRoller';
import type { RollResult } from '../shared/protocol';
import { NumberInput, type GmCtx } from './ui';

export function DiceTab({ ctx, lastRollId }: { ctx: GmCtx; lastRollId: string | null }) {
  const { state, run, sessionId, notify } = ctx;
  const [history, setHistory] = useState<RollResult[]>([]);
  const load = useCallback(
    () => fetch(`/api/sessions/${sessionId}/dice?limit=50`).then((r) => r.json()).then((b) => setHistory(b.rolls), () => {}),
    [sessionId],
  );
  useEffect(() => {
    load();
  }, [load, lastRollId]);

  return (
    <div className="tab-page dice-tab">
      <section>
        <h3>Бросок</h3>
        <DiceRoller send={(t, p) => run(t, p)} onError={(t) => notify('err', t)} />
        <p className="hint">
          Результат определяет сервер; анимация на столе лишь показывает его. Тайные броски видны только здесь и на телефоне
          ведущего. Во время blackout кубики на стол не выводятся.
        </p>
      </section>
      <section>
        <h3>История</h3>
        {history.length === 0 && <p className="hint">Бросков ещё не было.</p>}
        {history.map((r) => <RollLine key={r.id} r={r} highlight={r.id === lastRollId} />)}
      </section>
      <section>
        <h3>На столе</h3>
        <label className="row">
          <input type="checkbox" checked={state.dice.animate} onChange={(e) => run('dice.settings', { ...state.dice, animate: e.target.checked })} />
          Анимация бросков
        </label>
        <div className="row">
          Показывать, секунд:
          <NumberInput value={state.dice.duration_s} min={2} max={60} onCommit={(v) => run('dice.settings', { ...state.dice, duration_s: v })} />
        </div>
        <p className="hint">Если в системе включено «уменьшение движения», кубики показываются без анимации.</p>
      </section>
    </div>
  );
}
