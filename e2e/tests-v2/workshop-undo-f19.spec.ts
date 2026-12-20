import { expect, test, type Page } from '@playwright/test';

/**
 * F19 (re-audit of 5b9ff77) through the real editors. The audit's path: a new map, a story point, name «Старая карта»,
 * grid off confirmed, then the name «Новое название» and tags «лес, тайна» typed and the field left; the undo button
 * says «Отменить: Выключить сетку». Before: the grid came back, the name went back to «Старая карта» and both tags
 * vanished. Now only the grid operation is reverted; the later name and tags stay — also after saving and reopening.
 * The scene editor: a deleted story point comes back, a later rename of another point stays.
 */
const cell = (page: Page, x: number, y: number) => page.locator(`[data-testid="map-board"] [data-x="${x}"][data-y="${y}"]`);

test('F19: undo «grid off» keeps the name and tags typed afterwards (map editor), saved and reopened', async ({ page }) => {
  await page.goto('/workshop/maps/new');
  await expect(page.getByTestId('map-editor')).toBeVisible();
  await page.getByTestId('tool-narration').click();
  await cell(page, 5, 5).click();
  await page.getByTestId('sp-name').fill('Колодец');
  await page.getByTestId('sp-text').fill('Из колодца тянет холодом.');
  await page.getByTestId('map-tab-details').click();
  await page.getByTestId('map-name').fill('Старая карта');
  await page.getByTestId('grid-on').click();
  await page.getByTestId('loss-confirm').click();
  await expect(page.getByTestId('grid-on')).not.toBeChecked();
  // later, independent edits: the name (typed), the tags (typed, then the field is left)
  await page.getByTestId('map-name').fill('Новое название');
  const tags = page.getByTestId('map-tags');
  await tags.click();
  await tags.pressSequentially('лес, тайна');
  await page.getByTestId('map-name').click();           // blur
  await expect(page.getByTestId('map-undo')).toHaveAttribute('title', /Выключить сетку/);
  await page.screenshot({ path: test.info().outputPath('f19-before-undo.png') });
  await page.getByTestId('map-undo').click();
  await page.screenshot({ path: test.info().outputPath('f19-after-undo.png') });
  await expect(page.getByTestId('grid-on')).toBeChecked();
  await expect(page.getByTestId('map-name')).toHaveValue('Новое название');
  await expect(tags).toHaveValue('лес, тайна');
  await page.getByTestId('map-tab-layout').click();
  await expect(page.getByTestId('story-list').locator('[data-unplaced="0"]')).toHaveCount(1);
  // save and reopen: the same
  await page.getByTestId('map-save').click();
  await expect(page).toHaveURL(/\/workshop\/maps\/map\./);
  const id = decodeURIComponent(new URL(page.url()).pathname.split('/').pop()!);
  const stored = await (await page.request.get(`/api/v2/maps/${encodeURIComponent(id)}`)).json();
  const m = stored.map ?? stored;
  expect(m.name).toBe('Новое название');
  expect(m.tags).toEqual(['лес', 'тайна']);
  expect(m.grid).not.toBeNull();
  expect(m.story_points[0].area.length).toBe(1);
  await page.goto(`/workshop/maps/${encodeURIComponent(id)}`);
  await page.getByTestId('map-tab-details').click();
  await expect(page.getByTestId('map-name')).toHaveValue('Новое название');
  await expect(page.getByTestId('grid-on')).toBeChecked();
});

test('F19: Ctrl+Z after a later rename keeps the rename (map editor)', async ({ page }) => {
  await page.goto('/workshop/maps/new');
  await page.getByTestId('tool-narration').click();
  await cell(page, 3, 3).click();
  await page.getByTestId('sp-name').fill('Пень');
  await page.getByTestId('map-tab-details').click();
  await page.getByTestId('map-name').fill('А');
  await page.getByTestId('grid-on').click();
  await page.getByTestId('loss-confirm').click();
  await page.getByTestId('map-name').fill('Б');
  await page.getByTestId('map-details').click({ position: { x: 5, y: 5 } });
  await page.keyboard.press('Control+z');
  await expect(page.getByTestId('grid-on')).toBeChecked();
  await expect(page.getByTestId('map-name')).toHaveValue('Б');
});

test('F19: in the scene editor a deleted point comes back and a later rename of another point stays', async ({ page }) => {
  const sfx = Date.now() % 100000;
  const mapId = `map.e2e_f19_${sfx}`, cid = `camp.e2e_f19_${sfx}`;
  const map = { id: mapId, name: `Двор ${sfx}`, grid: { cols: 8, rows: 6, cell_px: 64 }, blocked: Array.from({ length: 6 }, () => '........'),
    points: [{ id: 'in', kind: 'entry', cell: { x: 0, y: 0 } }] };
  expect((await page.request.post('/api/v2/maps', { data: { map } })).status()).toBe(201);
  const campaign = { id: cid, name: `Отмена ${sfx}`, premise: 'Проверка отмены', party: { min_heroes: 1, max_heroes: 2 },
    scenes: [{ id: 'yard', map_id: mapId, map_version: 1, name: 'Двор', role: 'start', placements: [] }], start_scene: 'yard', start_point: 'in' };
  expect((await page.request.post('/api/v2/campaigns', { data: { campaign } })).status()).toBe(201);
  await page.goto(`/workshop/campaigns/${encodeURIComponent(cid)}?tab=points`);
  await page.getByTestId('new-story-point').click();
  await expect(page.getByTestId('scene-map-editor')).toBeVisible();
  const board = (x: number, y: number) => page.locator(`[data-testid="scene-board"] [data-x="${x}"][data-y="${y}"]`);
  await board(3, 2).click();
  await page.getByTestId('sp-name').fill('Колесо');
  await page.getByTestId('tool-narration').click().catch(() => undefined);
  await board(5, 4).click();
  await page.getByTestId('sp-name').fill('Мельница');
  await expect(page.getByTestId('story-list-point')).toHaveCount(2);
  // delete «Колесо»
  await page.getByTestId('story-list-point').filter({ hasText: 'Колесо' }).click();
  await page.getByTestId('sp-delete').click();
  await expect(page.getByTestId('story-list-point')).toHaveCount(1);
  // a later edit of the other point (into another nested card and back)
  await page.getByTestId('story-list-point').filter({ hasText: 'Мельница' }).click();
  await page.getByTestId('sp-name').fill('Мельница у реки');
  await page.getByTestId('sp-name').blur();
  await expect(page.getByTestId('scene-undo')).toHaveAttribute('title', /Колесо/);
  await page.getByTestId('scene-undo').click();
  await expect(page.getByTestId('story-list-point')).toHaveCount(2);
  await expect(page.getByTestId('story-list-point').filter({ hasText: 'Колесо' })).toHaveCount(1);
  await expect(page.getByTestId('story-list-point').filter({ hasText: 'Мельница у реки' })).toHaveCount(1);
});
