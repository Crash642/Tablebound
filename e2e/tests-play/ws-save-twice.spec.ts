import { expect, test } from '@playwright/test';
import { publishCampaign } from './helpers';

/** A double click on «save the draft» is one save: no «changed elsewhere» about the author's own first click. */
test('Workshop: a double click saves the draft once', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'twice', { maxHeroes: 1 });
  const answers: number[] = [];
  page.on('response', (r) => { if (r.request().method() === 'PUT') answers.push(r.status()); });
  await page.route('**/api/v2/campaigns/*', async (r) => {
    if (r.request().method() === 'PUT') await new Promise((ok) => setTimeout(ok, 300));
    await r.continue().catch(() => undefined);
  });
  await page.goto(`/workshop/campaigns/${encodeURIComponent(camp.id)}`);
  await page.getByTestId('campaign-name').fill(`${camp.name} дважды`);
  await page.getByTestId('campaign-save').dblclick();
  await expect(page.getByTestId('campaign-save')).toBeDisabled();
  await page.waitForTimeout(700);
  expect(answers).toEqual([200]);
  await expect(page.locator('.ws-toast.err')).toHaveCount(0);
});
