import { expect, test, type Page } from '@playwright/test';

/**
 * U02 (binding part): a missing entity is created in the ordinary editor from the campaign and bound
 * to the same draft on return; a world object with states, an interaction limited to a state and an
 * opening group — all typed inputs, validated by the real server. Settings: language switch, the
 * honest module state, the reused calibration flow.
 */
const SHOTS = process.env.UI_EVIDENCE_DIR;
const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: false });
};

test('U02: create a missing door from the campaign, it is placed in the same draft', async ({ page, request }) => {
  const stamp = Date.now() % 100000;
  // fixture through the public API: an opening group for the door, a map and a draft with one scene
  const key = await request.post('/api/v2/library/definitions', { data: { definition: {
    id: `e2e.key.${stamp}`, kind: 'world_object', name: `Ржавый ключ ${stamp}`, subtype: 'key', portable: true } } });
  expect(key.status()).toBe(201);
  const grp = await request.post('/api/v2/library/definitions', { data: { definition: {
    id: `e2e.keys.${stamp}`, kind: 'group', name: `Ключи склепа ${stamp}`, purpose: 'open', members: [`e2e.key.${stamp}`] } } });
  expect(grp.status()).toBe(201);
  const map = await request.post('/api/v2/maps', { data: { map: {
    id: `e2e.map.${stamp}`, name: `Коридор ${stamp}`, grid: { cols: 6, rows: 4, cell_px: 64 },
    blocked: ['......', '......', '......', '......'], points: [{ id: 'entry1', kind: 'entry', cell: { x: 0, y: 0 } }] } } });
  expect(map.status()).toBe(201);
  const camp = await request.post('/api/v2/campaigns', { data: { campaign: {
    id: `e2e.camp.${stamp}`, name: `Дверь в склеп ${stamp}`, premise: 'Проверка привязки.',
    scenes: [{ id: 'scene1', map_id: `e2e.map.${stamp}`, map_version: 1, name: 'Коридор', role: 'start' }],
    start_scene: 'scene1', start_point: 'entry1' } } });
  expect(camp.status()).toBe(201);

  await page.goto(`/workshop/campaigns/e2e.camp.${stamp}?tab=events`);
  await expect(page.getByTestId('campaign-workspace')).toBeVisible();
  await page.getByTestId('create-missing-entity').selectOption('world_object');
  await expect(page.getByTestId('create-card')).toBeVisible();
  await expect(page).toHaveURL(/return=/);

  await page.getByTestId('f-subtype').selectOption('door');
  await page.getByTestId('step-next').click(); // mechanics
  await page.getByTestId('step-next').click(); // describe
  await expect(page.getByTestId('step-describe')).toBeVisible();
  await expect(page.getByTestId('f-name')).not.toHaveValue(''); // «Дверь…» suggested by the server
  await page.getByTestId('f-name').fill(`Дверь склепа ${stamp}`);
  await page.getByTestId('step-next').click(); // states
  await expect(page.getByTestId('step-states')).toBeVisible();
  const states = page.getByLabel(/Состояния|States/).first();
  await states.fill('closed, open');
  await states.press('Enter');
  await page.getByTestId('add-interaction').click();
  const it = page.getByTestId('interactions').locator('.sub-card').first();
  await it.getByLabel(/Переводит в состояние|Changes state to/).selectOption('open');
  await it.getByLabel(/Открывающая группа|Opening group/).selectOption({ label: `Ключи склепа ${stamp}` });
  await it.getByRole('checkbox', { name: 'closed' }).check();
  await shot(page, 'u02-05-door-states');
  for (let i = 0; i < 4 && !(await page.getByTestId('step-review').isVisible()); i++) await page.getByTestId('step-next').click();
  await page.getByTestId('save-new').click();

  // back in the same campaign draft with the new door placed (pinned)
  await expect(page.getByTestId('campaign-workspace')).toBeVisible();
  await expect(page).toHaveURL(/tab=events/);
  await expect(page.getByTestId('ws-msg')).toBeVisible();
  await expect(page.getByTestId('placement')).toContainText(`Дверь склепа ${stamp}`);
  await expect(page.getByTestId('draft-state')).toContainText(/несохран|Unsaved/);
  // place it by pointing at the scene preview (6×4 grid drawn at 90 px per cell)
  await page.getByTestId('place-on-map').click();
  await page.getByTestId('scene-preview').click({ position: { x: 2.5 * 90, y: 1.5 * 90 } });
  await page.getByTestId('campaign-save').click();
  await expect(page.getByTestId('draft-state')).toContainText(/сохранён|saved/);
  await shot(page, 'u02-06-door-placed');

  // the stored definition really has the typed states/interaction
  const list = await (await request.get(`/api/v2/library/definitions?q=${encodeURIComponent(`Дверь склепа ${stamp}`)}`)).json();
  const door = await (await request.get(`/api/v2/library/definitions/${list.items[0].id}`)).json();
  expect(door.definition.states).toEqual(['default', 'closed', 'open']);
  expect(door.definition.interactions[0]).toMatchObject({ action: 'open', to_state: 'open', open_group: `e2e.keys.${stamp}`, from_states: ['closed'] });
  const stored = await (await request.get(`/api/v2/campaigns/e2e.camp.${stamp}`)).json();
  expect(stored.campaign.scenes[0].placements[0]).toMatchObject({ ref: list.items[0].id, pinned: true, cell: { x: 2, y: 1 } });

  // V9 (UI part): export the map package and import it back through the Workshop (dry run → import)
  const zip = await (await request.get(`/api/v2/maps/e2e.map.${stamp}/export`)).body();
  await page.goto('/workshop/maps');
  await page.getByTestId('import-toggle').click();
  await page.getByTestId('import-file').setInputFiles({ name: 'map.zip', mimeType: 'application/zip', buffer: zip });
  await expect(page.getByTestId('import-summary').or(page.getByTestId('import-conflicts'))).toBeVisible();
  await shot(page, 'v9-01-import-dry-run');
  if (await page.getByTestId('import-summary').isVisible()) {
    await page.getByTestId('import-commit').click();
    await expect(page.getByTestId('import-summary')).toHaveClass(/ok/);
  }
});

