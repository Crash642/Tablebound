import { describe, expect, it } from 'vitest';
import { deadNotice, exitOpenFor, gmFailState } from '../src/game/panels';
import type { CharView, ExitView, QuestView } from '../src/game/types';
import { setLanguage, t } from '../src/i18n';

// The UI side of server verdicts added for F01 (GM quest fail), per-hero exits and F07 (revive): the client shows what
// the server decided and falls back to the old behaviour when an older server sends no such field.
setLanguage('ru');

const exit = (extra: Partial<ExitView>): ExitView => ({ transition: 't1', point: 'p', x: 1, y: 1, to_scene_name: null, condition_met: false, ...extra });
const hero = (extra: Partial<CharView>): CharView => ({ id: 'ann', side: 'hero', name: 'Ann', ref: 'h', hp: 0, max_hp: 10, alive: false,
  pos: { scene: 's', x: 0, y: 0 }, statuses: [], ...extra } as CharView);

describe('exits per hero', () => {
  it('a device with several heroes opens «Перейти» per hero from condition_met_by', () => {
    const e = exit({ condition_met: false, condition_met_by: { ann: true, bob: false } });
    expect(exitOpenFor(e, 'ann')).toBe(true);
    expect(exitOpenFor(e, 'bob')).toBe(false);
    expect(exitOpenFor(e, 'cid')).toBe(false);          // not listed: the shared condition
    expect(exitOpenFor(exit({ condition_met: true }), 'ann')).toBe(true);   // older server
  });
});

describe('F01 GM quest fail', () => {
  it('follows the server verdict; without one the button stays (old behaviour)', () => {
    const q: QuestView = { id: 'q', gm_fail: { allowed: false, reason: 'last_path_to_ending' } };
    expect(gmFailState(q)).toEqual({ allowed: false, reason: 'last_path_to_ending' });
    expect(gmFailState({ id: 'q2' })).toEqual({ allowed: true, reason: null });
    expect(t('gm.quest_fail_ask', { name: 'Пропавший мельник' })).toContain('Пропавший мельник');
  });
});

describe('F07 revive', () => {
  it('«can be revived» only when the server says so; otherwise the reason and the attempts left', () => {
    const ok = deadNotice(hero({ revive: { available: true, reason: null, attempts_left: 2 } }), 'lenient', t);
    expect(ok.revivable).toBe(true);
    expect(ok.text).toContain('2');
    const closed = deadNotice(hero({ revive: { available: false, reason: 'revive_unavailable', attempts_left: 2 } }), 'lenient', t);
    expect(closed.revivable).toBe(false);
    expect(closed.reason).toBe('revive_unavailable');
    expect(closed.text).toContain(t('errors.play.revive_unavailable'));
    const spent = deadNotice(hero({ revive: { available: false, reason: 'no_revives_left', attempts_left: 0 } }), 'lenient', t);
    expect(spent.text).toBe(t('phone.dead'));
  });

  it('an older server (only revive_left) keeps the old notice; permadeath never offers it', () => {
    expect(deadNotice(hero({ revive_left: 1 }), 'lenient', t).revivable).toBe(true);
    expect(deadNotice(hero({ revive_left: 1 }), 'permadeath', t).revivable).toBe(false);
  });
});
