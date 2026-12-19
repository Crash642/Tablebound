import { expect, test, type APIRequestContext, type Locator, type Page } from '@playwright/test';
import { clickCell, publishCampaign, shot, viewOf, pickHero } from './helpers';

/**
 * Night task §5: the built-in campaign «Чёрная башня» through the real interface of a solo PC, the way a player does
 * it — clicks on the big shared field, the buttons of the panel, «Завершить ход». The first chapter (the yard: a key,
 * a locked shed, a code note, the coded gate, the way into the tower) is played to the next scene; the rest of the
 * route is covered on the real engine by backend/tests/game/bt_routes.py (dice decide fights there with fixed seeds).
 * The ending of an adventure (its narration closed after the game is over, the outcome card, saving to the menu) is
 * played on a small published campaign.
 */

type View = Awaited<ReturnType<typeof viewOf>>['view'] & {
  round: number; turn: { active: string | null }; pause: unknown; legal_moves_by_hero: Record<string, [number, number][]>;
};

async function view(request: APIRequestContext, pid: string): Promise<View> {
  return (await viewOf(request, pid)).view as View;
}

/** Whatever needs a click before the next move: a narration to read, a roll card to put away. */
async function settle(page: Page) {
  for (let i = 0; i < 6; i++) {
    const ack = page.getByTestId('pause-ack');
    const next = page.getByTestId('roll-next');
    if (await ack.isVisible().catch(() => false)) await ack.click();
    else if (await next.first().isVisible().catch(() => false)) await next.first().click();
    else return;
    await page.waitForTimeout(150);
  }
}

async function endTurn(page: Page, request: APIRequestContext, pid: string) {
  const round = (await view(request, pid)).round;
  await page.getByTestId('end-turn').click();
  await expect.poll(async () => (await view(request, pid)).round).toBeGreaterThan(round);
  await settle(page);
  await expect(page.getByTestId('end-turn')).toBeEnabled();
}

/**
 * Walk to the thing at (x, y) like a player: select it on the field; when its action is offered (directly or as
 * «Подойти → …») return that button; when the panel offers «Идти туда», take that step; when the cell is still
 * in the fog, step onto the blue cell nearest to it. One step per turn, then «Завершить ход».
 */
async function reach(page: Page, request: APIRequestContext, pid: string, field: Locator, x: number, y: number, action: string): Promise<Locator> {
  for (let turn = 0; turn < 14; turn++) {
    await settle(page);
    await clickCell(field, x, y);
    const act = page.getByTestId(action);
    if (await act.isVisible().catch(() => false) && await act.isEnabled()) return act;
    const toward = page.locator('[data-testid^="act-toward-"]').first();
    if (await toward.isVisible().catch(() => false)) {
      await toward.click();
    } else {
      const v = await view(request, pid);
      const moves = [...(v.legal_moves_by_hero[v.turn.active ?? ''] ?? [])];
      if (!moves.length) {                       // the steps of this turn are spent: the next turn goes on
        await endTurn(page, request, pid);
        continue;
      }
      moves.sort((a, b) => Math.max(Math.abs(a[0] - x), Math.abs(a[1] - y)) - Math.max(Math.abs(b[0] - x), Math.abs(b[1] - y)));
      await clickCell(field, moves[0][0], moves[0][1]);
      await page.getByTestId('act-move').click();
    }
    await expect(page.getByTestId('command-error')).toHaveCount(0);
    await endTurn(page, request, pid);
  }
  throw new Error(`${action} at (${x},${y}) never came within reach`);
}

