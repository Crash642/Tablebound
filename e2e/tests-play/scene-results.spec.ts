import { expect, test } from '@playwright/test';
import { publishCampaign, shot, sturdyEnemy, viewOf } from './helpers';
import { phoneGame, tokenOf } from './party';

/**
 * 0.3.3: a finished roll belongs to its scene. After «Victory» the computer still showed a big card of a blow at an enemy
 * of the map before — nothing took it away but the next roll, and there was none. The card leaves with the scene, the
 * journal keeps the blow; on the phones the result of the scene before does not lie over the new map either.
 */
type Cell = { x: number; y: number };
type V = { scene: { id: string }; turn: { active: string }; outcome: string | null; combat: boolean; legal_moves?: [number, number][]; pause: { id: string; kind: string; proposal?: string; awaiting: string[] } | null;
  heroes: { id: string; pos: Cell }[]; enemies: { id: string; alive: boolean; pos: Cell }[]; exits: { transition: string; party_far?: string[] }[];
  actions_by_hero?: Record<string, { characters?: Record<string, { type: string; available: boolean }[]> }> };
const BEFORE = !!process.env.DICE_BEFORE;      // of a build before the fix: only see how long the card stays

test('the card of the last blow leaves with its scene and stays in the journal', async ({ page: pc, browser, request }) => {
  test.setTimeout(240_000);
  const camp = await publishCampaign(request, 'leftroll', { enemy: true, enemyRef: await sturdyEnemy(request, 'weak', 1), deathModes: ['lenient'] });
  const { pid, phones } = await phoneGame(browser, pc, camp.id);
  const keys: Record<string, string> = { h1: await tokenOf(phones[0].page), h2: await tokenOf(phones[1].page) };
  const look = async (hero: string) => (await viewOf(request, pid, keys[hero])).view as unknown as V;
  const send = async (hero: string, type: string, payload: Record<string, unknown> = {}) => {
    const r = await request.post(`/api/v2/play/${pid}/commands`, { headers: { Authorization: `Bearer ${keys[hero]}` }, data: { command_id: `${type}${Date.now()}${Math.random()}`.replace('.', '').slice(0, 60), type,
      expected_revision: (await viewOf(request, pid, keys[hero])).revision, payload: { hero, ...payload } } });
    const b = await r.json() as { status: string };
    expect(b.status, JSON.stringify(b)).toBe('committed');
  };
  const near = (a: Cell, b: Cell) => Math.max(Math.abs(a.x - b.x), Math.abs(a.y - b.y));
  /** The active hero goes as near to `to` as the turn allows. */
  const walk = async (hero: string, to: Cell) => {
    const v = await look(hero), at = v.heroes.find((h) => h.id === hero)!.pos;
    const step = (v.legal_moves ?? []).map(([x, y]) => ({ x, y })).sort((a, b) => near(a, to) - near(b, to))[0];
    if (step && near(step, to) < near(at, to)) await send(hero, 'move', step);
  };
  let killer = '';
  for (let i = 0; i < 40 && (await look('h1')).enemies.some((e) => e.alive); i++) {
    const hero = (await look('h1')).turn.active, foe = (await look('h1')).enemies.find((e) => e.alive)!;
    const strike = async () => {
      const can = (await look(hero)).actions_by_hero?.[hero]?.characters?.[foe.id] ?? [];
      if (!can.some((a) => a.type === 'attack' && a.available)) return false;
      killer = hero;
      await send(hero, 'attack', { target: foe.id });
      return true;
    };
    if (await strike()) continue;
    await walk(hero, foe.pos);
    if (!(await strike()) && (await look(hero)).turn.active === hero) await send(hero, 'end_turn');
  }
  const last = pc.getByTestId('last-check'), blow = phones[killer === 'h1' ? 0 : 1].page;
  await expect(last).toBeVisible({ timeout: 20_000 });
  await expect(blow.getByTestId('beat-card')).toBeVisible();                   // nobody has pressed «Got it» there
  await shot(pc, 'scene-roll-same-map');
  const exit = { x: 7, y: 5 };
  for (let i = 0; i < 40 && ((await look('h1')).exits.find((e) => e.transition === 't1')?.party_far ?? ['?']).length; i++) {
    const hero = (await look('h1')).turn.active;
    await walk(hero, exit);
    if (((await look('h1')).exits.find((e) => e.transition === 't1')?.party_far ?? []).length === 0) break;
    await send(hero, 'end_turn');
  }
  await expect(last, 'on its own map the last roll stays').toBeVisible();
  await send((await look('h1')).turn.active, 'travel', { transition: 't1' });
  for (const h of ['h1', 'h2']) {
    const p = (await look(h)).pause;
    if (p?.kind === 'transition' && p.awaiting.includes(h)) await send(h, 'ack', { accept: true, pause: p.id, ...(p.proposal ? { proposal: p.proposal } : {}) });
  }
  const at = Date.now();
  await expect(pc.getByTestId('outcome-card')).toBeVisible();
  if (BEFORE) {
    await shot(pc, 'scene-roll-new-map');
    await pc.waitForTimeout(60_000);
    console.log(`SCENE the card of the old scene ${Math.round((Date.now() - at) / 1000)} s after the passage: on the computer ${await last.count()}, on the phone of the one who struck ${await blow.getByTestId('beat-card').count()}`);
    return;
  }
  await expect(last).toHaveCount(0, { timeout: 2000 });
  for (const { page } of phones) await expect(page.getByTestId('beat-card').filter({ hasText: 'Лесной разбойник' })).toHaveCount(0, { timeout: 2000 });
  await expect(pc.getByTestId('log'), 'the journal keeps the blow').toContainText('Лесной разбойник');
  await shot(pc, 'scene-roll-new-map');
  await pc.reload();
  await expect(pc.getByTestId('outcome-card')).toBeVisible();
  await expect(last, 'and nothing brings it back').toHaveCount(0);
  await expect(pc.getByTestId('log')).toContainText('Лесной разбойник');
  await Promise.all(phones.map((x) => x.ctx.close()));
});
