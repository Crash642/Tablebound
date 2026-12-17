import { expect, test } from '@playwright/test';
import { clickCell, POTION, publishCampaign, shot, viewOf } from './helpers';

/**
 * Solo on the PC (U09 solo part, G02, V2 basics, U11 basics) through the real UI, the real play API and the
 * real engine: main menu → «Начать игру» → solo → catalog → lobby (2 steps, no phone) → 75/25 screen →
 * move → open the chest → take → use the potion (the turn continues) → force the crate (a meaningful
 * check ends the turn exactly once) → Escape → save and finish → main menu → continue the same playthrough.
 */
test('solo PC: lobby, move, open, take, use (turn continues), check ends turn, save and continue', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'solo');
  await page.goto('/');
  await page.getByTestId('menu-start').click();
  await page.getByTestId('mode-no_gm').click();   // D21: alone on this PC is a device choice of "without a GM"
  await page.getByTestId('catalog-list').locator('li', { hasText: camp.name }).getByTestId('catalog-choose').click();
  await expect(page.getByTestId('campaign-detail')).toContainText(camp.name);   // D1: the content card
  await page.getByTestId('detail-prepare').click();
  await page.getByTestId('devices-pc').check();   // D1: the device choice is a party parameter

  // lobby step 1
  await expect(page.getByTestId('lobby-step1')).toBeVisible();
  await page.getByTestId('lobby-count').fill('1');
  await page.getByTestId('lobby-dice-digital').check();
  await shot(page, 'solo-01-lobby-step1');
  await page.getByTestId('lobby-next').click();

  // lobby step 2: the computer fills the seat itself
  await expect(page.getByTestId('lobby-step2')).toBeVisible();
  await page.getByTestId('solo-h1-name').fill('Ирма');
  await page.getByTestId('solo-h1-template').selectOption({ index: 1 });
  await shot(page, 'solo-02-lobby-step2');
  await page.getByTestId('solo-h1-ready').click();
  await expect(page.getByTestId('seat-ready-h1')).toHaveText(/готов|ready/);
  await page.getByTestId('lobby-start').click();

  // game screen
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  const pid = new URL(page.url()).searchParams.get('playthrough')!;
  await expect(page.getByTestId('turn-active')).toContainText('Ирма');
  await expect(page.getByTestId('end-turn')).toBeEnabled();
  await shot(page, 'solo-03-screen');
  const board = page.getByTestId('board');

  // move one cell right (a legal destination from hero_view.legal_moves)
  await clickCell(board, 1, 0);
  await page.getByTestId('act-move').click();
  await expect.poll(async () => (await viewOf(request, pid)).view.heroes[0].pos).toEqual({ scene: 's1', x: 1, y: 0 });

  // open the chest (simple action) and take its contents
  await clickCell(board, 2, 0);
  await page.getByTestId('act-open-chest1').click();
  await expect(page.getByTestId('obj-chest1')).toContainText(/открыто|open/);
  await page.getByTestId(`act-take-chest1-${POTION}`).click();   // D16: one take per concrete item
  await page.getByTestId('pp-bag').click();   // D2: the same sections as on the phone (UX-01: one entry, by the hero card)
  await expect(page.getByTestId(`item-${POTION}`)).toBeVisible();
  const round1 = await page.getByTestId('turn-bar').textContent();
  await shot(page, 'solo-04-inventory');

  // use the potion: a simple action, the turn continues
  await page.getByTestId(`item-${POTION}`).getByTestId('item-use').click();
  await expect(page.getByTestId(`item-${POTION}`)).toHaveCount(0);
  await expect(page.getByTestId('command-error')).toHaveCount(0);
  await expect(page.getByTestId('end-turn')).toBeEnabled();
  expect(await page.getByTestId('turn-bar').textContent()).toBe(round1);
  await page.getByTestId('pp-back').click();   // back to the adventure (the personal map)

  // force the nailed crate: a meaningful check — the turn ends exactly once whatever the result
  const before = await viewOf(request, pid);
  await clickCell(board, 1, 1);
  await page.getByTestId('act-force-crate1').scrollIntoViewIfNeeded();   // the click itself scrolls first
  const mapBefore = (await board.boundingBox())!;
  const layoutBefore = await board.evaluate((b) => b.offsetTop);
  await page.getByTestId('act-force-crate1').click();
  await expect.poll(async () => (await viewOf(request, pid)).view.round as number).toBe((before.view.round as number) + 1);
  // UX-02: the check result appears UNDER the personal map; the map itself does not move
  await expect(page.getByTestId('last-check')).toBeVisible();
  const mapAfter = (await board.boundingBox())!;
  expect(await board.evaluate((b) => b.offsetTop)).toBe(layoutBefore);      // nothing was inserted above the map
  // the panel may scroll a few pixels to show the result (or the end of the turn shortens the actions below),
  // but the map stays in sight — on b6ba843 the panel was inserted above and pushed the map down by its height
  expect(Math.abs(mapAfter.y - mapBefore.y)).toBeLessThan(mapBefore.height / 4);
  expect(Math.abs(mapAfter.height - mapBefore.height)).toBeLessThan(1);
  expect((await page.getByTestId('last-check').boundingBox())!.y).toBeGreaterThanOrEqual(mapAfter.y + mapAfter.height);
  await page.getByTestId('ptab-journal').click();
  await expect(page.getByTestId('log')).toContainText(/проверка|check/);
  // UX audit: the journal names what was taken (not just the chest) and the check adds up (dice + modifier)
  await expect(page.getByTestId('log')).toContainText(/берёт: [^(]*зель|takes: [^(]*potion/i);
  await expect(page.getByTestId('log')).toContainText(/\d+(\+\d+)* [+−] \d+ → \d+/);
  await page.getByTestId('pp-back').click();
  await shot(page, 'solo-05-after-check');

  // Escape → session menu → save and finish
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('session-menu')).toBeVisible();
  await shot(page, 'solo-06-session-menu');
  const saved = await viewOf(request, pid);
  await page.getByTestId('session-save').click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByTestId('last-save')).toContainText(camp.name);

  // continue: the same playthrough, same hero, same position and revision path
  await page.getByTestId('continue').click();
  await page.getByTestId('continue-pc').click();                         // D1-06: keep this computer
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  expect(new URL(page.url()).searchParams.get('playthrough')).toBe(pid);
  const resumed = await viewOf(request, pid);
  expect(resumed.view.heroes).toEqual(saved.view.heroes);
  expect(resumed.revision).toBeGreaterThan(saved.revision);
  await shot(page, 'solo-07-continued');
});

