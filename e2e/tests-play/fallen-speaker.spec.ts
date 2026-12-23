import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { clickCell, shot, tapCell, viewOf } from './helpers';
import { heroAt, menuSave, phoneGame, startSolo } from './party';

/**
 * 0.3.3 A13: the hero who speaks falls by the answer. The companion goes on at once, without a touch on the fallen
 * player's phone; the last line stays readable; a private one stays on the phone of its owner. Phones are emulated.
 */
const FELL = 'Ветка хлещет по лицу. Дальше темнота.';

async function publishBirch(request: APIRequestContext, tag: string, heroes: number): Promise<string> {
  const stamp = `${tag}${Date.now() % 1000000}`, id = `fall.camp.${stamp}`;
  const made = async (url: string, data: unknown) => {
    const r = await request.post(url, { data });
    expect(r.status(), await r.text()).toBe(201);
  };
  await made('/api/v2/maps', { map: { id: `fall.map.${stamp}`, name: `Опушка ${stamp}`, grid: { cols: 8, rows: 6, cell_px: 64 }, blocked: Array(6).fill('........'),
    points: [{ id: 'entry1', kind: 'entry', cell: { x: 0, y: 0 } }, { id: 'entry2', kind: 'entry', cell: { x: 0, y: 1 } }, { id: 'exit1', kind: 'exit', cell: { x: 7, y: 5 } }] } });
  await made('/api/v2/library/definitions', { definition: { id: `fall.dlg.${stamp}`, kind: 'dialogue', name: `У берёзы ${stamp}`, universal: false, start: 's', nodes: [
    { id: 's', speaker: 'Берёза', text: 'Ветка висит низко.', options: [
      { id: 'under', text: 'Пройти под веткой', ops: [{ op: 'damage', amount: 50, target: 'self' }], next: 'fell' }, { id: 'bye', text: 'К карте' }] },
    { id: 'fell', speaker: 'Берёза', text: FELL, options: [{ id: 'on', text: 'Дальше' }] }] } });
  await made('/api/v2/library/definitions', { definition: { id: `fall.npc.${stamp}`, kind: 'npc', name: `Берёза ${stamp}`, role: 'villager', dialogues: [`fall.dlg.${stamp}`] } });
  await made('/api/v2/campaigns', { campaign: { id, name: `Опушка ${stamp}`, premise: 'Испытание опушки.',
    party: { min_heroes: 1, max_heroes: heroes, allowed_classes: ['class.class.berserker', 'class.class.guardian', 'class.class.envoy'],
      hero_templates: ['hero_template.berserker.raging', 'hero_template.guardian.bulwark', 'hero_template.envoy.skald'] },
    scenes: [{ id: 's1', map_id: `fall.map.${stamp}`, map_version: 1, name: 'Опушка', role: 'start', placements: [{ id: 'birch', ref: `fall.npc.${stamp}`, cell: { x: 1, y: 0 }, pinned: true }] },
      { id: 's2', map_id: `fall.map.${stamp}`, map_version: 1, name: 'Дорога', role: 'terminal', outcome: 'victory' }],
    transitions: [{ id: 't1', from_scene: 's1', from_point: 'exit1', to_scene: 's2', to_point: 'entry1' }], start_scene: 's1', start_point: 'entry1' } });
  await made(`/api/v2/campaigns/${id}/publish`, {});
  return id;
}

async function talk(p: Page, tap: boolean) {
  await (tap ? tapCell : clickCell)(p.getByTestId('board'), 1, 0);
  const go = p.locator('[data-testid^="act-talk-"]');
  await (tap ? go.tap() : go.click());
  await expect(p.getByTestId('dialogue')).toBeVisible();
}

for (const secret of [false, true]) {
  test(`A13: two phones, a ${secret ? 'private' : 'common'} talk — the speaker falls, the companion goes on`, async ({ page: pc, browser, request }) => {
    test.setTimeout(120_000);
    const camp = await publishBirch(request, secret ? 'priv' : 'open', 2);
    const { pid, phones: [p1, p2] } = await phoneGame(browser, pc, camp);
    if (secret) {
      const token = (JSON.parse((await p1.page.evaluate(() => localStorage.getItem('tb.v2.device')))!) as { token: string }).token;
      const seen = await viewOf(request, pid, token);
      const npc = (seen.view as unknown as { npcs: { id: string }[] }).npcs[0].id;
      const r = await request.post(`/api/v2/play/${pid}/commands`, { headers: { Authorization: `Bearer ${token}` },
        data: { command_id: `priv${Date.now()}`, type: 'dialogue_start', expected_revision: seen.revision, payload: { hero: 'h1', npc, private: true } } });
      expect((await r.json()).status).toBe('committed');
      await expect(p1.page.getByTestId('dialogue')).toBeVisible();
    } else await talk(p1.page, true);
    await p1.page.getByTestId('dlg-under').tap();
    await expect(p1.page.getByTestId('dialogue')).toHaveCount(0);
    await p1.ctx.setOffline(true);                                       // nobody touches the fallen player's phone any more
    await expect(p2.page.getByTestId('dialogue')).toHaveCount(0);
    await expect(p2.page.getByTestId('end-turn')).toBeEnabled();
    await shot(p2.page, `a13-${secret ? 'private' : 'common'}-companion`);
    await shot(pc, `a13-${secret ? 'private' : 'common'}-table`);
    await tapCell(p2.page.getByTestId('board'), 1, 2);
    await p2.page.getByTestId('act-move').tap();
    await expect.poll(() => heroAt(request, pid, 'h2')).toMatchObject({ x: 1, y: 2 });
    for (const other of [p2.page, pc]) expect((await other.locator('body').innerText()).includes(FELL)).toBe(!secret);
    await p2.page.getByTestId('end-turn').tap();
    await expect(p2.page.getByTestId('end-turn')).toBeEnabled();         // the fallen is skipped, the next turn is hers again
    await p1.ctx.setOffline(false);
    await expect.poll(async () => p1.page.locator('body').innerText(), { timeout: 20_000 }).toContain(FELL);      // reconnected: still readable
    await shot(p1.page, `a13-${secret ? 'private' : 'common'}-fallen`);
    await menuSave(pc);
    await pc.getByTestId('continue').click();
    await pc.getByTestId('continue-phones').click();
    await expect(p2.page.getByTestId('end-turn')).toBeEnabled({ timeout: 20_000 });
    await Promise.all([p1.ctx.close(), p2.ctx.close()]);
  });
}

test('A13: the only hero falls in the talk — the game ends, the last line is on the outcome card', async ({ page, request }) => {
  await startSolo(page, await publishBirch(request, 'one', 1));
  await talk(page, false);
  await page.getByTestId('dlg-under').click();
  await expect(page.getByTestId('outcome-card')).toBeVisible();
  await expect(page.getByTestId('dialogue')).toHaveCount(0);
  await expect(page.getByTestId('outcome-text')).toHaveText(FELL);
  await shot(page, 'a13-solo-outcome');
});
