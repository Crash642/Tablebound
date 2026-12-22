import { expect, test } from '@playwright/test';

/** «Back» in an editor with unsaved work asks its question once, and either answer leads out. */
for (const answer of ['discard', 'save'] as const) {
  test(`Back from an unsaved map: «${answer}» leaves the editor`, async ({ page }) => {
    const name = `Назад ${answer} ${Date.now().toString(36)}`;
    await page.goto('/workshop/maps');
    await page.getByTestId('map-create').first().click();
    await expect(page.getByTestId('map-editor')).toBeVisible();
    await page.getByTestId('map-tab-details').click();
    await page.getByTestId('map-name').fill(name);
    await page.goBack();
    await expect(page.getByTestId('leave-dialog')).toBeVisible();
    await page.getByTestId(`leave-${answer}`).click();
    await expect(page.getByTestId('map-editor')).toHaveCount(0);
    await expect(page.getByTestId('leave-dialog')).toHaveCount(0);
    expect(new URL(page.url()).pathname).toBe('/workshop/maps');
    const maps = (await (await page.request.get('/api/v2/maps')).json()) as { name: string }[];
    expect(maps.some((m) => m.name === name)).toBe(answer === 'save');
  });
}

test('Back from an unsaved campaign: «discard» leaves the editor and the draft stays as it was stored', async ({ page }) => {
  const tag = Date.now().toString(36), id = `camp.e2e_back_${tag}`;
  const campaign = { id, name: `Назад ${tag}`, premise: 'Завязка.', party: { min_heroes: 1, max_heroes: 2 }, scenes: [] };
  expect((await page.request.post('/api/v2/campaigns', { data: { campaign } })).status()).toBe(201);
  await page.goto('/workshop/campaigns');
  const tile = page.getByTestId('campaign-tile').filter({ hasText: campaign.name });
  await tile.getByTestId('campaign-open').click();
  await page.getByTestId('campaign-premise').fill('Другая завязка.');
  await page.goBack();
  await page.getByTestId('leave-discard').click();
  await expect(page.getByTestId('campaign-catalog')).toBeVisible();
  await expect(page.getByTestId('leave-dialog')).toHaveCount(0);
  await tile.getByTestId('campaign-open').click();
  await expect(page.getByTestId('campaign-premise')).toHaveValue('Завязка.');
});
