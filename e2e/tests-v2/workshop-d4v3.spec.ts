import { expect, test, type Page } from '@playwright/test';

/**
 * D4 v3 Workshop through the real UI and the real /api/v2 store:
 * - map editor: tool column with hints, legend, cell inspector, random filling with a layout number
 *   (same number = same map, reroll changes it, clearing drops only the unpinned layer);
 * - an unsaved draft is never lost silently: leaving opens the in-app question (stay / discard / save);
 * - a story point is created on the scene map of the campaign by a click, with its own name and text.
 */
const SHOTS = process.env.UI_EVIDENCE_DIR;
const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: false });
};

async function clickCell(page: Page, x: number, y: number, cols = 12, rows = 8) {
  const canvas = page.getByTestId('map-canvas');
  const b = (await canvas.boundingBox())!;
  const W = cols * 64, H = rows * 64;
  const z = Math.max(0.02, Math.min((b.width - 48) / W, (b.height - 48) / H));
  const tx = (b.width - W * z) / 2, ty = (b.height - H * z) / 2;
  await canvas.click({ position: { x: tx + (x + 0.5) * 64 * z, y: ty + (y + 0.5) * 64 * z } });
}

test('map editor v3: tools with hints, legend, inspector, seeded random filling', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/workshop/maps/new');
  await expect(page.getByTestId('map-editor')).toBeVisible();
  await expect(page.getByTestId('map-legend')).toBeVisible();
  await page.getByTestId('map-name').fill(`Склад ${Date.now() % 100000}`);

  await page.getByTestId('tool-block').click();
  await expect(page.getByTestId('tool-hint')).toContainText(/нельзя|cannot|nobody/i);
  await clickCell(page, 4, 4);
  await page.getByTestId('tool-select').click();
  await clickCell(page, 4, 4);
  await expect(page.getByTestId('map-inspector')).toContainText(/запрещена|blocked/i);
  await expect(page.getByTestId('tool-story')).toBeDisabled();   // story points live on campaign scene maps

  // random filling: a group from the library, layout number 5, then the same number again
  const group = page.getByTestId('fill-group');
  const first = await group.locator('option').nth(1).getAttribute('value');
  await group.selectOption(first!);
  await page.getByTestId('fill-count').fill('3');
  await page.getByTestId('fill-seed').fill('5');
  await page.getByTestId('fill-run').click();
  await expect(page.getByTestId('fill-note').or(page.getByTestId('fill-problems')).first()).toBeVisible();
  const objectsA = await page.getByTestId('object-list').locator('li').allInnerTexts();
  await page.getByTestId('fill-run').click();
  await expect.poll(async () => page.getByTestId('object-list').locator('li').allInnerTexts()).toEqual(objectsA);
  await shot(page, 'd4-map-random-fill');
  if (objectsA.length) {
    await page.getByTestId('fill-reroll').click();
    await expect(page.getByTestId('fill-seed')).toHaveValue('6');
    await page.getByTestId('fill-clear').click();
    await expect(page.getByTestId('object-list').locator('li')).toHaveCount(0);
  } else {
    await expect(page.getByTestId('fill-problems')).not.toBeEmpty();   // a refusal is explained, not silent
  }

  // leaving an unsaved map asks inside the app; «stay» keeps the draft, «discard» leaves
  await expect(page.getByTestId('map-state')).toContainText(/несохран|не сохран|unsaved/i);
  await page.getByTestId('ws-section-content').click();
  await expect(page.getByTestId('leave-dialog')).toBeVisible();
  await shot(page, 'd4-leave-dialog');
  await page.getByTestId('leave-stay').click();
  await expect(page.getByTestId('map-editor')).toBeVisible();
  await page.getByTestId('ws-section-content').click();
  await page.getByTestId('leave-discard').click();
  await expect(page).toHaveURL(/\/workshop\/content/);
});

test('campaign v3: tabs, a story point created by a click on the scene map with its own text', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const sfx = Date.now() % 100000;
  const mapId = `map.e2e_points_${sfx}`;
  const cid = `camp.e2e_points_${sfx}`;
  const map = {
    id: mapId, name: `Двор ${sfx}`, grid: { cols: 10, rows: 6, cell_px: 64 }, blocked: Array(6).fill('.'.repeat(10)),
    points: [{ id: 'in', kind: 'entry', cell: { x: 0, y: 0 } }],
  };
  expect((await page.request.post('/api/v2/maps', { data: { map } })).status()).toBe(201);
  const campaign = {
    id: cid, name: `Точки ${sfx}`, premise: 'Проверка точек рассказа', party: { min_heroes: 1, max_heroes: 2 },
    scenes: [{ id: 'yard', map_id: mapId, map_version: 1, name: 'Двор', role: 'start', placements: [] }],
    start_scene: 'yard', start_point: 'in',
  };
  expect((await page.request.post('/api/v2/campaigns', { data: { campaign } })).status()).toBe(201);

  await page.goto(`/workshop/campaigns/${encodeURIComponent(cid)}?tab=points`);
  for (const tab of ['params', 'scenes', 'story', 'links', 'points', 'check']) await expect(page.getByTestId(`ws-tab-${tab}`)).toBeVisible();
  await page.getByTestId('mode-story').click();
  const canvas = page.getByTestId('scene-preview');
  const b = (await canvas.boundingBox())!;
  await canvas.click({ position: { x: (3.5 / 10) * b.width, y: (2.5 / 6) * b.height } });
  await expect(page.getByTestId('narrative')).toHaveCount(1);
  await page.getByTestId('point-name').fill('Шёпот у колодца');
  await page.getByTestId('point-text').fill('Из колодца доносится тихий шёпот.');
  await page.getByTestId('point-who').selectOption('all');
  await shot(page, 'd4-story-point');
  await page.getByTestId('campaign-save').click();
  await expect(page.getByTestId('draft-state')).toContainText(/сохранён|saved/);

  const stored = await (await page.request.get(`/api/v2/campaigns/${encodeURIComponent(cid)}`)).json();
  const point = stored.campaign.scenes[0].narrative[0];
  expect(point.name).toBe('Шёпот у колодца');
  expect(point.who).toBe('all');
  expect(point.area[0]).toMatchObject({ x: 3, y: 2, w: 1, h: 1 });
  expect(stored.campaign.texts[point.text_id]).toBe('Из колодца доносится тихий шёпот.');

  // the links tab lists it and leads back to the scene with the point
  await page.getByTestId('ws-tab-links').click();
  await expect(page.getByTestId('points-overview')).toContainText('Шёпот у колодца');
});
