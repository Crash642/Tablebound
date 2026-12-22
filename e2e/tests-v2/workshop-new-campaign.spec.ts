import { expect, test } from '@playwright/test';

/** A campaign that was never stored is work like any other: the menu and «Back» ask, as they do for a map or a card. */
test('the creation card of a campaign asks before its text is thrown away', async ({ page }) => {
  const name = `Незаписанная ${Date.now().toString(36)}`, premise = 'Завязка, которую жалко потерять.';
  await page.goto('/workshop/campaigns');
  await page.getByTestId('campaign-create').click();
  await page.getByTestId('campaign-premise').fill(premise);
  await page.getByTestId('ws-section-maps').click();
  await expect(page.getByTestId('leave-dialog')).toBeVisible();
  // without a name it cannot be stored: the author stays with the text and sees what is missing
  await page.getByTestId('leave-save').click();
  await expect(page.getByTestId('leave-dialog')).toHaveCount(0);
  await expect(page.getByTestId('campaign-premise')).toHaveValue(premise);
  await expect(page.getByTestId('campaign-create-card')).toContainText('Назовите кампанию');
  await page.getByTestId('campaign-name').fill(name);
  await page.goBack();
  await expect(page.getByTestId('leave-dialog')).toBeVisible();
  await page.getByTestId('leave-stay').click();
  await expect(page.getByTestId('campaign-name')).toHaveValue(name);
  await page.getByTestId('ws-section-campaigns').click();
  await page.getByTestId('leave-save').click();
  await expect(page.getByTestId('campaign-tile').filter({ hasText: name })).toHaveCount(1);
  // the ordinary way on: created, and the workspace opens without a question
  await page.goto('/workshop/campaigns/new');
  await page.getByTestId('campaign-name').fill(`${name} два`);
  await page.getByTestId('campaign-create-next').click();
  await expect(page.getByTestId('campaign-workspace')).toBeVisible();
  await expect(page.getByTestId('leave-dialog')).toHaveCount(0);
});
