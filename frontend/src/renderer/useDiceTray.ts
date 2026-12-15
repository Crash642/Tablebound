import { useCallback, useEffect, useState } from 'react';
import type { DiceSettings, RollResult } from '../shared/protocol';
import { rollAlpha, type ActiveRoll } from './dice';

function prefersReducedMotion(): boolean {
  return typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/**
 * Rolls currently on the table. Fed ONLY by live `dice` messages: a snapshot never contains
 * rolls, so a reload or reconnect shows nothing old and never re-animates.
 */
export function useDiceTray() {
  const [rolls, setRolls] = useState<ActiveRoll[]>([]);
  const add = useCallback(
    (roll: RollResult, settings: DiceSettings | undefined) =>
      setRolls((cur) =>
        cur.some((r) => r.roll.id === roll.id)
          ? cur // a duplicate delivery never animates twice
          : [...cur, {
              roll,
              start: performance.now(),
              animate: (settings?.animate ?? true) && !prefersReducedMotion(),
              durationMs: (settings?.duration_s ?? 8) * 1000,
            }].slice(-10),
      ),
    [],
  );
  useEffect(() => {
    if (!rolls.length) return;
    const t = window.setInterval(() => {
      const now = performance.now();
      setRolls((cur) => (cur.every((r) => rollAlpha(r, now) > 0) ? cur : cur.filter((r) => rollAlpha(r, now) > 0)));
    }, 1000);
    return () => window.clearInterval(t);
  }, [rolls.length]);
  const clear = useCallback(() => setRolls([]), []);
  return { rolls, add, clear };
}
