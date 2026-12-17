import { expect, test } from '@playwright/test';
import { clickCell, publishCampaign, viewOf } from './helpers';

/**
 * Root cause of the intermittent «physical dice» failure (audit-2 follow-up): a committed move closes the cell
 * panel it came from (P6). The panel was closed when the command's HTTP answer arrived — when that answer is late
 * (a loaded machine) the player, or the test, has already picked another cell, and the late close wiped THAT
 * panel: the next action button vanished. The answer of the move is delayed here on purpose: the panel the
 * player opened after the move must stay open.
 */
test('a late answer to a move never closes the panel of a cell picked after it', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'race');
  await page.goto(`/game?campaign=${encodeURIComponent(camp.id)}&version=1&mode=no_gm`);
  await page.getByTestId('devices-pc').check();                 // «on this computer»: the solo game
  await page.getByTestId('lobby-dice-physical').check();
  await page.getByTestId('lobby-next').click();
  await page.getByTestId('solo-h1-name').fill('Гонка');
  await page.getByTestId('solo-h1-template').selectOption({ index: 1 });
  await page.getByTestId('solo-h1-ready').click();
  await page.getByTestId('lobby-start').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  const pid = new URL(page.url()).searchParams.get('playthrough')!;
  await expect(page.getByTestId('end-turn')).toBeEnabled();

  // the server applies the move at once; its answer reaches the page 2 s later
  let delayed = 0;
  await page.route('**/api/v2/play/*/commands', async (route) => {
    const body = route.request().postDataJSON() as { type?: string };
    const response = await route.fetch();
    if (body?.type === 'move') {
      delayed += 1;
      await new Promise((r) => setTimeout(r, 2000));
    }
    await route.fulfill({ response });
  });

  const board = page.getByTestId('board');
  await clickCell(board, 1, 0);
  await page.getByTestId('act-move').click();
  await expect.poll(async () => (await viewOf(request, pid)).view.heroes[0].pos).toEqual({ scene: 's1', x: 1, y: 0 });
  await clickCell(board, 1, 1);                      // picked while the move's answer is still on its way
  await expect(page.getByTestId('act-force-crate1')).toBeVisible();
  await page.waitForTimeout(2500);                   // the late answer arrives now
  expect(delayed).toBe(1);
  await expect(page.getByTestId('act-force-crate1')).toBeVisible();
  await page.getByTestId('act-force-crate1').click();
  await expect(page.getByTestId('pending-check')).toBeVisible();
});