test('settings: language switch, honest modules, reused calibration', async ({ page }) => {
  await page.goto('/settings');
  await expect(page.getByTestId('settings-general')).toBeVisible();
  await page.getByTestId('language').selectOption('en');
  await expect(page.getByTestId('settings-tab-modules')).toHaveText('Modules');
  await page.getByTestId('settings-tab-modules').click();
  await expect(page.getByTestId('settings-modules')).toBeVisible();
  await expect(page.getByTestId('module-list')).toBeVisible();
  // honest statuses from GET /api/v2/modules (nothing configured in the test data dir)
  for (const id of ['llm', 'silero', 'qwen_voice']) await expect(page.getByTestId(`module-${id}`)).toBeVisible();
  await expect(page.getByTestId('module-llm')).toHaveAttribute('data-status', /not_installed|unavailable|installed/);
  await expect(page.getByTestId('hardware')).toBeVisible();
  await expect(page.getByTestId('modules-policy')).toBeVisible();
  await expect(page.getByTestId('settings-modules')).not.toContainText(/Install|Установить/);
  await shot(page, 'u13-01-modules');
  await page.getByTestId('settings-tab-general').click();
  await page.getByTestId('language').selectOption('ru');
  await expect(page.getByTestId('settings-tab-modules')).toHaveText('Модули');
  await page.getByTestId('settings-tab-projector').click();
  await expect(page.getByTestId('screens-browser')).toBeVisible(); // no pywebview in the browser: says so
  await expect(page.locator('.calibration-host')).toBeVisible({ timeout: 15_000 });
  await shot(page, 'u12-01-projector');
  await page.getByTestId('settings-tab-sound').click();   // D1: volumes live under «Звук»
  await page.getByTestId('vol-music').focus();
  await page.keyboard.press('ArrowLeft');
  await expect(page.getByTestId('settings-msg')).toBeVisible();
  const s = await (await page.request.get('/api/settings')).json();
  expect(s.audio.music).toBeLessThan(0.6);
});
