import { expect, type Page } from '@playwright/test';
import { pickHero } from '../tests-play/helpers';

/** A new game from the main menu: without a GM, on this computer, one hero (`null`: the first offered), own dice. */
export async function start(page: Page, campaign: string, hero: string | null, name: string): Promise<string> {
  await page.goto('/');
  await page.getByTestId('menu-start').click();
  await page.getByTestId('mode-campaign').click();
  await page.getByTestId('mode-no_gm').click();
  await page.getByTestId('catalog-list').locator('li', { hasText: campaign }).getByTestId('catalog-choose').click();
  await page.getByTestId('detail-prepare').click();
  await page.getByTestId('devices-pc').check();
  await page.getByTestId('lobby-count').fill('1');
  await page.getByTestId('lobby-dice-physical').check();
  await page.getByTestId('lobby-next').click();
  await pickHero(page, 'solo-h1', hero ?? { index: 0 });
  await page.getByTestId('solo-h1-name').fill(name);
  await page.getByTestId('solo-h1-ready').click();
  await expect(page.getByTestId('seat-ready-h1')).toHaveText(/готов|ready/);
  await page.getByTestId('lobby-start').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  return new URL(page.url()).searchParams.get('playthrough')!;
}
