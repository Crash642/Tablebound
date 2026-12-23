/**
 * 0.3.3 §3: what a quest card says. The author fills a title, a description and a hint, and the platform words the goal
 * itself; the same words in two of them are told once. Whole sentences are compared, letter case, spaces and
 * punctuation aside, and nobody's text is ever cut: a line is dropped only when another line on the card says all of it.
 *
 * A closed quest calls for nothing any more: its real end and, when the author wrote one, its outcome; what it was
 * about stays one press away.
 */
import type { QuestView } from './types';

const words = (s: string): string => s.toLowerCase().normalize('NFKC')
  .replace(/[‐-―−-]+(?=\d)/g, ' -')                 // «−2 ОЗ» is not «2 ОЗ»
  .replace(/[^\p{L}\p{N}%+-]+/gu, ' ').replace(/-(?!\d)/g, ' ').replace(/\s+/g, ' ').trim();
const sentences = (s: string): string[] => s.split(/[.!?…]+(?=\s|$|["'»”)])|\n+/).map(words).filter(Boolean);

/** `text` adds nothing to `other`: the same words, or every sentence of it is already there. */
export function saidIn(other: string | null | undefined, text: string | null | undefined): boolean {
  if (!text || !words(text)) return true;
  if (!other) return false;
  if (words(other) === words(text)) return true;
  const there = new Set(sentences(other));
  return sentences(text).every((x) => there.has(x));
}

export interface QuestLines {
  active: boolean;
  /** the goal in words; '' when another line says it (the progress is shown on its own) */
  goal: string;
  description: string;
  /** «What to do» of an active quest */
  hint: string;
  /** «Outcome» of a finished quest, when the author wrote one */
  result: string;
  /** what a closed quest was about, folded */
  past: string;
  progress: { done: number; count: number } | null;
}

export function questLines(q: QuestView, goal: string): QuestLines {
  const active = (q.status ?? 'active') === 'active', name = q.name ?? q.title ?? '', about = q.description ?? '';
  if (!active) {
    const result = q.status === 'done' && !saidIn(name, q.done_text) ? q.done_text! : '';
    return { active, goal: '', description: '', hint: '', result, past: saidIn(name, about) || saidIn(result, about) ? '' : about, progress: null };
  }
  const next = saidIn(name, q.hint) ? '' : q.hint!;
  const description = saidIn(name, about) || saidIn(next, about) ? '' : about;
  const hint = saidIn(description, next) ? '' : next;
  const done = q.goal?.done ?? (typeof q.progress === 'number' ? q.progress : Array.isArray(q.progress) ? q.progress.length : null);
  const count = q.goal?.count ?? q.count ?? 1;
  return { active, goal: [name, description, hint].some((x) => saidIn(x, goal)) ? '' : goal, description, hint, result: '', past: '',
    progress: done !== null && count > 1 ? { done: Math.min(done, count), count } : null };
}
