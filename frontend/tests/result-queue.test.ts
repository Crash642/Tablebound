import { beforeEach, describe, expect, it } from 'vitest';
import { buildBeats } from '../src/game/results';
import {
  _resetMemory, acknowledge, beatSeqs, compact, initialState, loadState, MAX_SEEN, mergeBeats, parseState, saveState, storageKey,
  unreadBeats, withSaved, type QueueState,
} from '../src/game/resultQueue';
import type { LogEntry } from '../src/game/types';

// F04 (Codex audit adc84fe): attack, do not press «Дальше», open «Задания», come back — the enemy's answer was gone.
const L = (seq: number, kind: string, data: Record<string, unknown> = {}): LogEntry => ({ seq, kind, data });
const enemy = (id: string) => id.startsWith('sk');
const all = () => true;

const before: LogEntry[] = [L(8, 'started'), L(9, 'turn_started', { character: 'ann', side: 'heroes' })];
const attack: LogEntry[] = [
  L(11, 'attack', { attacker: 'ann', target: 'sk1' }),
  L(12, 'check', { actor: 'ann', kind: 'attack', faces: [4, 5], total: 12, target: 10, success: true, against: 'sk1' }),
  L(13, 'damage', { target: 'sk1', amount: 8, hp: 2, max_hp: 10 }),
  L(14, 'end_turn', { hero: 'ann' }),
  L(15, 'turn_started', { character: 'sk1', side: 'enemies' }),
  L(17, 'attack', { attacker: 'sk1', target: 'ann' }),
  L(18, 'check', { actor: 'sk1', kind: 'attack', faces: [6, 6], total: 14, target: 11, success: true, against: 'ann' }),
  L(19, 'damage', { target: 'ann', amount: 4, hp: 19, max_hp: 23 }),
  L(20, 'turn_started', { character: 'ann', side: 'heroes' }),
];

/** What the panel does each render: build from the live log, merge the saved copies, drop the seen, save the rest. */
function render(st: QueueState, logs: LogEntry[]) {
  const unread = unreadBeats(st, buildBeats(logs, st.start, enemy), all);
  return { unread, st: withSaved(st, unread) };
}

describe('F04 result queue state', () => {
  beforeEach(() => {
    _resetMemory();
    sessionStorageMock.clear();
  });

  it('a fresh queue starts after everything the client already has (no replay of the past)', () => {
    const st = initialState(null, before);
    expect(st.start).toBe(9);
    expect(render(st, before).unread).toEqual([]);
  });

  it('tab switch: the unread enemy answer is still there after the queue is shown again', () => {
    const key = storageKey('p1', 'ann');
    let st = initialState(loadState(key), before);
    let r = render(st, [...before, ...attack]);
    expect(r.unread.map((b) => b.actor)).toEqual(['ann', 'sk1']);
    st = acknowledge(r.st, r.unread[0]);     // «Дальше» on the hero's own result only
    saveState(key, st);
    // the map tab unmounts and mounts again: the same state comes back (memory), the log is unchanged
    st = initialState(loadState(key), [...before, ...attack]);
    r = render(st, [...before, ...attack]);
    expect(r.unread.map((b) => b.actor)).toEqual(['sk1']);
    expect(r.unread[0].check?.seq).toBe(18);
  });

  it('reload: the log is empty after the reconnect, the saved copy still shows the unread beat; acknowledged stays gone', () => {
    const key = storageKey('p1', 'ann');
    let st = initialState(loadState(key), before);
    let r = render(st, [...before, ...attack]);
    st = acknowledge(r.st, r.unread[0]);
    st = render(st, [...before, ...attack]).st;
    saveState(key, st);
    _resetMemory();                            // a page reload: only sessionStorage survives
    st = initialState(loadState(key), []);
    r = render(st, []);
    expect(r.unread.map((b) => b.actor)).toEqual(['sk1']);
    st = acknowledge(r.st, r.unread[0]);
    saveState(key, st);
    _resetMemory();
    st = initialState(loadState(key), []);
    expect(render(st, []).unread).toEqual([]);
    // a reconnect that delivers the whole tail again (backend log cursor) never replays a read beat
    expect(render(st, [...before, ...attack]).unread).toEqual([]);
  });

  it('a tail that starts in the middle of a read beat is not shown again', () => {
    let st = initialState(null, before);
    const r = render(st, [...before, ...attack]);
    st = acknowledge(acknowledge(r.st, r.unread[0]), r.unread[1]);
    const tail = attack.filter((e) => e.seq >= 17);   // no turn_started: the beat would get another id
    expect(render(st, tail).unread).toEqual([]);
  });

  it('a beat that grows after it was read (a late consequence in the next push) stays read', () => {
    let st = initialState(null, before);
    const firstPush = [...before, ...attack.slice(0, 2)];          // attack + check
    const r = render(st, firstPush);
    expect(r.unread.map((b) => b.id)).toEqual([11]);
    st = acknowledge(r.st, r.unread[0]);
    expect(render(st, [...before, ...attack.slice(0, 3)]).unread).toEqual([]);   // + damage, same beat
  });

  it('the live beat replaces its saved copy (it may have grown), a saved copy inside a live beat is dropped', () => {
    const full = buildBeats(attack, 9, enemy);
    const partial = { ...full[1], id: 17, entries: full[1].entries.filter((e) => e.seq >= 17) };
    expect(mergeBeats(full, [partial]).map((b) => b.id)).toEqual(full.map((b) => b.id));
    expect(mergeBeats([full[0]], [full[1]]).map((b) => b.id)).toEqual([full[0].id, full[1].id]);
  });

  it('acknowledging never touches anything but the local state (pure, no command)', () => {
    const st = initialState(null, before);
    const r = render(st, [...before, ...attack]);
    const next = acknowledge(r.st, r.unread[0]);
    expect(next.seen).toEqual(beatSeqs(r.unread[0]));
    expect(r.st.seen).toEqual([]);
  });

  it('the seen list stays bounded and the start never passes an unread beat', () => {
    const unreadBeat = buildBeats(attack, 9, enemy)[1];
    const st: QueueState = { v: 1, start: 0, seen: Array.from({ length: MAX_SEEN + 5 }, (_, i) => i + 1000), saved: [unreadBeat] };
    const c = compact(st);
    expect(c.start).toBe(Math.min(...beatSeqs(unreadBeat)) - 1);
    const none = compact({ ...st, saved: [] });
    expect(none.start).toBe(1000 + MAX_SEEN + 4);
    expect(none.seen).toEqual([]);
  });

  it('a malformed stored state is ignored', () => {
    expect(parseState('{"v":2}')).toBeNull();
    expect(parseState('not json')).toBeNull();
    expect(parseState(JSON.stringify({ v: 1, start: 3, seen: [4], saved: [{ id: 4, entries: [] }, { x: 1 }] }))?.saved.length).toBe(1);
  });

  it('each playthrough and viewer has its own key', () => {
    expect(storageKey('p1', 'ann')).not.toBe(storageKey('p1', 'bob'));
    expect(storageKey('p1', 'ann')).not.toBe(storageKey('p2', 'ann'));
  });
});

