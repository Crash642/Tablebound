import { expect, test } from '@playwright/test';
import { publishCampaign } from './helpers';

/** The import window always speaks about the package whose name it shows: a late answer about the one picked before it
 * is dropped, and its conflicts go with it. */
test('Workshop import: the preview belongs to the package picked last', async ({ page, request }) => {
  const zip = async (tag: string) => {
    const camp = await publishCampaign(request, tag, { maxHeroes: 1 });
    const r = await request.get(`/api/v2/campaigns/${camp.id}/export`);
    expect(r.status()).toBe(200);
    return { ...camp, file: { name: `${tag}.zip`, mimeType: 'application/zip', buffer: await r.body() } };
  };
  const slow = await zip('impslow'), quick = await zip('impquick');
  let first = true;
  await page.route('**/api/v2/import', async (r) => {
    const late = first;
    first = false;
    if (late) await new Promise((ok) => setTimeout(ok, 1200));
    await r.continue().catch(() => undefined);
  });
  await page.goto('/workshop/campaigns');
  await page.getByTestId('ws-import').click();
  const panel = page.getByTestId('import-panel');
  const late = page.waitForResponse((r) => r.url().endsWith('/api/v2/import') && (r.request().postDataBuffer()?.includes('impslow.zip') ?? false));
  await page.getByTestId('import-file').setInputFiles(slow.file);
  await page.getByTestId('import-file').setInputFiles(quick.file);
  await expect(panel).toContainText(quick.name);
  await late;
  await page.waitForTimeout(200);
  await expect(panel).toContainText(quick.name);
  await expect(panel).not.toContainText(slow.name);
  // both campaigns are already here, so the package conflicts; a file that is no package shows only its own error
  await page.getByTestId('import-file').setInputFiles({ name: 'holiday.zip', mimeType: 'application/zip', buffer: Buffer.from('not a package') });
  await expect(panel.getByRole('alert')).toBeVisible();
  await expect(panel).not.toContainText(quick.name);
});
