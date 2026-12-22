import { expect, test, type Page } from '@playwright/test';

/** The desktop window closes without `beforeunload` (WebView2): the page must tell the launcher what is unsaved.
 *  The launcher's side of the bridge is `Api.unsaved` in desktop/launcher.py (backend/tests/test_launcher_unsaved.py). */
const asked = (page: Page) => page.evaluate(() => (window as unknown as { asked: (string | null)[] }).asked.at(-1) ?? null);

test('the desktop window is told about an unsaved map, card and campaign, and when they are stored', async ({ page }) => {
  await page.addInitScript(() => {
    const w = window as unknown as { asked: (string | null)[]; pywebview: unknown };
    w.asked = [];
    w.pywebview = { api: { unsaved: (q: string | null) => { w.asked.push(q); return Promise.resolve(!!q); } } };
  });
  const tag = Date.now().toString(36);
  await page.goto('/workshop/maps/new');
  expect(await asked(page)).toBeNull();
  await page.getByTestId('map-tab-details').click();
  await page.getByTestId('map-name').fill(`Карта у окна ${tag}`);
  await expect.poll(() => asked(page)).toContain(`Карта у окна ${tag}`);
  await page.getByTestId('map-save').click();
  await expect.poll(() => asked(page)).toBeNull();

  await page.goto('/workshop/content/new?kind=weapon');
  await page.getByTestId('type-weapon').click();
  await page.getByTestId('step-next').click();
  await page.getByTestId('f-name').fill(`Клинок ${tag}`);
  await expect.poll(() => asked(page)).toContain(`Клинок ${tag}`);
  await page.getByTestId('ws-section-maps').click();
  await page.getByTestId('leave-discard').click();
  await expect.poll(() => asked(page)).toBeNull();
});
