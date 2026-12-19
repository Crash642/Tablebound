import { afterEach, describe, expect, it, vi } from 'vitest';
import { sendCommand } from '../src/game/api';

// Audit C-FTS-13/14: the client side of a game command — same command_id on a network retry, a 409 refreshes the view
// and is NOT re-sent on the new revision (the user acted on a table that has changed and must decide again).
type Reply = { status: number; body: unknown } | 'offline';

function mockFetch(replies: Reply[]) {
  const calls: { url: string; method: string; body: Record<string, unknown> | null }[] = [];
  const fn = vi.fn(async (url: string, init: { method: string; body?: string }) => {
    calls.push({ url, method: init.method, body: init.body ? JSON.parse(init.body) : null });
    const r = replies.shift();
    if (!r) throw new Error('unexpected request');
    if (r === 'offline') throw new TypeError('network down');
    return { ok: r.status < 400, status: r.status, text: async () => JSON.stringify(r.body) } as Response;
  });
  vi.stubGlobal('fetch', fn);
  return calls;
}

const committed = (revision: number) => ({ status: 200, body: { status: 'committed', revision, log: [] } });
const stale = (revision: number) => ({ status: 409, body: { error: { code: 'stale_revision', message: '', params: { revision } } } });
const state = (revision: number) => ({ status: 200, body: { id: 'p1', revision, status: 'active', state: null } });

afterEach(() => vi.unstubAllGlobals());

describe('sendCommand', () => {
  it('sends the revision the user acted on', async () => {
    const calls = mockFetch([committed(8)]);
    const out = await sendCommand('p1', 'move', { hero: 'ann', x: 1, y: 2 }, () => 7);
    expect(out.error).toBeNull();
    expect(out.result?.revision).toBe(8);
    expect(calls).toHaveLength(1);
    expect(calls[0].body).toMatchObject({ type: 'move', expected_revision: 7, payload: { hero: 'ann', x: 1, y: 2 } });
  });

  it('retries a network failure with the same command_id', async () => {
    const calls = mockFetch(['offline', { status: 502, body: {} }, committed(5)]);
    const out = await sendCommand('p1', 'end_turn', { hero: 'ann' }, () => 4);
    expect(out.error).toBeNull();
    expect(calls).toHaveLength(3);
    const ids = new Set(calls.map((c) => c.body?.command_id));
    expect(ids.size).toBe(1);
  });

  it('a 409 refreshes the view and is not re-sent on the new revision', async () => {
    const calls = mockFetch([stale(9), state(9)]);
    const fresh: number[] = [];
    const out = await sendCommand('p1', 'attack', { hero: 'ann', target: 'sk1' }, () => 7, (s) => fresh.push(s.revision));
    expect(out.result).toBeNull();
    expect(out.error?.code).toBe('stale_revision');
    expect(fresh).toEqual([9]);
    expect(calls.map((c) => c.method)).toEqual(['POST', 'GET']);
    expect(calls.filter((c) => c.method === 'POST')).toHaveLength(1);
  });

  it('a rejection is returned as it is, without a retry', async () => {
    const calls = mockFetch([{ status: 200, body: { status: 'rejected', revision: 7, log: [], error: { code: 'paused', message: '' } } }]);
    const out = await sendCommand('p1', 'move', {}, () => 7);
    expect(out.result?.status).toBe('rejected');
    expect(calls).toHaveLength(1);
  });

  it('a client error is not retried', async () => {
    const calls = mockFetch([{ status: 422, body: { error: { code: 'invalid_payload', message: 'x' } } }]);
    const out = await sendCommand('p1', 'move', {}, () => 1);
    expect(out.error?.code).toBe('invalid_payload');
    expect(calls).toHaveLength(1);
  });
});
