import { expect, test, type Page } from '@playwright/test';

/** Deleting in a campaign: a filled scene names what goes with it and asks; a placed object comes back with «Undo». */
async function campaign(page: Page) {
  const tag = Date.now().toString(36), mapId = `map.e2e_del_${tag}`, id = `camp.e2e_del_${tag}`;
  const map = { id: mapId, name: `Двор ${tag}`, grid: { cols: 8, rows: 6, cell_px: 64 }, blocked: Array.from({ length: 6 }, () => '........'),
    points: [{ id: 'in', kind: 'entry', cell: { x: 0, y: 0 } }] };
  expect((await page.request.post('/api/v2/maps', { data: { map } })).status()).toBe(201);
  const defs = (await (await page.request.get('/api/v2/library/definitions?kind=item&limit=1')).json()).items as { id: string }[];
  const scene = (sid: string, name: string, more: object) => ({ id: sid, map_id: mapId, map_version: 1, name, role: 'free', placements: [], ...more });
  const body = { id, name: `Удаление ${tag}`, premise: 'Проверка.', party: { min_heroes: 1, max_heroes: 2 }, start_scene: 'yard', start_point: 'in',
    scenes: [scene('yard', 'Двор', { role: 'start' }), scene('empty', 'Пустая', {}),
      scene('full', 'Обжитая', { placements: [{ id: 'p1', ref: defs[0].id, cell: { x: 3, y: 2 }, hidden: true }],
        narrative: [{ id: 'n1', name: 'Рассказ', area: [{ x: 1, y: 1, w: 1, h: 1 }], who: 'any', n: 1, text_id: 'full.n1' }] })],
    texts: { 'full.n1': 'Здесь пахнет дымом.' } };
  expect((await page.request.post('/api/v2/campaigns', { data: { campaign: body } })).status()).toBe(201);
  return id;
}

const card = (page: Page, name: string) => page.getByTestId('scene-item').filter({ hasText: name });

test('a filled scene asks before it is deleted, an empty one goes at once', async ({ page }) => {
  const id = await campaign(page);
  await page.goto(`/workshop/campaigns/${encodeURIComponent(id)}?tab=scenes`);
  await card(page, 'Обжитая').getByTestId('scene-menu').click();
  await page.getByTestId('scene-delete').click();
  await expect(page.getByTestId('scene-delete-loss')).toContainText('предметов и персонажей: 1');
  await expect(card(page, 'Обжитая')).toHaveCount(1);
  await page.getByTestId('scene-delete-no').click();
  await expect(page.getByTestId('scene-delete-loss')).toHaveCount(0);
  await page.getByTestId('scene-delete').click();
  await page.getByTestId('scene-delete-yes').click();
  await expect(card(page, 'Обжитая')).toHaveCount(0);
  await card(page, 'Пустая').getByTestId('scene-menu').click();
  await page.getByTestId('scene-delete').click();
  await expect(card(page, 'Пустая')).toHaveCount(0);
});

test('an object deleted in the scene editor comes back with its settings', async ({ page }) => {
  const id = await campaign(page);
  await page.goto(`/workshop/campaigns/${encodeURIComponent(id)}?tab=scenes&scene_map=full&scene=full`);
  await page.locator('[data-testid="scene-board"] [data-x="3"][data-y="2"]').click();
  await page.getByTestId('object-delete').click();
  await expect(page.getByTestId('inspector-object')).toHaveCount(0);
  await page.getByTestId('scene-undo').click();
  await expect(page.getByTestId('inspector-object')).toBeVisible();
  const draft = await page.evaluate((k) => JSON.parse(sessionStorage.getItem(k) ?? '{}').data, `tb.campaign.draft.${id}`);
  expect(draft.scenes.find((s: { id: string }) => s.id === 'full').placements).toEqual([expect.objectContaining({ id: 'p1', hidden: true, cell: { x: 3, y: 2 } })]);
});
