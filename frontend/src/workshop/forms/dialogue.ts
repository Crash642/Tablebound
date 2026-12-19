/**
 * Pure helpers of the dialogue editor.
 *
 * F11: a new option / node id is the smallest free `oN` / `nN` (length + 1 collided after a middle one was removed);
 * `fail_next` (the node after a failed check) is chosen only while the option has a check — removing the check clears
 * it, because the server refuses `fail_next` without a check.
 * F03: «show an item» (a `has_item` condition only — the hero keeps it) and «give an item» (the same condition plus a
 * `remove_item` op of that item, applied when the option is chosen / its check succeeds) are explicit.
 */
import type { CheckSpec, Condition, DialogueNode, DialogueOption, Op } from '../../api/types';
import { localId } from '../ids';

export const newOptionId = (options: DialogueOption[] | undefined): string => localId('o', (options ?? []).map((o) => o.id));
export const newNodeId = (nodes: DialogueNode[]): string => localId('n', nodes.map((n) => n.id));

/** The option with another check; without a check there is no «after a failed check» node. */
export function withCheck(o: DialogueOption, check: CheckSpec | null | undefined): { option: DialogueOption; clearedFailNext: boolean } {
  if (check) return { option: { ...o, check }, clearedFailNext: false };
  const { fail_next: failNext, ...rest } = o;
  return { option: { ...rest, check: null }, clearedFailNext: failNext != null };
}

type RemoveItem = Extract<Op, { op: 'remove_item' }>;
const isGive = (op: Op, item: string): op is RemoveItem => op.op === 'remove_item' && op.item === item && (op.from ?? 'actor') === 'actor';

/** Whether choosing the option takes the shown item away (a remove_item of the has_item item from the actor). */
export function givesItem(o: DialogueOption): boolean {
  const item = o.condition?.has_item;
  return !!item && (o.ops ?? []).some((op) => isGive(op, item));
}

/** Toggle «give» for the item the option requires: adds or removes the matching remove_item op. */
export function withGive(o: DialogueOption, on: boolean): DialogueOption {
  const item = o.condition?.has_item;
  if (!item) return o;
  const ops = (o.ops ?? []).filter((op) => !isGive(op, item));
  return { ...o, ops: on ? [...ops, { op: 'remove_item', item, count: 1, from: 'actor' }] : ops };
}

/** A new condition; a «give» of the previously required item follows the new item (or goes when none is required). */
export function withCondition(o: DialogueOption, condition: Condition): DialogueOption {
  const before = o.condition?.has_item;
  const after = condition.has_item;
  if (!before || before === after || !givesItem(o)) return { ...o, condition };
  const ops = (o.ops ?? []).flatMap((op): Op[] => {
    if (!isGive(op, before)) return [op];
    return after ? [{ ...op, item: after }] : [];
  });
  return { ...o, condition, ops };
}
