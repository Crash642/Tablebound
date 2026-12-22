import { expect, test, type Page } from '@playwright/test';
import { clickCell, openSection, pickHero, publishCampaign, shot, viewOf } from './helpers';

/**
 * F04 (independent audit adc84fe): «attack, do not press Дальше, open Задания, come back → 0 cards; the journal has the
 * enemy's answer». The unread results are kept per playthrough + viewer outside the map tab: a tab switch, a reload and
 * a reconnect restore them, acknowledging is local (never a game command) and a read result never comes back.
 */
async function soloGame(page: Page, request: import('@playwright/test').APIRequestContext) {
  const camp = await publishCampaign(request, 'f04', { enemy: true, maxHeroes: 1 });
  await page.goto(`/game?campaign=${encodeURIComponent(camp.id)}&version=1&mode=no_gm`);
  await page.getByTestId('lobby-count').fill('1');
  await page.getByTestId('devices-pc').check();
  await page.getByTestId('lobby-dice-digital').check();
  await page.getByTestId('lobby-next').click();
  await expect(page.getByTestId('lobby-step2')).toBeVisible();
  await pickHero(page, 'solo-h1', 'hero_template.berserker.raging');   // move 4, melee: approach + attack in one turn
  await page.getByTestId('solo-h1-name').fill('Ирма');
  await page.getByTestId('solo-h1-ready').click();
  await page.getByTestId('lobby-start').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  return new URL(page.url()).searchParams.get('playthrough')!;
}

test('F04: unread result cards survive a tab switch and a reload; read ones never come back; no command is sent', async ({ page, request }) => {
  const pid = await soloGame(page, request);
  const v = await viewOf(request, pid);
  const enemy = (v.view.enemies as { id: string; pos: { x: number; y: number } }[])[0];
  await clickCell(page.getByTestId('board'), enemy.pos.x, enemy.pos.y);
  await page.getByTestId(`act-attack-${enemy.id}`).click();     // approach + attack: the turn ends, the thug answers

  const card = page.getByTestId('beat-card');
  await expect(card).toBeVisible();
  await expect(card.getByTestId('roll-dice')).toHaveAttribute('data-rolling', '0', { timeout: 4000 });
  const first = await card.getAttribute('data-beat');
  const label = (await card.getByTestId('roll-next').textContent())!;
  const revision = (await viewOf(request, pid)).revision;
  await shot(page, 'f04-01-card');

  // «Дальше» is NOT pressed: open the quests and come back — the same card is still there
  await openSection(page, 'quests');
  await expect(page.getByTestId('pp-screen-quests')).toBeVisible();
  await page.getByTestId('ptab-map').click();
  await expect(card).toHaveAttribute('data-beat', first!);
  await expect(card.getByTestId('roll-next')).toHaveText(label);
  // the inventory sheet the same way
  await openSection(page, 'items');
  await expect(page.getByTestId('pp-results-waiting')).toBeVisible();   // the sheet tells there are unread results
  await page.getByTestId('ptab-map').click();
  await expect(card).toHaveAttribute('data-beat', first!);

  // a reload (the client log is empty again, the socket reconnects): still the same unread card
  await page.reload();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  await expect(card).toHaveAttribute('data-beat', first!);
  expect(await card.getByTestId('roll-dice').getAttribute('data-rolling'), 'the dice that fell before the reload are thrown again').toBe('0');
  await expect(card.getByTestId('roll-next')).toHaveText(label);
  await shot(page, 'f04-02-after-reload');

  // read everything: each card once, in order
  const read: string[] = [];
  for (let i = 0; i < 6 && await card.count(); i++) {
    const id = (await card.getAttribute('data-beat'))!;
    expect(read).not.toContain(id);
    read.push(id);
    await card.getByTestId('roll-next').click();
    await expect.poll(() => card.evaluateAll((els) => els[0]?.getAttribute('data-beat') ?? null)).not.toBe(id);
  }
  await expect(card).toHaveCount(0);
  // reading is local: the game revision did not move
  expect((await viewOf(request, pid)).revision).toBe(revision);

  // gone and stays gone: tab switch and reload do not replay them
  await openSection(page, 'quests');
  await expect(page.getByTestId('pp-results-waiting')).toHaveCount(0);
  await page.getByTestId('ptab-map').click();
  await expect(card).toHaveCount(0);
  await page.reload();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  await expect(page.getByTestId('pp-dock')).toBeVisible();
  await expect(card).toHaveCount(0);
});