test('solo PC: physical dice — invalid face refused in the UI, valid faces resolve the pending check once; save refused while pending', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'phys');
  await page.goto(`/game?campaign=${encodeURIComponent(camp.id)}&version=1&mode=solo`);
  await page.getByTestId('lobby-dice-physical').check();
  await page.getByTestId('lobby-next').click();
  await page.getByTestId('solo-h1-name').fill('Борн');
  await page.getByTestId('solo-h1-template').selectOption({ index: 1 });
  await page.getByTestId('solo-h1-ready').click();
  await page.getByTestId('lobby-start').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  const pid = new URL(page.url()).searchParams.get('playthrough')!;
  await expect(page.getByTestId('end-turn')).toBeEnabled(); // the hero's own turn view has arrived
  const board = page.getByTestId('board');
  await clickCell(board, 1, 0);
  await page.getByTestId('act-move').click();
  await expect.poll(async () => (await viewOf(request, pid)).view.heroes[0].pos).toEqual({ scene: 's1', x: 1, y: 0 });
  await clickCell(board, 1, 1);
  await page.getByTestId('act-force-crate1').click();
  await expect(page.getByTestId('pending-check')).toBeVisible();
  await shot(page, 'phys-01-pending');

  // save is refused by the server during a pending check; the reason is shown
  await page.keyboard.press('Escape');
  await page.getByTestId('session-save').click();
  await expect(page.getByTestId('session-error')).toBeVisible();
  await shot(page, 'phys-02-save-refused');
  await page.getByTestId('session-resume').click();

  const faces = page.getByTestId('pending-check').locator('input');
  const n = await faces.count();
  await faces.first().fill('99');
  await expect(page.getByTestId('roll-submit')).toBeDisabled();
  for (let i = 0; i < n; i++) await faces.nth(i).fill('1');
  const rev = (await viewOf(request, pid)).revision;
  await page.getByTestId('roll-submit').click();
  await expect(page.getByTestId('pending-check')).toHaveCount(0);
  const after = await viewOf(request, pid);
  expect(after.view.pending).toBeNull();
  expect(after.revision).toBeGreaterThan(rev);
  await shot(page, 'phys-03-resolved');
});

test('solo PC with two heroes: both hero cards, per-hero legal moves, the second hero moves after the first ends its turn', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'solo2');
  await page.goto('/');
  await page.getByTestId('menu-start').click();
  await page.getByTestId('mode-no_gm').click();   // D21: alone on this PC is a device choice of "without a GM"
  await page.getByTestId('catalog-list').locator('li', { hasText: camp.name }).getByTestId('catalog-choose').click();
  await expect(page.getByTestId('campaign-detail')).toContainText(camp.name);   // D1: the content card
  await page.getByTestId('detail-prepare').click();
  await page.getByTestId('devices-pc').check();   // D1: the device choice is a party parameter
  await page.getByTestId('lobby-count').fill('2');
  await expect(page.getByTestId('lobby-pc-party')).toContainText('2');   // audit: «you lead both heroes yourself»
  await page.getByTestId('lobby-next').click();
  await expect(page.getByTestId('lobby-step2')).toBeVisible();
  for (const [seat, name, idx] of [['h1', 'Ирма', 1], ['h2', 'Борн', 2]] as const) {
    await page.getByTestId(`solo-${seat}-name`).fill(name);
    await page.getByTestId(`solo-${seat}-template`).selectOption({ index: idx });
    await page.getByTestId(`solo-${seat}-ready`).click();
    await expect(page.getByTestId(`seat-ready-${seat}`)).toHaveText(/готов|ready/);
  }
  await page.getByTestId('lobby-start').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  const pid = new URL(page.url()).searchParams.get('playthrough')!;
  await expect(page.locator('.hero-switch button')).toHaveCount(2);
  await expect(page.locator('.hero-switch')).toContainText(/Мои герои|My heroes/);
  await expect(page.getByTestId('end-turn')).toBeEnabled();
  const board = page.getByTestId('board');

  for (let turn = 0; turn < 2; turn++) {
    const v = (await viewOf(request, pid)).view;
    const active = v.turn.active as string;
    const cells = (v.legal_moves_by_hero?.[active] ?? []) as [number, number][];
    expect(cells.length, `legal moves for ${active}`).toBeGreaterThan(0);
    const [x, y] = cells[cells.length - 1];
    await clickCell(board, x, y);
    await page.getByTestId('act-move').click();
    await expect.poll(async () => {
      const h = (await viewOf(request, pid)).view.heroes.find((c: { id: string }) => c.id === active);
      return [h.pos.x, h.pos.y];
    }).toEqual([x, y]);
    await expect(page.getByTestId('command-error')).toHaveCount(0);
    await shot(page, `solo2-0${turn + 1}-moved`);
    await page.getByTestId('end-turn').click();
    await expect.poll(async () => (await viewOf(request, pid)).view.turn.active).not.toBe(active);
  }
});
