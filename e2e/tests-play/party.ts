import { devices, expect, type APIRequestContext, type Browser, type BrowserContext, type Page } from '@playwright/test';
import { clickCell, pickHero, viewOf } from './helpers';

/** Steps shared by the 0.3.3 party suites: a published test campaign started on this computer or with two emulated phones. */

export async function startSolo(page: Page, camp: string, name = 'Ирма', hero: string | { index: number } = { index: 1 }): Promise<string> {
  await page.goto('/');
  await page.evaluate((to) => { history.pushState(null, '', to); window.dispatchEvent(new Event('tb:navigate')); },
    `/game?campaign=${encodeURIComponent(camp)}&version=1&mode=no_gm`);
  await page.getByTestId('devices-pc').check();
  await page.getByTestId('lobby-count').fill('1');
  await page.getByTestId('lobby-next').click();
  await pickHero(page, 'solo-h1', hero);
  await page.getByTestId('solo-h1-name').fill(name);
  await page.getByTestId('solo-h1-ready').click();
  await page.getByTestId('lobby-start').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  return new URL(page.url()).searchParams.get('playthrough')!;
}

export const heroAt = async (request: APIRequestContext, pid: string, id = 'h1') => (await viewOf(request, pid)).view.heroes.find((h) => h.id === id)!.pos;

export async function moveTo(page: Page, request: APIRequestContext, pid: string, x: number, y: number) {
  await clickCell(page.getByTestId('board'), x, y);
  await page.getByTestId('act-move').click();
  await expect.poll(async () => heroAt(request, pid)).toMatchObject({ x, y });
}

export async function menuSave(page: Page) {
  await page.keyboard.press('Escape');
  await page.getByTestId('session-save').click();
  await expect(page.getByTestId('main-menu')).toBeVisible();
}

export async function tokenOf(p: Page) {
  return (JSON.parse((await p.evaluate(() => localStorage.getItem('tb.v2.device')))!) as { token: string }).token;
}

/** The code of a new invitation on the computer (the one shown before is replaced). */
export async function newCode(pc: Page): Promise<string> {
  const shown = pc.getByTestId('lobby-code');
  const before = (await shown.count()) ? await shown.textContent() : '';
  await pc.getByTestId('lobby-invite').click();
  await expect(shown).toBeVisible();
  await expect(shown).not.toHaveText(before ?? '');
  return (await shown.textContent())!.trim();
}

export async function pairPhone(browser: Browser, device: string, code: string): Promise<{ ctx: BrowserContext; page: Page }> {
  const ctx = await browser.newContext({ ...devices[device] });
  const page = await ctx.newPage();
  await page.goto('/phone');
  await page.getByTestId('phone-code').fill(code);
  await page.getByTestId('phone-pair-submit').click();
  return { ctx, page };
}

export async function phoneGame(browser: Browser, pc: Page, camp: string, mode: 'no_gm' | 'gm' = 'no_gm', dice: 'digital' | 'physical' = 'digital', heroes: 1 | 2 = 2) {
  await pc.goto(`/game?campaign=${encodeURIComponent(camp)}&version=1&mode=${mode}`);
  await pc.getByTestId('lobby-count').fill(String(heroes));
  if (mode === 'no_gm') await pc.getByTestId('devices-phones').check();
  if (dice === 'physical') await pc.getByTestId('lobby-dice-physical').check({ force: true });
  await pc.getByTestId('lobby-next').click();
  await expect(pc.getByTestId('lobby-step2')).toBeVisible();
  const pid = new URL(pc.url()).searchParams.get('playthrough')!;
  const phones: { ctx: BrowserContext; page: Page }[] = [];
  for (const [i, device] of (['Pixel 5', 'iPhone 12'] as const).slice(0, heroes).entries()) {
    const { ctx, page } = await pairPhone(browser, device, await newCode(pc));
    await page.getByTestId(`phone-claim-h${i + 1}`).click();
    await pickHero(page, 'phone-hero', { index: i + 1 });
    await page.getByTestId('phone-hero-name').fill(['Ария', 'Брен'][i]);
    await page.getByTestId('phone-hero-ready').click();
    await expect(page.getByTestId('phone-ready')).toBeVisible();
    phones.push({ ctx, page });
  }
  await pc.getByTestId('lobby-start').click();
  await expect(pc.getByTestId(mode === 'gm' ? 'gm-screen' : 'host-screen')).toBeVisible();
  for (const p of phones) await expect(p.page.getByTestId('phone-hero')).toBeVisible();
  return { pid, phones };
}
