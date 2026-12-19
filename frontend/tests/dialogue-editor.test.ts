import { describe, expect, it } from 'vitest';
import { blankOp, OP_FIELDS } from '../src/api/schema';
import { OP_NAMES, type DialogueOption } from '../src/api/types';
import { givesItem, newNodeId, newOptionId, withCheck, withCondition, withGive } from '../src/workshop/forms/dialogue';
import { buildBeats, isMinor } from '../src/game/results';
import { CATALOGS } from '../src/i18n';

const opt = (id: string, extra: Partial<DialogueOption> = {}): DialogueOption => ({ id, text: id, ops: [], ...extra });
const CHECK = { stat: 'presence', difficulty: 'normal' } as unknown as NonNullable<DialogueOption['check']>;

describe('F11 dialogue editor', () => {
  it('a new option id never collides after a middle option was removed (o1, o3 → o2, then o4)', () => {
    expect(newOptionId([opt('o1'), opt('o3')])).toBe('o2');
    expect(newOptionId([opt('o1'), opt('o2'), opt('o3')])).toBe('o4');
    expect(newOptionId(undefined)).toBe('o1');
    expect(newNodeId([{ id: 'n1', speaker: '', text: '' }, { id: 'n3', speaker: '', text: '' }])).toBe('n2');
  });

  it('removing the check clears fail_next (the server refuses fail_next without a check) and says so', () => {
    const o = opt('o1', { check: CHECK, fail_next: 'angry', next: 'ok' });
    const r = withCheck(o, null);
    expect(r.option.fail_next).toBeUndefined();
    expect(r.option.check).toBeNull();
    expect(r.option.next).toBe('ok');
    expect(r.clearedFailNext).toBe(true);
    expect(withCheck(opt('o2'), null).clearedFailNext).toBe(false);
    expect(withCheck(o, CHECK).option.fail_next).toBe('angry');     // changing the check keeps it
  });
});

describe('F03 show vs give in a dialogue option', () => {
  const bread = 'consumable.bread.loaf';
  it('«show» is the condition alone; «give» adds a remove_item of that item from the hero, and removes it again', () => {
    const shown = opt('o1', { condition: { has_item: bread }, ops: [{ op: 'set_flag', flag: 'fed', value: true }] });
    expect(givesItem(shown)).toBe(false);
    const given = withGive(shown, true);
    expect(givesItem(given)).toBe(true);
    expect(given.ops).toEqual([{ op: 'set_flag', flag: 'fed', value: true }, { op: 'remove_item', item: bread, count: 1, from: 'actor' }]);
    expect(withGive(withGive(given, true), true).ops?.filter((o) => o.op === 'remove_item')).toHaveLength(1);   // never twice
    expect(withGive(given, false).ops).toEqual(shown.ops);
    expect(withGive(opt('o2'), true).ops).toEqual([]);              // no item required: nothing to give
  });

  it('the give follows a changed required item, and goes when no item is required any more', () => {
    const given = withGive(opt('o1', { condition: { has_item: bread } }), true);
    const other = withCondition(given, { has_item: 'item.bundle' });
    expect(other.ops).toEqual([{ op: 'remove_item', item: 'item.bundle', count: 1, from: 'actor' }]);
    expect(withCondition(given, {}).ops).toEqual([]);
  });

  it('remove_item is a Workshop op with item, count and from', () => {
    expect(OP_NAMES).toContain('remove_item');
    expect(OP_FIELDS.remove_item.map((f) => f.name)).toEqual(['item', 'count', 'from']);
    expect(blankOp('remove_item')).toEqual({ op: 'remove_item', item: '', count: 1, from: 'actor' });
    for (const lang of ['ru', 'en'] as const) {
      for (const k of ['op.remove_item', 'opf.from', 'opf.from.actor', 'opf.from.party', 'log.item_removed', 'field.fail_next']) expect(CATALOGS[lang][k], `${lang}:${k}`).toBeTruthy();
    }
  });

  it('a hand-over (item_removed) is a result of the dialogue choice, not a minor reaction', () => {
    const beats = buildBeats([
      { seq: 1, kind: 'item_used', data: { hero: 'ann', item: bread } },
      { seq: 2, kind: 'item_removed', data: { hero: 'ann', item: bread, count: 1 } },
    ], 0, () => false);
    expect(beats).toHaveLength(1);
    expect(beats[0].entries.map((e) => e.kind)).toEqual(['item_used', 'item_removed']);
    expect(isMinor(beats[0])).toBe(false);
  });
});
