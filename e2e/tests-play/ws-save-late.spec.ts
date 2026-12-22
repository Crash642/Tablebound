import { expect, test } from '@playwright/test';
import { publishCampaign } from './helpers';

/** The author goes on writing while the draft is being saved: that part is not stored yet, and the Workshop knows it. */
test('Workshop: words typed during a save stay an unsaved change', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'late', { maxHeroes: 1 });
  await page.route('**/api/v2/campaigns/*', async (r) => {
    if (r.request().method() === 'PUT') await new Promise((ok) => setTimeout(ok, 500));
    await r.continue().catch(() => undefined);
  });
  await page.goto(`/workshop/campaigns/${encodeURIComponent(camp.id)}`);
  const name = page.getByTestId('campaign-name'), save = page.getByTestId('campaign-save');
  await name.fill(`${camp.name} один`);
  await save.click();
  await name.fill(`${camp.name} один и два`);
  await expect(page.getByTestId('ws-toast')).toBeVisible();
  await expect(save, 'the rest can be saved').toBeEnabled();
  await page.getByTestId('ws-to-menu').click();
  await expect(page.getByTestId('leave-save'), 'leaving asks about it').toBeVisible();
  await page.getByTestId('leave-stay').click();
  await save.click();
  await expect(save).toBeDisabled();
  expect((await (await request.get(`/api/v2/campaigns/${camp.id}`)).json()).campaign.name).toBe(`${camp.name} один и два`);
});
