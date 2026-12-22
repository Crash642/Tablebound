import { beforeEach, describe, expect, it } from 'vitest';
import { buildBeats } from '../src/game/results';
import {
  _resetMemory, closeUpTo, currentBeats, initialState, lastSeq, loadState, MAX_SHOWN, maxSeq, parseState, saveState, staleFor, storageKey,
  withSaved, type QueueState,
} from '../src/game/resultQueue';
import type { LogEntry } from '../src/game/types';

// F04 (Codex audit adc84fe): attack, do not press the button, open «Задания», come back — the enemy's answer was gone.
// 0.3.3 U2: the opposite fault — old results came back one after another («Дальше (ещё 7)») long after the action.
const L = (seq: number, kind: string, data: Record<string, unknown> = {}, batch = 1): LogEntry => ({ seq, kind, data, batch });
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

const AT = 'hall|3';
/** What the panel does each render: build from the live log, take what is current, keep a copy of the open card. */
function render(st: QueueState, logs: LogEntry[], at = AT) {
  const shown = currentBeats(st, buildBeats(logs, st.start, enemy), all, at);
  return { shown, actors: shown.map((b) => b.actor), st: withSaved(st, shown, at) };
}
const again = (by: number, batch: number) => attack.map((e) => ({ ...e, seq: e.seq + by, batch }));
const reload = (key: string, st: QueueState) => { saveState(key, st); _resetMemory(); return initialState(loadState(key), []); };

describe('F04 / U2: the information card', () => {
  beforeEach(() => {
    _resetMemory();
    sessionStorageMock.clear();
  });

  it('a fresh screen starts after everything the client already has (no replay of the past)', () => {
    const st = initialState(null, before);
    expect(st.start).toBe(9);
    expect(render(st, before).shown).toEqual([]);
  });

  it('one answer of the server is one card: the own result and the enemy\'s reply together, closed at once', () => {
    let r = render(initialState(null, before), [...before, ...attack]);
    expect(r.actors).toEqual(['ann', 'sk1']);
    r = render(closeUpTo(r.st, maxSeq(attack)), [...before, ...attack]);
    expect(r.shown).toEqual([]);
  });

  it('a newer result replaces the unread one; nothing older waits behind it', () => {
    const logs = [...before, ...attack, ...again(20, 2), ...again(40, 3)];
    const r = render(initialState(null, before), logs);
    expect(r.shown.map((b) => b.id)).toEqual([51, 55]);
    expect(render(closeUpTo(r.st, maxSeq(logs)), logs).shown).toEqual([]);      // the two before it do not surface now
  });

  it('a delivery that does not concern this viewer leaves the open card alone', () => {
    const other = again(20, 2);
    const mine = (b: { id: number }) => b.id < 25;
    const live = buildBeats([...before, ...attack, ...other], 9, enemy);
    expect(currentBeats(initialState(null, before), live, mine, AT).map((b) => b.id)).toEqual([11, 15]);
  });

  it('the next own action makes the unread result history, even when it told nothing itself', () => {
    const st = render(initialState(null, before), [...before, ...attack]).st;
    const step = [...before, ...attack, L(21, 'moved', { hero: 'ann' }, 2)];
    expect(render(closeUpTo(st, maxSeq([...before, ...attack])), step).shown).toEqual([]);
  });

  it('tab switch: the open card is still there after the map is shown again', () => {
    const key = storageKey('p1', 'ann');
    const r = render(initialState(loadState(key), before), [...before, ...attack]);
    saveState(key, r.st);
    // the panel unmounts and mounts again: the same state comes back (memory), the log is unchanged
    expect(render(initialState(loadState(key), [...before, ...attack]), [...before, ...attack]).actors).toEqual(['ann', 'sk1']);
  });

  it('reload: the log is empty, the saved copy still shows the open card; a closed one stays gone', () => {
    const key = storageKey('p1', 'ann');
    let st = reload(key, render(initialState(loadState(key), before), [...before, ...attack]).st);
    const r = render(st, []);
    expect(r.actors).toEqual(['ann', 'sk1']);
    st = reload(key, closeUpTo(r.st, Math.max(...r.shown.map(lastSeq))));
    expect(render(st, []).shown).toEqual([]);
    // a reconnect that delivers the whole tail again (backend log cursor) never replays a read card, whole or cut
    expect(render(st, attack).shown).toEqual([]);
    expect(render(st, attack.filter((e) => e.seq >= 17)).shown).toEqual([]);
  });

  it('reload after the game moved on (another round or scene): the old message does not come back', () => {
    const st = reload(storageKey('p1', 'ann'), render(initialState(null, before), [...before, ...attack]).st);
    expect(render(st, [], 'hall|4').shown).toEqual([]);
    expect(render(st, [], 'cellar|3').shown).toEqual([]);
  });

  it('the saved copy gives way to the first new result after a reload', () => {
    const st = reload(storageKey('p1', 'ann'), render(initialState(null, before), [...before, ...attack]).st);
    expect(render(st, again(20, 1)).shown.map((b) => b.id)).toEqual([31, 35]);
  });

  it('a long tail after a lost connection becomes one card of bounded length', () => {
    const tail = [0, 1, 2, 3, 4, 5].flatMap((n) => again(20 * n, 7));
    const r = render(initialState(null, before), tail);
    expect(r.shown.length).toBe(MAX_SHOWN);
    expect(lastSeq(r.shown.at(-1)!)).toBe(119);
  });

  it('closing never touches anything but the local state (pure, no command)', () => {
    const r = render(initialState(null, before), [...before, ...attack]);
    const next = closeUpTo(r.st, 20);
    expect(next.start).toBe(20);
    expect(r.st.start).toBe(9);
    expect(closeUpTo(next, 5)).toBe(next);                         // it never goes back
  });

  it('the numbering that started over is recognised; a cursor that lags behind a command\'s own answer is not that', () => {
    const st = closeUpTo(initialState(null, before), 20);
    expect(staleFor(st, 9, false, [...before, ...attack])).toBe(false);   // the push with the cursor comes after the answer
    expect(staleFor(st, 9, false, [])).toBe(true);                        // a fresh page after a resume
    expect(staleFor(st, 20, true, attack)).toBe(true);
  });

  it('a queue saved by an older version, or a malformed one, is not read back', () => {
    expect(storageKey('p1', 'ann').startsWith('tb.results.v1:')).toBe(false);
    expect(parseState(JSON.stringify({ v: 1, start: 3, seen: [4], saved: [{ id: 4, entries: [] }] }))).toBeNull();
    expect(parseState('{"v":2}')).toBeNull();
    expect(parseState('not json')).toBeNull();
    expect(parseState(JSON.stringify({ v: 2, start: 3, at: AT, saved: [{ id: 4, entries: [] }, { x: 1 }] }))?.saved.length).toBe(1);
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

  it('entries missed during a disconnect (delivered after log_since) are shown, once', () => {
    const r = render(initialState(null, before), [...before, ...attack]);              // the missed tail arrives after the reconnect
    expect(r.actors).toEqual(['ann', 'sk1']);
    expect(render(closeUpTo(r.st, 20), [...before, ...attack]).shown).toEqual([]);     // delivered again: not replayed
  });

  it('a resume (seq numbers start over) or a cursor below the start makes the state stale', () => {
    const st: QueueState = { v: 2, start: 120, saved: [], at: '' };
    expect(staleFor(st, 130, false, [])).toBe(false);
    expect(staleFor(st, null, false, [])).toBe(false);
    expect(staleFor(st, 12, false, [])).toBe(true);
    expect(staleFor(st, 130, true, [])).toBe(true);
  });
});
