import { expect, test, type Page } from '@playwright/test';

/**
 * U02 / U04 basics through the real UI and the real /api/v2 store:
 * initial card → maps first → missing map created in the ordinary map editor and attached without
 * losing the draft → second scene + transition → automatic check (ERROR/WARNING, click opens the
 * scene) → publish only without errors → the published version appears in the launch catalog.
 */
const SHOTS = process.env.UI_EVIDENCE_DIR;
const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: false });
};

/** Click the centre of grid cell (x, y) of a 12×8 map with 64 px cells shown by the "fit" view. */
async function clickCell(page: Page, x: number, y: number) {
  const canvas = page.getByTestId('map-canvas');
  const b = (await canvas.boundingBox())!;
  const W = 12 * 64, H = 8 * 64;
  const z = Math.max(0.02, Math.min((b.width - 48) / W, (b.height - 48) / H));
  const tx = (b.width - W * z) / 2, ty = (b.height - H * z) / 2;
  await canvas.click({ position: { x: tx + (x + 0.5) * 64 * z, y: ty + (y + 0.5) * 64 * z } });
}

test('U02/U04: campaign draft → missing map → scenes and transition → check → publish → catalog', async ({ page }) => {
  const NAME = `Склеп испытаний ${Date.now() % 100000}`;
  await page.goto('/workshop/campaigns');
  await page.getByTestId('campaign-create').click();
  await page.getByTestId('campaign-name').fill(NAME);
  await page.getByTestId('campaign-description').fill('Короткая проверочная кампания.');
  await page.getByTestId('campaign-premise').fill('Герои спускаются в старый склеп.');
  await shot(page, 'u02-01-initial-card');
  await page.getByTestId('campaign-create-save').click();
  await expect(page.getByTestId('campaign-workspace')).toBeVisible();
  await expect(page).toHaveURL(/tab=scenes/);

  // an unsaved edit of the draft must survive the trip to the map editor
  await page.getByTestId('ws-tab-params').click();
  await page.getByTestId('campaign-premise').fill('Герои спускаются в старый склеп за реликвией.');
  await page.getByTestId('ws-tab-scenes').click();
  await page.getByTestId('create-missing-map').click();
  await expect(page.getByTestId('map-editor')).toBeVisible();
  await expect(page).toHaveURL(/return=/);

  await page.getByTestId('map-name').fill(`${NAME} — зал`);
  await page.getByTestId('tool-block').click();
  await clickCell(page, 5, 3);
  await clickCell(page, 5, 4);
  await page.getByTestId('tool-point').click();
  await page.getByTestId('point-entry').click();
  await clickCell(page, 1, 1);
  await page.getByTestId('point-spawn').click();
  await clickCell(page, 2, 1);
  await page.getByTestId('point-exit').click();
  await clickCell(page, 10, 6);
  await expect(page.getByTestId('point-list').locator('li')).toHaveCount(3);
  await shot(page, 'u02-02-map-editor');
  await page.getByTestId('map-save-return').click();

  // back in the same draft, the scene from the new map is attached
  await expect(page.getByTestId('campaign-workspace')).toBeVisible();
  await expect(page.getByTestId('scene-list')).toContainText(`${NAME} — зал`);
  await page.getByTestId('ws-tab-params').click();
  await expect(page.getByTestId('campaign-premise')).toHaveValue('Герои спускаются в старый склеп за реликвией.');
  await page.getByTestId('ws-tab-scenes').click();
  await expect(page.getByTestId('scene-start')).toBeChecked();
  await expect(page.getByTestId('start-point')).not.toHaveValue('');
  await page.getByTestId('campaign-save').click();
  await expect(page.getByTestId('draft-state')).toContainText(/сохранён|saved/);
  await shot(page, 'u02-03-scene-attached');

  // U04: the automatic check of an incomplete draft
  await page.getByTestId('ws-tab-check').click();
  await page.getByTestId('validate').click();
  // the check runs the full reachability proof on the server: on a busy machine it may take more than a few seconds
  await expect(page.getByTestId('issues').or(page.locator('.notice.ok'))).toBeVisible({ timeout: 20_000 });
  const firstErrors = Number((await page.getByTestId('error-count').innerText()).match(/\d+/)?.[0] ?? '0');
  expect(firstErrors).toBeGreaterThan(0); // one scene, no terminal outcome: a proven dead end
  await expect(page.getByTestId('publish')).toBeDisabled();
  await shot(page, 'u04-01-check-first');
  await page.getByTestId('issue-open').first().click(); // the issue names scene1: the click opens it
  await expect(page).toHaveURL(/tab=scenes/);
  await expect(page).toHaveURL(/scene=scene1/);
  await expect(page.getByTestId('scene-card')).toBeVisible();

  // second scene from the same map, terminal victory, transition exit -> entry
  await page.getByTestId('pick-map').selectOption({ label: `${NAME} — зал (12×8)` });
  await page.getByTestId('add-scene').click();
  await expect(page.getByTestId('scene-list').locator('li')).toHaveCount(2);
  await page.getByTestId('scene-name').fill('Выход из склепа');
  await page.getByTestId('scene-role').selectOption('terminal');
  await page.getByTestId('scene-outcome').selectOption('victory');
  await page.getByTestId('scene-list').getByRole('button', { name: `${NAME} — зал` }).click();
  await page.getByTestId('add-transition').click();
  await expect(page.getByTestId('transition')).toHaveCount(1);
  await page.getByTestId('to-scene').selectOption({ label: 'Выход из склепа' });
  await expect(page.getByTestId('from-point')).toHaveValue(/exit/);
  await expect(page.getByTestId('to-point')).toHaveValue(/entry/);
  await shot(page, 'u02-04-transition');

  await page.getByTestId('ws-tab-check').click();
  await page.getByTestId('validate').click(); // saves the draft first
  await expect(page.getByTestId('draft-state')).toContainText(/сохранён|saved/);
  await expect(page.getByTestId('error-count')).toBeVisible();
  const errors = Number((await page.getByTestId('error-count').innerText()).match(/\d+/)?.[0] ?? '0');
  await shot(page, 'u04-02-check-complete');
  test.info().annotations.push({ type: 'validation', description: `errors after completing: ${errors} (first check: ${firstErrors})` });
  expect(errors).toBe(0);
  await expect(page.getByTestId('publish')).toBeEnabled();
  await page.getByTestId('publish').click();
  await expect(page.getByTestId('published')).toBeVisible();
  await shot(page, 'u04-03-published');

  // optional debug launch from the current draft: needs the party rules (allowed classes) for test heroes
  await expect(page.getByTestId('test-needs-party')).toBeVisible();
  await page.getByTestId('ws-tab-params').click();
  const classSelect = page.getByTestId('party-classes').locator('select');
  const firstClass = await classSelect.locator('option').nth(1).getAttribute('value');
  await classSelect.selectOption(firstClass!);
  await page.getByTestId('campaign-save').click();
  await expect(page.getByTestId('draft-state')).toContainText(/сохранён|saved/);
  await page.getByTestId('ws-tab-check').click();
  await expect(page.getByTestId('test-heroes')).toBeVisible();
  await shot(page, 'u04-04-test-heroes');
  // a hidden test version (never saved, never listed) started with the test hero → /game
  await page.getByTestId('test-launch').click();
  await expect(page).toHaveURL(/\/game\?playthrough=[0-9a-f]+$/);
  const pid = new URL(page.url()).searchParams.get('playthrough');
  // the started test playthrough (the GM screen itself belongs to PLAY-UI: see report — view.names shape)
  const st = await (await page.request.get(`/api/v2/playthroughs/${pid}/state`)).json();
  expect(st.test).toBe(true);
  expect(JSON.stringify(st.state)).toContain('"started":true');
  await shot(page, 'u04-05-test-from-draft-game-route');
  const plays = await (await page.request.get('/api/v2/playthroughs')).json();
  expect(plays.some((p: { id: string }) => p.id === pid)).toBe(false); // test playthroughs are not in the normal list
  const saves = await (await page.request.get('/api/v2/saves')).json();
  expect(saves.some((x: { campaign_name: string }) => x.campaign_name === NAME)).toBe(false);

  // the published version is in the launch catalog; the draft is not a separate entry
  await page.goto('/');
  await page.getByTestId('menu-start').click();
  await page.getByTestId('mode-campaign').click();   // 0.3.0: a campaign first, then with/without a GM
  await page.getByTestId('mode-no_gm').click();   // D21: alone on this PC is a device choice of "without a GM"
  await expect(page.getByTestId('catalog-list')).toContainText(NAME);
  await expect(page.getByTestId('catalog-list').locator('li', { hasText: NAME })).toHaveCount(1); // the hidden test version is not listed
  await shot(page, 'u07-01-catalog');
});
