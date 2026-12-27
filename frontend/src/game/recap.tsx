/**
 * 0.3.3 S4: after a break — where the party is, the last thing it decided and what it is after. Everything comes from
 * the server's saved chronicle and quest list as THIS viewer may read them (a private answer is recalled to its owner
 * only); an older save without the words of an answer falls back to its last telling event, nothing is made up.
 *
 * It recalls, it does not lead on: the goal is named with its progress, without the author's hint or the target of the
 * goal (they may name a find, the next clue or a foe still ahead and stand on the quest card anyway), and a thing is
 * named only to the hero who has it.
 *
 * Shown once per entry into the game (`view.table.entry`: a resume or an app restart is a new one) when the screen
 * opens on a game already under way, until «Got it» or the viewer's own first action.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { useT } from '../i18n';
import { logLine, type NameOf, questName } from './panels';
import { questLines } from './questText';
import type { ChronicleEntry, GameView, QuestView } from './types';

type T = ReturnType<typeof useT>;

export interface Recap {
  scene: string;
  round: number;
  /** what was decided (an answer, with the outcome of its check), or the last telling event of an older save */
  last: { decision: boolean; text: string; where: string | null } | null;
  goal: { name: string; progress: { done: number; count: number } | null } | null;
}

/** Events worth recalling when no decision was recorded in words. */
const TELLING = new Set(['quest_done', 'quest_failed', 'quest_started', 'item_taken', 'item_gained', 'item_removed', 'interaction_result', 'death',
  'combat_started', 'combat_ended', 'spar_over', 'challenge_resolved', 'event']);
/** Of these, the ones that say whose bag a thing is in. */
const BAGS = new Set(['item_taken', 'item_gained', 'item_removed']);
/** Anything a player did: the game is under way. */
const UNDER_WAY = new Set(['dialogue_choice', 'interacted', 'item_taken', 'check', 'transition', 'damage', 'item_used']);

export const underWay = (view: GameView): boolean => view.round > 1 || (view.chronicle ?? []).some((e) => UNDER_WAY.has(e.kind));

/** The quest to go on with: the party's own before a private motive, then the one taken last (the server lists quests by
 *  code, so the journal says when). A journal that no longer remembers: a main one first, then the server's order. */
export function currentGoal(quests: QuestView[], log: ChronicleEntry[] = []): QuestView | null {
  const taken = new Map<unknown, number>();
  for (const e of log) if (e.kind === 'quest_started') taken.set(e.data.quest, e.seq);
  const rank = (q: QuestView) => [q.secret ? 0 : 1, taken.get(q.id) ?? -1, q.optional === false ? 1 : 0];
  return quests.filter((q) => (q.status ?? 'active') === 'active').reduce<QuestView | null>((best, q) => {
    if (!best) return q;
    const a = rank(q), b = rank(best), i = a.findIndex((x, n) => x !== b[n]);
    return i < 0 || a[i] > b[i] ? q : best;
  }, null);
}

