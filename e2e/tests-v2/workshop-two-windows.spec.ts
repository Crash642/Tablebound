import { expect, test, type Page } from '@playwright/test';

/** Two windows on one campaign: the refused window opens the campaign again and must be offered its own edits back. */
async function campaign(page: Page) {
  const tag = Date.now().toString(36), id = `camp.e2e_two_${tag}`;
  const body = { id, name: `Два окна ${tag}`, description: 'Описание.', premise: 'Завязка.', party: { min_heroes: 1, max_heroes: 2 }, scenes: [] };
  expect((await page.request.post('/api/v2/campaigns', { data: { campaign: body } })).status()).toBe(201);
  return id;
}

async function refused(page: Page, id: string) {
  const other = await page.context().newPage();
  const url = `/workshop/campaigns/${encodeURIComponent(id)}?tab=params`;
  await page.goto(url);
  await other.goto(url);
  await page.getByTestId('campaign-premise').fill('Моя длинная завязка.');
  await other.getByTestId('campaign-description').fill('Описание из другого окна.');
  await other.getByTestId('campaign-save').click();
  await expect(other.getByTestId('campaign-save')).toBeDisabled();
  await page.getByTestId('campaign-save').click();
  await expect(page.getByTestId('ws-toast')).toContainText('другом');
  page.once('dialog', (d) => d.accept());           // «leave the page?» of the browser itself
  await page.reload();
}

test('edits refused because of another window are offered back, and can be stored', async ({ page }) => {
  const id = await campaign(page);
  await refused(page, id);
  await expect(page.getByTestId('campaign-description')).toHaveValue('Описание из другого окна.');
  await page.getByTestId('stale-take').click();
  await expect(page.getByTestId('campaign-premise')).toHaveValue('Моя длинная завязка.');
  await page.getByTestId('campaign-save').click();
  await expect(page.getByTestId('campaign-save')).toBeDisabled();
  const stored = (await (await page.request.get(`/api/v2/campaigns/${encodeURIComponent(id)}`)).json()).campaign;
  expect(stored.premise).toBe('Моя длинная завязка.');
  await page.reload();
  await expect(page.getByTestId('campaign-premise')).toHaveValue('Моя длинная завязка.');
  await expect(page.getByTestId('draft-stale')).toHaveCount(0);
});

test('the author may keep what the other window stored', async ({ page }) => {
  const id = await campaign(page);
  await refused(page, id);
  await page.getByTestId('stale-drop').click();
  await expect(page.getByTestId('draft-stale')).toHaveCount(0);
  await expect(page.getByTestId('campaign-premise')).toHaveValue('Завязка.');
  await page.reload();
  await expect(page.getByTestId('campaign-premise')).toHaveValue('Завязка.');
  await expect(page.getByTestId('draft-stale')).toHaveCount(0);
});
