import { readFileSync } from 'node:fs';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { aimsOf, verdictOf } from '../src/game/aims';
import { arrives, deedsOf, lasts, MANY, missed, wayOfAbility, wayOfWeapon } from '../src/game/strikes';
import type { CharView, GameView, ItemAction, LogEntry, MeView } from '../src/game/types';
import { setLanguage } from '../src/i18n';

vi.mock('../src/i18n', async (real) => {
  const m = await real<typeof import('../src/i18n')>();
  return { ...m, useT: () => m.t };
});
const { Abilities, goThenDo, idleItem, Inventory } = await import('../src/game/panels');

// B5.2: what a blow, a shot and a spell look like is read from the server's log and nothing else; whom an ability reaches
// is the server's verdict and nothing else.
setLanguage('ru');

const who = (id: string, side: 'hero' | 'enemy', x: number, y: number, extra: Partial<CharView> = {}): CharView => ({ id, side, name: id, ref: `sp.${side}.${id}`,
  hp: 10, max_hp: 10, alive: true, pos: { scene: 's', x, y }, statuses: [], ...extra } as CharView);
const view = (extra: Partial<GameView> = {}): GameView => ({ id: 'g', scene: { id: 's', map: 'sp.map.x' }, heroes: [who('ann', 'hero', 1, 1), who('bob', 'hero', 2, 1)],
  enemies: [who('wolf', 'enemy', 5, 1, { ref: 'sp.enemy.wolf' })], npcs: [], turn: { side: 'heroes', active: 'ann' }, ...extra } as unknown as GameView);
const e = (seq: number, kind: string, data: Record<string, unknown>, audience = 'all'): LogEntry => ({ seq, kind, data, audience } as unknown as LogEntry);
const bolt = (hit: boolean, seq = 1): LogEntry[] => [
  e(seq, 'ability', { user: 'ann', ability: 'ability.mage.fire_bolt', target: 'wolf' }),
  e(seq + 1, 'check', { kind: 'attack', actor: 'ann', against: 'wolf', success: hit }),
  ...(hit ? [e(seq + 2, 'damage', { target: 'wolf', amount: 4 }), e(seq + 3, 'debuff_applied', { target: 'wolf', effect: 'effect.burning' })] : [])];