test('«Чёрная башня»: the yard chapter through the interface — key, shed, code note, coded gate, into the tower', async ({ page, request }) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/');
  await page.getByTestId('menu-start').click();
  await page.getByTestId('mode-campaign').click();   // 0.3.0: a campaign first, then with/without a GM
  await page.getByTestId('mode-no_gm').click();
  await page.getByTestId('catalog-list').locator('li', { hasText: 'Чёрная башня' }).getByTestId('catalog-choose').click();
  await expect(page.getByTestId('campaign-detail')).toContainText('Чёрная башня');
  await page.getByTestId('detail-prepare').click();
  await page.getByTestId('devices-pc').check();
  await page.getByTestId('lobby-count').fill('1');
  await page.getByTestId('lobby-dice-digital').check();
  await page.getByTestId('lobby-next').click();
  // U04: the heroes are cards (recommended first, nothing picked by default), each with its class, role and its
  // numbers at the start; the name comes on the next step
  await expect(page.getByTestId('solo-h1-pick')).toBeVisible();
  await expect(page.getByTestId('solo-h1-name')).toHaveCount(0);
  const cards = page.locator('[data-testid^="solo-h1-pick-"][data-testid$="-card"]');
  await expect(cards.first()).toHaveAttribute('data-testid', 'solo-h1-pick-hero_template.warrior.veteran-card');
  const warrior = page.getByTestId('solo-h1-pick-hero_template.warrior.veteran-card');
  await expect(warrior).toContainText('Справится в одиночку');
  await expect(warrior).toContainText(/Здоровье \d+ · защита \d+ · шагов за ход \d+/);
  await expect(page.getByTestId('solo-h1-pick-hero_template.healer.field_medic-card')).toContainText('Лучше в отряде');
  await page.getByTestId('solo-h1-pick-hero_template.warrior.veteran-more').click();   // details: the six stats and kit
  await expect(warrior.locator('.hero-stats div')).toHaveCount(6);
  await page.getByTestId('solo-h1-pick-hero_template.healer.field_medic').click();
  await expect(page.getByTestId('solo-h1-template-card')).toContainText('Лучше в отряде');
  await page.getByTestId('solo-h1-change').click();                                     // back to the cards, nothing taken
  await pickHero(page, 'solo-h1', 'hero_template.warrior.veteran');
  await expect(page.getByTestId('solo-h1-template-card')).toContainText('Справится в одиночку');
  await page.getByTestId('solo-h1-name').fill('Тарн');
  await page.getByTestId('solo-h1-ready').click();
  await page.getByTestId('lobby-start').click();

  await expect(page.getByTestId('solo-screen')).toBeVisible();
  const pid = new URL(page.url()).searchParams.get('playthrough')!;
  const field = page.getByTestId('field-board');
  await expect(page.getByTestId('narrative-text')).toContainText(/сигнал|башн/i);   // the premise, read first
  await settle(page);
  await expect(page.getByTestId('pp-where')).toContainText('Двор у Чёрной башни');

  // a rusty key lies in the grass across the yard: «Идти туда» steps towards it, then «Подойти → Взять»
  await (await reach(page, request, pid, field, 6, 9, 'act-take-rusty_key')).click();
  await expect(page.getByTestId('action-feedback')).toContainText('Ржавый ключ');

  // the shed door: the panel says the key is at hand; unlock and open cost no action
  const unlock = await reach(page, request, pid, field, 5, 3, 'act-unlock-shed_door');
  await expect(unlock).toContainText(/ключ при себе/);
  await unlock.click();
  await expect(page.getByTestId('obj-shed_door')).toContainText(/закрыто/);
  await page.getByTestId('act-open-shed_door').click();
  await expect(page.getByTestId('obj-shed_door')).toContainText(/открыто/);

  // the chest inside: open it, take the code note — told once, not twice
  await (await reach(page, request, pid, field, 2, 2, 'act-open-shed_chest')).click();
  await page.getByTestId('act-take-shed_chest-bt.key.ring_code').click();
  const fb = page.getByTestId('action-feedback');
  await expect(fb).toContainText('Записка с кодом');
  expect((await fb.innerText()).match(/Записка с кодом/g)?.length).toBe(1);
  await shot(page, 'bt-01-yard-note');

  // the coded gate in the tower wall
  const gate = await reach(page, request, pid, field, 16, 3, 'act-unlock-gate');
  await expect(gate).toContainText(/ключ при себе/);
  await gate.click();
  await page.getByTestId('act-open-gate').click();
  await expect(page.getByTestId('obj-gate')).toContainText(/открыто/);

  // the way in: a lone hero needs no roll call; «Подойти → Перейти» walks to the exit and goes
  const go = await reach(page, request, pid, field, 18, 1, 'act-travel-gate');
  await expect(page.locator('[data-testid^="exit-party-"]')).toHaveCount(0);
  await go.click();
  await settle(page);
  await expect(page.getByTestId('pp-where')).toContainText('Нижний зал');
  const v = await view(request, pid);
  expect((v as unknown as { scene: { id: string } }).scene.id).toBe('hall');
  await shot(page, 'bt-02-hall');
});

test('the end of an adventure: its narration closes after the game is over, the outcome card saves to the menu', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'end', { ending: true });
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/');
  await page.getByTestId('menu-start').click();
  await page.getByTestId('mode-campaign').click();   // 0.3.0: a campaign first, then with/without a GM
  await page.getByTestId('mode-no_gm').click();
  await page.getByTestId('catalog-list').locator('li', { hasText: camp.name }).getByTestId('catalog-choose').click();
  await page.getByTestId('detail-prepare').click();
  await page.getByTestId('devices-pc').check();
  await page.getByTestId('lobby-count').fill('1');
  await page.getByTestId('lobby-next').click();
  await pickHero(page, 'solo-h1', { index: 1 });
  await page.getByTestId('solo-h1-name').fill('Ирма');
  await page.getByTestId('solo-h1-ready').click();
  await page.getByTestId('lobby-start').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  const pid = new URL(page.url()).searchParams.get('playthrough')!;
  const field = page.getByTestId('field-board');

  // the exit is far (7,5): walk there turn by turn, then go
  const go = await reach(page, request, pid, field, 7, 5, 'act-travel-t1');
  await go.click();
  await expect(page.getByTestId('narrative-text')).toContainText('Испытание пройдено');
  await page.getByTestId('pause-ack').click();
  await expect(page.getByTestId('command-error')).toHaveCount(0);

  const card = page.getByTestId('outcome-card');
  await expect(card).toContainText('Победа');
  await expect(page.getByTestId('outcome-text')).toContainText('Испытание пройдено');
  await expect(page.getByTestId('end-turn')).toHaveCount(0);
  await shot(page, 'end-01-outcome');
  await page.getByTestId('outcome-save').click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByTestId('last-save')).toContainText(camp.name);
  await expect(page.getByTestId('last-save')).toContainText(/победа/);
});
