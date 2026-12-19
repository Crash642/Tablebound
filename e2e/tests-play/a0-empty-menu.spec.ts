import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { SHOTS } from './helpers';

/**
 * D0 empty menu (C-FTS-19). The file name sorts first in tests-play and the config runs one worker, so this runs
 * on the run's fresh data folder before any other spec makes a save. The empty state is asserted, never skipped:
 * a save left here means the order broke, and that must fail loudly.
 */
const DIR = resolve(SHOTS, '..', 'd0d2');
mkdirSync(DIR, { recursive: true });
const snap = (page: Page, name: string) => page.screenshot({ path: `${DIR}/${name}.png` });

// eslint-disable-next-line @typescript-eslint/no-explicit-any
async function settings(request: APIRequestContext, patch: (s: Record<string, any>) => void) {
  const s = await (await request.get('/api/settings')).json();
  patch(s);
  const r = await request.put('/api/settings', { data: s });
  expect(r.status(), await r.text()).toBe(200);
}

test('D0: empty menu is honest; three window sizes; RU/EN; reduced motion keeps it still', async ({ page, request }) => {
  const saves = await request.get('/api/v2/saves');
  expect(saves.ok(), await saves.text()).toBe(true);
  expect((await saves.json()).saves ?? [], 'the run data folder must start with no saves').toEqual([]);
  for (const [w, h] of [[1280, 720], [1440, 900], [1920, 1080]] as const) {
    await page.setViewportSize({ width: w, height: h });
    await page.goto('/');
    await expect(page.getByTestId('main-menu')).toBeVisible();
    await expect(page.getByTestId('saves-empty')).toBeVisible();
    await expect(page.getByTestId('continue')).toHaveCount(0);
    for (const id of ['menu-start', 'menu-workshop', 'menu-settings', 'menu-exit']) await expect(page.getByTestId(id)).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await snap(page, `d0-empty-${w}x${h}-ru`);
  }
  await settings(request, (s) => { s.language = 'en'; });
  try {
    await page.goto('/');
    await expect(page.getByTestId('menu-start')).not.toContainText(/[А-Яа-я]/);
    await snap(page, 'd0-empty-1920x1080-en');
  } finally {
    await settings(request, (s) => { s.language = 'ru'; });
  }
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  const anim = await page.locator('.tb-aurora').first().evaluate((e) => getComputedStyle(e).animationName);
  expect(anim).toBe('none');
});