describe('deeds of the log', () => {
  it('a hit is one strike with its state; a miss says so and carries no harm', () => {
    const [hit] = deedsOf(view(), bolt(true), 0);
    expect(hit.strikes).toMatchObject([{ way: 'fire', from: { x: 1, y: 1 }, to: { x: 5, y: 1 }, hit: true }]);
    expect(hit.words).toMatchObject([{ kind: 'ill', effect: 'effect.burning' }]);
    const [miss, ...more] = deedsOf(view(), bolt(false), 0);
    expect(more).toEqual([]);
    expect(miss.strikes[0].hit).toBe(false);
    expect(miss.words.map((w) => w.kind)).toEqual(['miss']);
  });

  it('nothing is shown while its dice are in the air, and a log that comes again brings nothing new', () => {
    expect(deedsOf(view(), bolt(true), 0, 2)).toEqual([]);
    expect(deedsOf(view(), bolt(true), 0)).toHaveLength(1);
    expect(deedsOf(view(), bolt(true), 4)).toEqual([]);
    expect(deedsOf(view(), [...bolt(true), ...bolt(true)].slice(0, 4), 4)).toEqual([]);
  });

  it('an unseen striker gives no place and no direction, an unseen target nothing at all', () => {
    const v = view({ enemies: [who('wolf', 'enemy', 5, 1, { hidden: true } as Partial<CharView>)] });
    const bite = [e(1, 'attack', { attacker: 'wolf', target: 'ann', weapon: 'клыки' }), e(2, 'check', { kind: 'attack', actor: 'wolf', against: 'ann', success: true }), e(3, 'damage', { target: 'ann', amount: 2 })];
    expect(deedsOf(v, bite, 0)[0].strikes).toMatchObject([{ from: null, to: { x: 1, y: 1 } }]);
    expect(deedsOf(v, bolt(true), 0).flatMap((d) => [...d.strikes, ...d.words])).toEqual([]);
  });

  it('what happened to an unseen figure is over: named, so that it is not told when the figure is met', () => {
    const v = view({ enemies: [who('wolf', 'enemy', 5, 1, { hidden: true } as Partial<CharView>)] });
    const burn = [e(7, 'damage', { target: 'wolf', amount: 1, cause: 'effect.burning' }), e(8, 'status_ended', { target: 'wolf', effect: 'effect.burning', reason: 'cured' })];
    expect(deedsOf(v, burn, 0)).toEqual([{ seq: 7, strikes: [], words: [] }, { seq: 8, strikes: [], words: [] }]);
    expect(deedsOf(view(), burn, 0).map((d) => [d.seq, d.strikes.length, d.words.length])).toEqual([[7, 1, 0], [8, 0, 1]]);   // the same seqs when seen
  });

  it('two heals of one hero in different turns are two; one heal told by two entries is one', () => {
    const heal = (seq: number) => e(seq, 'heal', { target: 'ann', amount: 1 });
    expect(deedsOf(view(), [heal(1), heal(2)], 0)).toHaveLength(1);
    expect(deedsOf(view(), [heal(1), e(2, 'turn', { active: 'bob' }), heal(3)], 0).map((d) => d.strikes[0]?.way)).toEqual(['herbs', 'herbs']);
  });

  it('a heal that healed nothing lights nothing; a song for all is seen only over those it has helped', () => {
    const heal = (seq: number, target: string, amount: number) => e(seq, 'heal', { target, amount });
    expect(deedsOf(view(), [heal(1, 'ann', 0)], 0)).toEqual([]);
    const song = e(1, 'ability', { user: 'ann', ability: 'ability.envoy.rest_song', target: null });
    expect(deedsOf(view(), [song, heal(2, 'ann', 0), heal(3, 'bob', 2)], 0).flatMap((d) => d.strikes.map((s) => [s.way, s.to.x]))).toEqual([['song', 2]]);
    expect(deedsOf(view(), [song, heal(2, 'ann', 1), heal(3, 'bob', 2)], 0).flatMap((d) => d.strikes)).toHaveLength(2);
  });

  // B5.3 §1.4: a deed whose dice nobody has shown yet is neither a hit nor a miss
  const bash = (seq: number, extra: Record<string, unknown> = { rolls: true }) => e(seq, 'ability', { user: 'ann', ability: 'ability.guardian.shield_bash', target: 'wolf', ...extra });
  const smite = (seq: number) => e(seq, 'ability', { user: 'ann', ability: 'ability.paladin.smite', target: 'wolf', rolls: true });
  const roll = (seq: number, hit: boolean, more: Record<string, unknown> = {}, audience = 'all') => e(seq, 'check', { kind: 'attack', actor: 'ann', against: 'wolf', success: hit, ...more }, audience);
  const hurt = (seq: number) => e(seq, 'damage', { target: 'wolf', amount: 3, source: 'ann', cause: 'ability.guardian.shield_bash' });
  const shown = (log: LogEntry[], top = 0, cut = Infinity) => deedsOf(view(), log, top, cut).flatMap((d) => d.strikes.map((s) => [s.way, s.to.x, s.hit, s.holy]));

  it('the bash of a shield and the punishing blow: a hit and a miss, each upon its own foe', () => {
    expect(shown([bash(1), roll(2, true), hurt(3)])).toEqual([['bash', 5, true, false]]);
    expect(shown([bash(1), roll(2, false)])).toEqual([['bash', 5, false, false]]);
    expect(shown([smite(1), roll(2, true), hurt(3)])).toEqual([['blade', 5, true, true]]);
    expect(shown([smite(1), roll(2, false)])).toEqual([['blade', 5, false, true]]);
  });

  it('while the throw is delayed nothing is drawn; when it comes, once', () => {
    const wait = e(2, 'check_pending', { kind: 'attack', hero: 'ann' });
    expect(shown([bash(1)])).toEqual([]);
    expect(shown([bash(1), wait])).toEqual([]);
    expect(shown([bash(1), wait, roll(3, true), hurt(4)], 0, 3)).toEqual([]);             // it has come, its dice still fly
    expect(shown([bash(1), wait, roll(3, true), hurt(4)])).toEqual([['bash', 5, true, false]]);
    expect(shown([bash(1), wait, roll(3, false)])).toEqual([['bash', 5, false, false]]);
    expect(shown([bash(1), wait, roll(3, true), hurt(4)], 4)).toEqual([]);                   // the same packet again
    expect(shown([bash(1), bash(1), roll(3, true), roll(3, true)].slice(0, 3))).toHaveLength(1);
  });

  it('a hidden throw is not a hit: only a wound everybody sees proves it', () => {
    expect(shown([bash(1), roll(2, false, {}, 'gm')])).toEqual([]);
    expect(shown([bash(1), e(3, 'turn_started', { character: 'bob' })])).toEqual([]);       // this is what the table is sent
    expect(shown([bash(1), hurt(3)])).toEqual([['bash', 5, true, false]]);
    expect(shown([bash(1), e(3, 'damage', { target: 'wolf', amount: 1, cause: 'effect.burn.weak' })])).toEqual([['flame', 5, true, false]]);
    expect(shown([bash(1, {}), e(3, 'turn_started', { character: 'bob' })])).toEqual([]);   // a log written before the server said it
    expect(shown([bash(1, {}), hurt(3)])).toEqual([['bash', 5, true, false]]);
  });

  it('a page opened while the dice were in the hand learns from the throw what struck', () => {
    expect(shown([bash(1), roll(3, true, { origin: 'ability.guardian.shield_bash' }), hurt(4)], 2)).toEqual([['bash', 5, true, false]]);
    expect(shown([smite(1), roll(3, false, { origin: 'ability.paladin.smite' })], 2)).toEqual([['blade', 5, false, true]]);
  });

  // B5.4: the three findings of the audit (strike-probes.mjs) and what stands beside them
  it('the wound another has given proves nobody else\'s blow; it is told by its own deed', () => {
    const foreign = (seq: number) => e(seq, 'damage', { target: 'wolf', amount: 3, source: 'bob', cause: 'ability.paladin.smite' });
    expect(shown([bash(1), roll(2, false, {}, 'gm'), foreign(3)])).toEqual([]);
    const bob = e(3, 'ability', { user: 'bob', ability: 'ability.paladin.smite', target: 'wolf', rolls: true }), his = e(4, 'check', { kind: 'attack', actor: 'bob', against: 'wolf', success: true });
    expect(shown([bash(1), roll(2, false, {}, 'gm'), bob, his, foreign(5)])).toEqual([['blade', 5, true, true]]);
    expect(shown([bash(1), foreign(3), hurt(4)])).toEqual([['bash', 5, true, false]]);                              // her own wound still proves hers
    expect(shown([bash(1), e(3, 'damage', { target: 'wolf', amount: 3, source: 'ann', cause: 'weapon.club' })])).toEqual([]);      // hers, but not with the shield
  });

  it('in a log from before `rolls` a state that has run out proves no blow; a direct wound and a sure help do', () => {
    const ended = (reason: string, target = 'ann') => e(3, 'status_ended', { target, effect: 'effect.bless', reason });
    expect(shown([bash(1, {}), roll(2, false, {}, 'gm'), ended('expired')])).toEqual([]);
    expect(shown([bash(1, {}), ended('expired', 'wolf')])).toEqual([]);
    expect(shown([bash(1, {}), hurt(3)])).toEqual([['bash', 5, true, false]]);
    expect(shown([e(1, 'ability', { user: 'ann', ability: 'ability.healer.lift_curse', target: 'bob' }), ended('cleansed', 'bob')])).toEqual([['cleanse', 2, true, false]]);
    expect(shown([e(1, 'ability', { user: 'ann', ability: 'ability.healer.prayer', target: 'bob' }), e(2, 'heal', { target: 'bob', amount: 4, source: 'ann', cause: 'effect.heal.std' })]).length).toBe(1);
  });

  it('one entry that came twice is one blow, two blows of one kind are two, several aims stay several', () => {
    expect(shown([bash(1), roll(2, true), roll(2, true), hurt(3), hurt(3)])).toEqual([['bash', 5, true, false]]);
    expect(shown([bash(1), roll(2, true), hurt(3), bash(11), roll(12, true), hurt(13)])).toHaveLength(2);
    const both = view({ enemies: [who('wolf', 'enemy', 5, 1), who('fox', 'enemy', 6, 1)] });
    const on = (seq: number, target: string) => [e(seq, 'attack', { attacker: 'ann', target, weapon: 'weapon.club' }), e(seq + 1, 'check', { kind: 'attack', actor: 'ann', against: target, success: true })];
    expect(deedsOf(both, [...on(1, 'wolf'), ...on(3, 'fox')], 0).flatMap((d) => d.strikes.map((s) => s.to.x))).toEqual([5, 6]);
  });

  it('a state after a secret throw proves the blow only of the one who gave it', () => {
    const state = (source?: string) => e(3, 'debuff_applied', { target: 'wolf', effect: 'effect.stun', ...(source ? { source } : {}) });
    expect(shown([bash(1), state('ann')])).toEqual([['bash', 5, true, false]]);
    expect(shown([bash(1), state('bob')])).toEqual([]);
    expect(shown([bash(1), state()])).toEqual([['bash', 5, true, false]]);                                          // an old log: right behind the deed
    expect(shown([bash(1), e(2, 'flag', {}), state()])).toEqual([]);
  });

  it('a song in a journal that has lost a line is told only over those it names', () => {
    const song = e(1, 'ability', { user: 'ann', ability: 'ability.envoy.rest_song', rolls: false });
    expect(shown([song, e(3, 'heal', { target: 'bob', amount: 2, source: 'ann', cause: 'ability.envoy.rest_song' })])).toEqual([['song', 2, true, false]]);
  });

  it('a lifted state is named although nobody bears it any more', () => {
    const off = (seq: number, effect: string, name: string) => e(seq, 'status_ended', { target: 'ann', effect, effect_name: name, reason: 'cleansed' });
    const calm = e(1, 'ability', { user: 'ann', ability: 'ability.scout.inner_calm', target: null, rolls: false });
    expect(deedsOf(view(), [calm, off(2, 'effect.silence.weak', 'Безмолвие'), off(3, 'effect.slow.weak', 'Замедление')], 0).flatMap((d) => d.words.map((w) => [w.kind, w.name]))).toEqual([['gone', 'Безмолвие'], ['gone', 'Замедление']]);
  });

  it('after a long break only the last deeds are played', () => {
    const many = Array.from({ length: MANY + 5 }, (_, i) => bolt(true, 1 + i * 10)).flat(), deeds = deedsOf(view(), many, 0);
    expect([deeds.length, missed(deeds, new Set()).size, [...missed(deeds, new Set())].every((q) => q < 10 * 5 + 1)]).toEqual([MANY + 5, 5, true]);
    expect(missed(deeds, new Set(deeds.slice(0, 5).map((d) => d.seq))).size).toBe(0);
    expect(missed(deedsOf(view(), bolt(true), 0), new Set()).size).toBe(0);
  });

  it('the song of rest goes to the whole party, a help without a named target stays with its owner', () => {
    expect(deedsOf(view(), [e(1, 'ability', { user: 'ann', ability: 'ability.envoy.rest_song', rolls: false })], 0)[0].strikes.map((s) => s.to.x)).toEqual([1, 2]);
    const own = deedsOf(view(), [e(1, 'ability', { user: 'bob', ability: 'ability.guardian.stance', rolls: false }), e(2, 'buff_applied', { target: 'bob', effect: 'effect.guard' })], 0);
    expect(own).toHaveLength(1);
    expect(own[0]).toMatchObject({ strikes: [{ way: 'ward', from: null, to: { x: 2, y: 1 } }], words: [{ kind: 'good' }] });
  });

  it('a check that is no attack is no strike', () => {
    expect(deedsOf(view(), [e(1, 'check', { kind: 'stat', actor: 'ann', success: true }, 'hero:ann')], 0)).toEqual([]);
  });

  it('every ability and weapon has a look of its own kind, and a flight takes its way', () => {
    expect([wayOfAbility('ability.mage.frost_chains', true), wayOfAbility('ability.ranger.pinning_shot', true), wayOfAbility('ability.new.thing', true), wayOfAbility('ability.new.thing', false)]).toEqual(['frost', 'arrow', 'maul', 'gold']);
    expect([wayOfWeapon('item.short_bow'), wayOfWeapon('item.iron_axe'), wayOfWeapon('item.club')]).toEqual(['arrow', 'blade', 'maul']);
    const s = deedsOf(view(), bolt(true), 0)[0].strikes[0];
    expect(arrives(s)).toBeGreaterThan(170);
    expect(lasts(s)).toBeLessThan(1700);
  });

  it('every piece the drawing asks for is in the atlas', () => {
    const src = readFileSync(new URL('../src/game/strikeDraw.ts', import.meta.url), 'utf8');
    const at = JSON.parse(readFileSync(new URL('../src/game/scene/witches/strikes/strikes.json', import.meta.url), 'utf8')).at as Record<string, number[]>;
    const asked = [...src.matchAll(/\bput\(g, '([a-z]+\d*)'/g)].map((m) => m[1]);
    for (const n of new Set(asked)) expect(Object.keys(at)).toContain(n);
    expect(Object.keys(at).length).toBeGreaterThan(40);
  });
});

const verdicts = {
  'ability.mage.fire_bolt': { wolf: { available: false, reason: 'out_of_range', approach: [2, 2] as [number, number] } },
  'ability.healer.prayer': { ann: { available: true, reason: null }, bob: { available: false, reason: 'out_of_range' } },
};
const v2 = view({ actions_by_hero: { ann: { hero: 'ann', blocked: null, objects: {}, characters: {}, exits: {}, abilities: verdicts } } } as unknown as Partial<GameView>);
const opt = (id: string, target: string) => ({ id, context: 'any', target, range: 3, cooldown: 0, cooldown_turns: 2, usable: true, reason: null });
const me = { ...who('ann', 'hero', 1, 1), abilities: Object.keys(verdicts), cooldowns: {}, ability_options: [opt('ability.mage.fire_bolt', 'enemy'), opt('ability.healer.prayer', 'ally')] } as unknown as MeView;
const panel = (over: Record<string, unknown> = {}) => renderToStaticMarkup(createElement(Abilities, { me, nameOf: (id: string) => ({ name: id }) as never, cmd: (async () => null) as never, canAct: true,
  verdicts, aims: (a: string) => aimsOf(v2, 'ann', a), ...over }));
const tag = (html: string, id: string) => html.match(new RegExp(`<button[^>]*data-testid="${id}"[^>]*>[^<]*`))?.[0] ?? '';

describe('whom an ability reaches', () => {
  it('repeats the server: ready, after a step, out of reach', () => {
    expect(aimsOf(v2, 'ann', 'ability.mage.fire_bolt')).toMatchObject([{ id: 'wolf', ready: false, step: [2, 2] }]);
    expect(aimsOf(v2, 'ann', 'ability.healer.prayer')).toMatchObject([{ id: 'ann', self: true, ready: true }, { id: 'bob', ready: false }]);
    expect(aimsOf(view(), 'ann', 'ability.mage.fire_bolt')).toEqual([]);          // an older server says nothing: nothing is promised
  });

  it('an ability for an ally has a button for each hero, and the one out of reach is closed', () => {
    const html = panel();
    expect(tag(html, 'ability-ability.healer.prayer')).toMatch(/data-target="ann".*На себя/);
    expect(tag(html, 'ability-ability.healer.prayer')).not.toContain('disabled');
    expect(tag(html, 'ability-ability.healer.prayer-on-bob')).toContain('disabled');
    expect(html.replace(/<!-- -->/g, '')).toMatch(/ability-closed-ability\.healer\.prayer">bob: [А-Я]/);          // the reason is read, not only hovered
  });

  it('an attack waits for a target and says beforehand whether anybody is near enough', () => {
    const html = panel();
    expect(tag(html, 'ability-ability.mage.fire_bolt')).toContain('disabled');
    expect(html).toContain('достанет, если подойти');
    expect(tag(panel({ target: 'wolf' }), 'ability-ability.mage.fire_bolt')).toContain('data-approach="2,2"');
  });

  it('while the hero may not act (a talk, a pause, another turn) no button is open, whatever the ability says of itself', () => {
    const html = panel({ canAct: false, target: 'wolf' });
    const buttons = html.match(/<button[^>]*data-testid="ability-ability[^>]*>/g) ?? [];
    expect(buttons.length).toBe(3);
    for (const b of buttons) expect(b).toContain('disabled');
  });
});

// A3-WALK-01: «go there and do it» after a story that stopped the hero half way
describe('an action that waited for a story', () => {
  const at = (talk: object) => ({ ...v2, actions_by_hero: { ann: { hero: 'ann', blocked: null, objects: { chest: { interactions: [{ action: 'open', available: false, reason: 'too_far' }], take: [], approach: [3, 3] } },
    characters: { devil: [{ type: 'talk', ...talk }] }, exits: {}, abilities: verdicts } } }) as unknown as GameView;
  it('is asked of the server view of that moment: near enough, a step short, or gone', () => {
    expect(verdictOf(at({ available: true, reason: null }), 'ann', 'dialogue_start', { hero: 'ann', npc: 'devil' })?.available).toBe(true);
    expect(verdictOf(at({ available: false, reason: 'too_far', approach: [16, 3] }), 'ann', 'dialogue_start', { hero: 'ann', npc: 'devil' })?.approach).toEqual([16, 3]);
    expect(verdictOf(at({ available: true, reason: null }), 'ann', 'interact', { object: 'chest', action: 'open' })).toMatchObject({ available: false, approach: [3, 3] });
    expect(verdictOf(view(), 'ann', 'dialogue_start', { npc: 'devil' })).toBeNull();
  });

  it('a walk cut short sends no second command: a story keeps the action, an alarm drops it', async () => {
    const run = async (moved: object, story = false) => {
      const sent: string[] = [], kept: unknown[] = [];
      const cmd = async (type: string) => { sent.push(type); return { status: 'committed', log: [e(1, 'moved', { hero: 'ann', ...moved }), ...(story ? [e(2, 'narrative', {})] : [])] }; };
      await goThenDo(cmd as never, 'ann', [16, 3], 'dialogue_start', {}, (_t, _p, on) => kept.push(on));
      return { sent, kept };
    };
    expect(await run({ path: [[15, 4], [16, 3]], stopped: null })).toEqual({ sent: ['move', 'dialogue_start'], kept: [] });
    expect(await run({ path: [[15, 4]], stopped: 'pause' }, true)).toEqual({ sent: ['move'], kept: [true] });
    expect(await run({ path: [[15, 4]], stopped: 'enemy_spotted' })).toEqual({ sent: ['move'], kept: [] });
    expect(await run({ path: [[15, 4]], stopped: 'trap' }, true)).toEqual({ sent: ['move'], kept: [false] });
    expect(await run({ path: [[15, 4], [16, 3]], stopped: 'enemy_spotted' })).toEqual({ sent: ['move', 'dialogue_start'], kept: [] });
  });
});

// B5.3 §1: a help that would change nothing is closed beforehand, with the server's reason beside it.
describe('a help that would change nothing', () => {
  const pie = (extra: Partial<ItemAction>): ItemAction => ({ type: 'use', target: 'ally', available: true, reason: null, heals: true, ...extra } as ItemAction);
  const bag = (a: ItemAction, ally?: string) => renderToStaticMarkup(createElement(Inventory, { me: { ...who('ann', 'hero', 1, 1), inventory: ['pie'], equipped: {},
    item_options: { carried: [{ item: 'pie', actions: [a] }], equipped: [] } } as unknown as MeView, nameOf: () => ({ name: 'Пирожок', kind: 'consumable' }) as never, cmd: async () => true, canAct: true, ally }));
  const use = (html: string) => /<button([^>]*data-testid="item-use"[^>]*)>/.exec(html)![1];

  it('the reason comes from the server: nobody is hurt, or the chosen one is whole', () => {
    expect(idleItem(pie({ available: false, reason: 'nobody_hurt' }), null, 'ann')).toBe('nobody_hurt');
    expect(idleItem(pie({ available: false, reason: 'not_your_turn' }), null, 'ann')).toBeNull();
    expect(idleItem(pie({ idle: { ann: 'full_health' } }), 'bob', 'ann')).toBeNull();
    expect(idleItem(pie({ idle: { ann: 'full_health' } }), null, 'ann')).toBe('full_health');         // nobody chosen: it is for oneself
    expect(idleItem(pie({ idle: { bob: 'nothing_to_lift' } }), 'bob', 'ann')).toBe('nothing_to_lift');
    expect(idleItem(pie({}), null, 'ann')).toBeNull();                                    // an older server says nothing
  });

  it('the button is closed and the words are read without a pointer', () => {
    const shut = bag(pie({ idle: { ann: 'full_health' } }));
    expect(use(shut)).toContain('disabled');
    expect(shut).toContain('Здоровье полное');
    const open = bag(pie({ idle: { ann: 'full_health' } }), 'bob');
    expect(use(open)).not.toContain('disabled');
    expect(open).not.toContain('item-idle');
  });
});
