import { expect, test, type Page } from '@playwright/test';

/**
 * CONTRACT: story points on the map of a concrete campaign scene (D4 v3, task §6 U24/U25) through the real UI and
 * the real /api/v2 store. The old disabled «tool-story» is gone: the scene instance editor has an enabled
 * «Сюжетная точка» tool; a click on a passable cell creates a NarrativePoint with its own text in campaign.texts.
 * A library map's optional story point is COPIED into a scene when the map is attached; editing the copy does not
 * change the library map (the template and the scenes are independent).
 */
const SHOTS = process.env.UI_EVIDENCE_DIR;
const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: false });
};
const cell = (page: Page, board: string, x: number, y: number) => page.locator(`[data-testid="${board}"] [data-x="${x}"][data-y="${y}"]`);

test('contract: a story point is created by a click on the scene map, stored with its own text, listed in the links', async ({ page }) => {
  const sfx = Date.now() % 100000;
  const mapId = `map.e2e_points_${sfx}`;
  const cid = `camp.e2e_points_${sfx}`;
  const map = {
    id: mapId, name: `Двор ${sfx}`, grid: { cols: 10, rows: 6, cell_px: 64 }, blocked: ['..........', '..........', '....#.....', '..........', '..........', '..........'],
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
  await page.getByTestId('new-story-point').click();
  await expect(page.getByTestId('scene-map-editor')).toBeVisible();
  await expect(page).toHaveURL(/scene_map=yard/);
  // the tool is enabled and armed (no disabled placeholder any more)
  await expect(page.getByTestId('tool-narration')).toBeEnabled();
  await expect(page.getByTestId('tool-narration')).toHaveAttribute('aria-pressed', 'true');
  // geometry is not edited in the instance
  for (const tool of ['block', 'unblock', 'zone', 'clearzone', 'entry', 'exit']) await expect(page.getByTestId(`tool-${tool}`)).toHaveCount(0);
  await expect(page.getByTestId('geometry-note')).toBeVisible();
  // the instance editor fits the window: no outer scrolling in two axes (inner scroll is fine)
  for (const [width, height] of [[1366, 768], [1280, 720], [1920, 1080]]) {
    await page.setViewportSize({ width, height });
    await expect.poll(() => page.evaluate(() => {
      const m = document.querySelector('[data-testid="ws-main"]')!, d = document.scrollingElement!;
      return m.scrollHeight <= m.clientHeight + 1 && m.scrollWidth <= m.clientWidth + 1 && d.scrollHeight <= d.clientHeight + 1 && d.scrollWidth <= d.clientWidth + 1;
    })).toBe(true);
  }
  await page.setViewportSize({ width: 1366, height: 768 });

  // a blocked cell is refused, a passable one makes the point
  await cell(page, 'scene-board', 4, 2).click();
  await expect(page.getByTestId('ws-toast')).toBeVisible();
  await expect(page.getByTestId('story-card')).toHaveCount(0);
  await cell(page, 'scene-board', 3, 2).click();
  await expect(page.getByTestId('story-card')).toBeVisible();
  await page.getByTestId('sp-name').fill('Шёпот у колодца');
  await page.getByTestId('sp-text').fill('Из колодца доносится тихий шёпот.');
  await page.getByTestId('sp-who').selectOption('n');
  await page.getByTestId('sp-n').fill('2');
  await page.getByTestId('sp-repeat').selectOption('always');
  await page.getByTestId('sp-w').fill('2');
  await expect(page.getByTestId('story-list-point')).toHaveCount(1);
  await shot(page, 'd4-story-point');
  await page.getByTestId('scene-save').click();
  await expect(page.getByTestId('scene-save')).toBeDisabled();

  const stored = await (await page.request.get(`/api/v2/campaigns/${encodeURIComponent(cid)}`)).json();
  const point = stored.campaign.scenes[0].narrative[0];
  expect(point).toMatchObject({ name: 'Шёпот у колодца', who: 'n', n: 2, repeat: true, area: [{ x: 3, y: 2, w: 2, h: 1 }] });
  expect(point.text_id).toMatch(/^[a-z0-9_.-]+$/);
  expect(stored.campaign.texts[point.text_id]).toBe('Из колодца доносится тихий шёпот.');

  // back to the workspace tab it came from; the points tab and the links overview list it
  await page.getByTestId('ws-back').click();
  await expect(page).toHaveURL(/tab=points/);
  await expect(page.getByTestId('narrative')).toContainText('Шёпот у колодца');
  await page.getByTestId('ws-tab-links').click();
  await expect(page.getByTestId('points-overview')).toContainText('Шёпот у колодца');

  // moving and deleting work on the same point; deleting removes its text too
  await page.getByTestId('ws-tab-points').click();
  await page.getByTestId('point-edit').click();
  await expect(page.getByTestId('story-card')).toBeVisible();
  await page.getByTestId('sp-move').click();
  await cell(page, 'scene-board', 6, 4).click();
  await page.getByTestId('story-list-point').click();
  await expect(page.getByTestId('story-card')).toContainText('7, 5');
  await page.getByTestId('sp-delete').click();
  await expect(page.getByTestId('story-list-point')).toHaveCount(0);
  // leaving with unsaved changes asks inside the app; «back without saving» keeps the stored point
  await page.getByTestId('ws-back').click();
  await expect(page.getByTestId('leave-dialog')).toBeVisible();
  await shot(page, 'd4-scene-back-dirty');
  await page.getByTestId('leave-discard').click();
  await expect(page.getByTestId('narrative')).toHaveCount(1);
  await expect(page.getByTestId('campaign-save')).toBeDisabled();
});

test('a step back pressed right after «Save» waits for the answer instead of asking about unsaved changes', async ({ page }) => {
  const sfx = Date.now() % 100000, mapId = `map.e2e_quick_${sfx}`, cid = `camp.e2e_quick_${sfx}`;
  const map = { id: mapId, name: `Двор ${sfx}`, grid: { cols: 10, rows: 6, cell_px: 64 }, blocked: Array(6).fill('..........'), points: [{ id: 'in', kind: 'entry', cell: { x: 0, y: 0 } }] };
  expect((await page.request.post('/api/v2/maps', { data: { map } })).status()).toBe(201);
  const campaign = {
    id: cid, name: `Быстро назад ${sfx}`, premise: 'Сохранить и сразу назад', party: { min_heroes: 1, max_heroes: 2 },
    scenes: [{ id: 'yard', map_id: mapId, map_version: 1, name: 'Двор', role: 'start', placements: [] }], start_scene: 'yard', start_point: 'in',
  };
  expect((await page.request.post('/api/v2/campaigns', { data: { campaign } })).status()).toBe(201);
  let refuse = false;
  await page.route(`**/api/v2/campaigns/${encodeURIComponent(cid)}*`, async (r) => {          // a slow answer of the program itself
    if (r.request().method() !== 'PUT') return r.continue();
    const answer = refuse ? null : await r.fetch();
    await new Promise((ok) => setTimeout(ok, 700));
    await (answer ? r.fulfill({ response: answer }) : r.abort());
  });
  const point = async (x: number, name: string) => {
    await page.getByTestId('new-story-point').click();
    await cell(page, 'scene-board', x, 2).click();
    await page.getByTestId('sp-name').fill(name);
    await page.getByTestId('sp-text').fill('Тихо.');
    await page.getByTestId('scene-save').click();
    await page.getByTestId('ws-back').click();
  };
  await page.goto(`/workshop/campaigns/${encodeURIComponent(cid)}?tab=points`);
  await point(3, 'Первая');
  await expect(page.getByTestId('narrative')).toContainText('Первая');                        // back by itself, nothing asked
  await expect(page.getByTestId('leave-dialog')).toHaveCount(0);
  // the save did not get through: the question is asked after all, the text is still here
  refuse = true;
  await point(5, 'Вторая');
  await expect(page.getByTestId('leave-dialog')).toBeVisible();
  await page.getByTestId('leave-stay').click();
  await expect(page.getByTestId('sp-name')).toHaveValue('Вторая');
});

test('contract: a library map story point is copied into the new scene; the copy and the template are independent', async ({ page }) => {
  const sfx = Date.now() % 100000;
  const mapId = `map.e2e_tpl_${sfx}`;
  const cid = `camp.e2e_tpl_${sfx}`;
  const map = {
    id: mapId, name: `Мельница ${sfx}`, grid: { cols: 8, rows: 5, cell_px: 64 }, blocked: Array(5).fill('........'),
    points: [{ id: 'in', kind: 'entry', cell: { x: 0, y: 0 } }, { id: 'out', kind: 'exit', cell: { x: 7, y: 4 } }],
    story_points: [{ id: 'story1', name: 'Скрип колеса', text: 'Колесо мельницы скрипит само по себе.', area: [{ x: 2, y: 2, w: 1, h: 1 }], who: 'all', n: 1, repeat: false }],
  };
  expect((await page.request.post('/api/v2/maps', { data: { map } })).status()).toBe(201);
  const campaign = { id: cid, name: `Копия точки ${sfx}`, premise: 'Шаблон и сцена независимы.', scenes: [] };
  expect((await page.request.post('/api/v2/campaigns', { data: { campaign } })).status()).toBe(201);

  await page.goto(`/workshop/campaigns/${encodeURIComponent(cid)}?tab=scenes`);
  await page.getByTestId('add-map').click();
  await expect(page.getByTestId('add-map-dialog')).toBeVisible();
  const row = page.getByTestId('add-map-row').filter({ hasText: `Мельница ${sfx}` });
  await expect(row).toContainText(/1/);
  await row.getByTestId('add-map-pick').click();
  await expect(page.getByTestId('scene-item')).toHaveCount(1);
  await page.getByTestId('campaign-save').click();
  await expect(page.getByTestId('campaign-save')).toBeDisabled();

  let stored = await (await page.request.get(`/api/v2/campaigns/${encodeURIComponent(cid)}`)).json();
  const copy = stored.campaign.scenes[0].narrative[0];
  expect(copy).toMatchObject({ name: 'Скрип колеса', who: 'all', repeat: false, area: [{ x: 2, y: 2, w: 1, h: 1 }] });
  expect(stored.campaign.texts[copy.text_id]).toBe('Колесо мельницы скрипит само по себе.');

  // edit the scene copy in the instance editor
  await page.getByTestId('edit-scene-map').click();
  await expect(page.getByTestId('scene-map-editor')).toBeVisible();
  await page.getByTestId('story-list-point').click();
  await page.getByTestId('sp-name').fill('Скрип колеса (кампания)');
  await page.getByTestId('sp-text').fill('Только в этой кампании колесо молчит.');
  await page.getByTestId('scene-save').click();
  // the button is also disabled while the save is on its way: wait for what the server keeps, not for the button
  await expect.poll(async () => {
    stored = await (await page.request.get(`/api/v2/campaigns/${encodeURIComponent(cid)}`)).json();
    return stored.campaign.scenes[0].narrative[0].name;
  }).toBe('Скрип колеса (кампания)');
  expect(stored.campaign.texts[copy.text_id]).toBe('Только в этой кампании колесо молчит.');
  const lib = await (await page.request.get(`/api/v2/maps/${encodeURIComponent(mapId)}`)).json();
  const tpl = (lib.map ?? lib).story_points[0];
  expect(tpl).toMatchObject({ name: 'Скрип колеса', text: 'Колесо мельницы скрипит само по себе.' });
});