// node has no sessionStorage: a small stand-in so the reload path (memory gone, storage kept) is exercised
const sessionStorageMock = (() => {
  const m = new Map<string, string>();
  const s = {
    getItem: (k: string) => m.get(k) ?? null,
    setItem: (k: string, v: string) => void m.set(k, v),
    removeItem: (k: string) => void m.delete(k),
    clear: () => m.clear(),
    key: (i: number) => [...m.keys()][i] ?? null,
    get length() { return m.size; },
  };
  (globalThis as unknown as { sessionStorage: Storage }).sessionStorage = s as Storage;
  return s;
})();

describe('F09 pairing: log cursor on reconnect, resume resets', () => {
  it('a reconnect asks for the entries missed since its cursor; the first connect of a screen never does', async () => {
    const { authMessage } = await import('../src/game/api');
    expect(authMessage('tok', 'pc', 41, true)).toEqual({ type: 'auth', token: 'tok', as: 'pc', log_since: 41 });
    expect(authMessage('tok', 'pc', 41, false)).toEqual({ type: 'auth', token: 'tok', as: 'pc' });
    expect(authMessage(null, 'display', null, true)).toEqual({ type: 'auth', token: null, as: 'display' });
  });

  it('entries missed during a disconnect (delivered after log_since) show as unread, once', () => {
    let st = initialState(null, before);                         // opened at seq 9
    const r = render(st, [...before, ...attack]);              // the missed tail arrives after the reconnect
    expect(r.unread.map((b) => b.actor)).toEqual(['ann', 'sk1']);
    st = acknowledge(acknowledge(r.st, r.unread[0]), r.unread[1]);
    expect(render(st, [...before, ...attack]).unread).toEqual([]);   // delivered again: not replayed
  });

  it('a resume (seq numbers start over) or a cursor below the start makes the state stale', async () => {
    const { staleFor } = await import('../src/game/resultQueue');
    const st = { v: 1 as const, start: 120, seen: [121], saved: [] };
    expect(staleFor(st, 130, false)).toBe(false);
    expect(staleFor(st, null, false)).toBe(false);
    expect(staleFor(st, 12, false)).toBe(true);
    expect(staleFor(st, 130, true)).toBe(true);
  });
});
