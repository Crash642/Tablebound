import { describe, expect, it } from 'vitest';
import { publicFromSession, type SessionState } from '../src/shared/protocol';
import { newer } from '../src/state/session';

describe('projector session client rules', () => {
  it('an older snapshot never replaces a newer one', () => {
    const a = { revision: 5 }, b = { revision: 4 }, c = { revision: 6 };
    expect(newer(a, b)).toBe(a);
    expect(newer(a, c)).toBe(c);
    expect(newer(null, b)).toBe(b);
  });

  const state = (): SessionState => ({
    name: 'Стол', revision: 1, blackout: false, test_pattern: true,
    projection: { id: 'p', name: 'p', table_w_mm: 900, table_h_mm: 500, output_w_px: 1920, output_h_px: 1080, corners_px: [], physically_verified: false },
  });

  it('the preview shows exactly what the projector may see (mirror of backend public_view)', () => {
    const pub = publicFromSession(state());
    expect(Object.keys(pub).sort()).toEqual(['blackout', 'projection', 'revision', 'test_pattern']);
    expect(pub.test_pattern).toBe(true);
    expect(publicFromSession({ ...state(), blackout: true }).test_pattern).toBe(false);
  });
});