export function buildRecap(view: GameView, nameOf: NameOf, t: T): Recap {
  const log = view.chronicle ?? [];
  const names = new Map<string, string>();
  for (const e of log) if (e.kind === 'scene_entered' && e.data.name) names.set(String(e.data.scene), String(e.data.name));
  const where = (e: ChronicleEntry) => (e.scene && e.scene !== view.scene?.id ? names.get(e.scene) ?? null : null);
  let last: Recap['last'] = null;
  for (let i = log.length - 1; i >= 0 && !last; i--) {
    const e = log[i];
    if (e.kind !== 'dialogue_choice' || e.data.exit || typeof e.data.text !== 'string' || !e.data.text) continue;
    // the check this very answer asked for: before the next answer, by the same hero
    let end = '';
    for (const c of log.slice(i + 1)) {
      if (c.kind === 'dialogue_choice') break;
      if (c.kind === 'check' && c.data.actor === e.data.hero) { end = t(c.data.success ? 'recap.check_ok' : 'recap.check_fail'); break; }
    }
    const npc = typeof e.data.npc_name === 'string' && e.data.npc_name ? e.data.npc_name : '';
    last = { decision: true, where: where(e), text: [logLine(view, e, nameOf, t), npc && `(${npc})`, end && `— ${end}`].filter(Boolean).join(' ') };
  }
  // a device's own heroes (the Game Master's view has them all, the shared map none)
  const own = new Set<unknown>([view.viewer, ...Object.keys(view.actions_by_hero ?? {})]);
  for (let i = log.length - 1; i >= 0 && !last; i--) {
    if (BAGS.has(log[i].kind) && !(log[i].data.hero && own.has(log[i].data.hero))) continue;
    const line = TELLING.has(log[i].kind) ? logLine(view, log[i], nameOf, t) : '';
    if (line) last = { decision: false, where: where(log[i]), text: line };
  }
  const q = currentGoal(view.quests, log);
  return { scene: view.scene?.name ?? '', round: view.round, last, goal: q ? { name: questName(q, t), progress: questLines(q, '').progress } : null };
}

/** The three lines: place, last decision, goal (the journal keeps them above its story). */
export function RecapLines({ view, nameOf }: { view: GameView; nameOf: NameOf }) {
  const t = useT();
  const r = buildRecap(view, nameOf, t);
  return (
    <dl className="recap-lines">
      <div><dt>{t('recap.place')}</dt><dd data-testid="recap-place">{[r.scene, t('log.round_header', { n: r.round })].filter(Boolean).join(' · ')}</dd></div>
      {r.last && <div><dt>{t(r.last.decision ? 'recap.decision' : 'recap.event')}</dt>
        <dd data-testid="recap-last" data-decision={r.last.decision ? '1' : '0'}>{r.last.text}{r.last.where && <span className="muted"> · {r.last.where}</span>}</dd></div>}
      {r.goal && <div><dt>{t('recap.goal')}</dt><dd data-testid="recap-goal"><strong>{r.goal.name}</strong>{r.goal.progress && <> · {r.goal.progress.done}/{r.goal.progress.count}</>}</dd></div>}
    </dl>
  );
}

const key = (pid: string, who: string) => `tb.recap:${pid}:${who}`;
const read = (k: string): string | null => { try { return sessionStorage.getItem(k); } catch { return null; } };
const write = (k: string, v: string) => { try { sessionStorage.setItem(k, v); } catch { /* private mode: it may show once more */ } };

/** Whether to recall now. A new scene reached while the screen is open is not a return: nothing is recalled. */
export function useRecap(view: GameView | null, who: string): { show: boolean; dismiss: () => void } {
  const entry = view?.table?.entry ?? null, scene = view?.scene?.id ?? null, pid = view?.id ?? '';
  const [show, setShow] = useState(false);
  const seen = useRef<{ entry: string; scene: string | null } | null>(null);
  const going = !!view && !view.outcome && underWay(view);
  useEffect(() => {
    if (!entry || seen.current?.entry === entry) return;
    const k = key(pid, who), before = seen.current;
    seen.current = { entry, scene };
    if ((before && before.scene !== scene) || !going) { write(k, entry); setShow(false); return; }
    setShow(read(k) !== entry);
  }, [entry, scene, pid, who, going]);
  const dismiss = useCallback(() => {
    setShow(false);
    if (entry) write(key(pid, who), entry);
  }, [entry, pid, who]);
  return { show, dismiss };
}

export function RecapCard({ view, nameOf, onClose }: { view: GameView; nameOf: NameOf; onClose: () => void }) {
  const t = useT();
  return (
    <section className="recap" data-testid="recap" aria-label={t('recap.title')}>
      <header><h3>{t('recap.title')}</h3><button className="small" onClick={onClose} data-testid="recap-close">{t('roll.ok')}</button></header>
      <RecapLines view={view} nameOf={nameOf} />
    </section>
  );
}
