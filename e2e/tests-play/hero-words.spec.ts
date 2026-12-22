import { devices, expect, test, type Page } from '@playwright/test';
import { openSection, publishCampaign, shot, viewOf } from './helpers';
import { startSolo } from './party';

/**
 * 0.3.3: what a player needs to know about a hero is said in words. The line of an ability (what it does, its weakness)
 * is on the hero sheet and one tap away in the dock; the free point a class promises is placed on the hero form, also for a
 * ready-made hero and on the smallest phone. Sizes are emulated in Chromium.
 */

/** Nothing of the element is cut off by the width of the screen. */
async function insideWidth(page: Page, testId: string) {
  const b = (await page.getByTestId(testId).first().boundingBox())!;
  const w = page.viewportSize()!.width;
  expect(b.x, testId).toBeGreaterThanOrEqual(0);
  expect(b.x + b.width, testId).toBeLessThanOrEqual(w + 0.5);
}

test('an ability says what it does: a tap on its name in the dock, always on the hero sheet', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'words', { enemy: true });
  await page.setViewportSize({ width: 1280, height: 720 });
  const pid = await startSolo(page, camp.id, 'Ирма', 'hero_template.berserker.raging');
  const roar = 'ability.berserker.roar';
  const foe = ((await viewOf(request, pid)).view.enemies as { id: string }[])[0].id;
  await page.getByTestId(`combat-card-${foe}`).click();                            // the dock offers what can be tried on this enemy
  await expect(page.getByTestId(`ability-about-${roar}`)).toBeVisible();
  await expect(page.getByTestId(`ability-line-${roar}`)).toHaveCount(0);            // the dock stays short
  await page.getByTestId(`ability-about-${roar}`).click();
  await expect(page.getByTestId(`ability-line-${roar}`)).toContainText('слабеют руки');
  await expect(page.getByTestId(`ability-about-${roar}`)).toHaveAttribute('aria-expanded', 'true');
  expect((await viewOf(request, pid)).view.turn).toMatchObject({ active: 'h1' });    // reading spends nothing
  /** The line has the width of the card, not the column next to the button: at most four lines of small text. */
  const readable = async () => {
    const line = page.getByTestId(`ability-line-${roar}`);
    await line.scrollIntoViewIfNeeded();
    await insideWidth(page, `ability-line-${roar}`);
    expect((await line.boundingBox())!.height).toBeLessThan(80);
  };
  await readable();
  await shot(page, 'words-dock-1280x720');
  for (const [w, h] of [[390, 844], [360, 640]] as const) {
    await page.setViewportSize({ width: w, height: h });
    await readable();
    await shot(page, `words-dock-${w}x${h}`);
  }
  await openSection(page, 'hero');
  const sheet = page.getByTestId('pp-screen-hero');
  for (const a of ['rage', 'crush', 'roar']) await expect(sheet.getByTestId(`ability-line-ability.berserker.${a}`)).toHaveText(/\S{3,}.*\./);
  await shot(page, 'words-sheet-360x640');
});

test('the free point of a class is placed on the hero form of the smallest phone, for a ready-made hero too', async ({ browser, page, request }) => {
  await page.goto('/game?campaign=shadow_kingdom&version=1&mode=no_gm');
  await page.getByTestId('lobby-count').fill('1');
  await page.getByTestId('devices-phones').check();
  await page.getByTestId('lobby-next').click();
  await page.getByTestId('lobby-invite').click();
  const code = (await page.getByTestId('lobby-code').textContent())!.trim();
  const pid = new URL(page.url()).searchParams.get('playthrough')!;
  const ctx = await browser.newContext({ ...devices['Pixel 5'], viewport: { width: 360, height: 640 } });
  const phone = await ctx.newPage();
  await phone.goto('/phone');
  await phone.getByTestId('phone-code').fill(code);
  await phone.getByTestId('phone-pair-submit').click();
  await phone.getByTestId('phone-claim-h1').click();
  await phone.getByTestId('phone-hero-pick-hero_template.wanderer.drifter').click();
  await phone.getByTestId('phone-hero-name').fill('Мирко');
  const free = phone.getByTestId('phone-hero-free-0');
  await expect(free).toHaveValue('');
  await free.selectOption('endurance');
  await free.scrollIntoViewIfNeeded();
  await insideWidth(phone, 'phone-hero-free-0');
  await shot(phone, 'words-free-point-360x640');
  await phone.getByTestId('phone-hero-ready').click();
  await expect(phone.getByTestId('phone-ready')).toBeVisible();
  await page.getByTestId('lobby-start').click();
  await expect(phone.getByTestId('phone-hero')).toBeVisible();
  const hero = (await viewOf(request, pid)).view.heroes[0] as unknown as { max_hp: number };
  const plain = await request.get('/api/v2/library/definitions/hero_template.wanderer.drifter');
  const base = ((await plain.json()) as { definition: { base_stats: { endurance: number } } }).definition.base_stats.endurance;
  const bonus = ((await (await request.get('/api/v2/library/definitions/class.class.wanderer')).json()) as { definition: { hp_bonus?: number } }).definition.hp_bonus ?? 0;
  expect(hero.max_hp).toBe(10 + 2 * (base + 1) + bonus);
  await ctx.close();
});
