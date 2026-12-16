import { expect, test, type APIRequestContext, type Page } from '@playwright/test';

/**
 * U07 basics: main menu shows the last save (quick continue) and access to the other saves only when
 * saves exist; «Начать игру» → mode → catalog of published content (dynamic AI visible but disabled).
 * Saves are made through the real store (playthrough → save-and-finish), not mocked.
 */
const SHOTS = process.env.UI_EVIDENCE_DIR;
const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: false });
};

async function publishedCampaign(request: APIRequestContext, stamp: number, n: number): Promise<string> {
  const mapId = `menu.map.${stamp}.${n}`, cid = `menu.camp.${stamp}.${n}`;
  expect((await request.post('/api/v2/maps', { data: { map: { id: mapId, name: `Зал меню ${stamp}-${n}`, grid: { cols: 4, rows: 3, cell_px: 64 },
    blocked: ['....', '....', '....'], points: [{ id: 'entry1', kind: 'entry', cell: { x: 0, y: 0 } }, { id: 'exit1', kind: 'exit', cell: { x: 3, y: 2 } }] } } })).status()).toBe(201);
  expect((await request.post('/api/v2/campaigns', { data: { campaign: { id: cid, name: `Поход ${stamp}-${n}`, premise: 'Публичная завязка.',
    scenes: [{ id: 's1', map_id: mapId, map_version: 1, name: 'A', role: 'start' }, { id: 's2', map_id: mapId, map_version: 1, name: 'B', role: 'terminal', outcome: 'victory' }],
    transitions: [{ id: 't1', from_scene: 's1', from_point: 'exit1', to_scene: 's2', to_point: 'entry1' }], start_scene: 's1', start_point: 'entry1' } } })).status()).toBe(201);
  expect((await request.post(`/api/v2/campaigns/${cid}/publish`)).status()).toBe(201);
  return cid;
}

async function savedPlaythrough(request: APIRequestContext, cid: string): Promise<string> {
  const p = await (await request.post('/api/v2/playthroughs', { data: { campaign_id: cid, version: 1, mode: 'solo', setup: {} } })).json();
  expect((await request.post(`/api/v2/playthroughs/${p.id}/save-and-finish`, { data: {} })).status()).toBe(200);
  return p.id;
}

test('U07: last save card with quick continue, other saves, mode → catalog', async ({ page, request }) => {
  const stamp = Date.now() % 100000;
  const a = await publishedCampaign(request, stamp, 1);
  const b = await publishedCampaign(request, stamp, 2);
  await savedPlaythrough(request, a);
  const lastId = await savedPlaythrough(request, b);

  await page.goto('/');
  await expect(page.getByTestId('last-save')).toContainText(`Поход ${stamp}-2`);
  await expect(page.getByTestId('other-saves')).toBeVisible();
  await page.getByTestId('other-saves').click();
  await expect(page.locator('.save-list')).toContainText(`Поход ${stamp}-1`);
  await shot(page, 'u07-02-menu-with-saves');
  await page.getByTestId('continue').click();
  await expect(page).toHaveURL(new RegExp(`/game\\?playthrough=${lastId}`));
  await expect(page.getByTestId('not-available')).toBeVisible(); // the play screens are not routed here yet: said plainly

  await page.goto('/start');
  await expect(page.getByTestId('mode-ai_dynamic')).toBeDisabled();
  await page.getByTestId('mode-no_gm').click();
  await expect(page.getByTestId('catalog-list')).toContainText(`Поход ${stamp}-1`);
  await expect(page.getByTestId('catalog-list')).not.toContainText('Сцена'); // public card only
  await shot(page, 'u07-03-catalog');
  await page.getByTestId('catalog-list').locator('li', { hasText: `Поход ${stamp}-1` }).getByTestId('catalog-choose').click();
  await expect(page).toHaveURL(new RegExp(`/game\\?campaign=${a.replaceAll('.', '\\.')}&version=1&mode=no_gm`));
});
