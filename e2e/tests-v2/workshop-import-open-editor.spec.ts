import { expect, test } from '@playwright/test';

/** «Импорт данных» is in the sidebar of every editor: a package brought in from there must not empty the open one. */
test('an import from the sidebar leaves the unsaved map as it was', async ({ page }) => {
  const maps = (await (await page.request.get('/api/v2/maps')).json()) as { id: string }[];
  const zip = await (await page.request.get(`/api/v2/maps/${encodeURIComponent(maps[0].id)}/export`)).body();
  await page.goto('/workshop/maps/new');
  await page.locator('[data-testid="map-board"] [data-x="2"][data-y="2"]').click();
  await page.getByTestId('map-tab-details').click();
  await page.getByTestId('map-name').fill('Карта, которую рисуют');
  await page.getByTestId('ws-import').click();
  await page.getByTestId('import-file').setInputFiles({ name: 'friend.zip', mimeType: 'application/zip', buffer: zip });
  await page.getByTestId('import-commit').click();
  await expect(page.getByTestId('import-commit')).toHaveCount(0);
  await expect(page.getByTestId('import-summary')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('transfer-import')).toHaveCount(0);
  await expect(page.getByTestId('map-name')).toHaveValue('Карта, которую рисуют');
  await expect(page.getByTestId('ws-save-status')).toContainText('Есть несохранённые');
});
