import { expect, test, type Page } from '@playwright/test';
import { at, cell, choose, create, createCampaign, createMap, language, place, publish, save, saveMap, shot, table } from './author';
import { start } from './play';

/**
 * 0.3.3 W21: «Открыть область» chooses an area of the map by a name and a place, not by typing a code. Two areas and two
 * levers made by clicks; the right lever opens the right area in a real game; an area with the same name on another
 * map, a renamed map and an erased area are told apart.
 */
test.use({ actionTimeout: 15_000 });

/** Paints the event area `n` (the next one of the map) on these cells. */
async function area(page: Page, n: number, cells: [number, number][]) {
  await page.getByTestId('tool-zone').click();
  await page.getByTestId('zone-kind').selectOption('area');
  if (n > 1) await page.getByTestId('zone-area').selectOption('+');
  for (const c of cells) await cell(page, 'map-board', ...c);
  await expect(page.getByTestId('zone-area').locator('option:checked')).toContainText(`Зона события ${n}`);
}
const opened = async (page: Page, id: string) => {
  const d = (await (await page.request.get(`/api/v2/library/definitions/${encodeURIComponent(id)}`)).json()).definition;
  return d.interactions[0].ops[0] as { op: string; area: string };
};

test('W21: each lever opens its own area, chosen by name on the map', async ({ page }) => {
  test.setTimeout(240_000);
  const n = Date.now() % 100000;
  const VAULT = `Подвал ${n}`, OTHER = `Чердак ${n}`, LEFT = `Левый рычаг ${n}`, RIGHT = `Правый рычаг ${n}`, COIN = `Монета ${n}`, RING = `Кольцо ${n}`;

  const vault = await createMap(page, VAULT, [0, 2], [7, 2], async () => {
    await area(page, 1, [[4, 0], [5, 0], [4, 1], [5, 1]]);
    await area(page, 2, [[4, 4], [5, 4]]);
    await expect(page.getByTestId('zone-tag')).toHaveText(['1', '2']);
    await shot(page, 'w21-01-map-two-areas');
  });
  await createMap(page, OTHER, [0, 0], [7, 4], () => area(page, 1, [[2, 2]]));       // an area of the very same name

  const lever = (name: string, pick: (page: Page) => Promise<void>) => create(page, 'world_object', 'mechanism', name, {
    media: async () => {
      await page.getByTestId('add-interaction').click();
      const it = page.getByTestId('interactions').locator('.sub-card').first();
      await it.getByLabel(/^Действие/).selectOption('use');
      await it.getByLabel('+ действие…').selectOption('reveal_area');
      await expect(page.getByTestId('area-none')).toBeVisible();
      await pick(page);
    },
  });
  const left = await lever(LEFT, async () => {
    await expect(page.getByTestId('area-nowhere')).toBeVisible();                     // the card stands nowhere yet: any map may be looked at
    await page.getByTestId('area-open').click();
    await choose(page.getByTestId('area-map'), OTHER);
    await expect(page.getByTestId('area-list').getByRole('button')).toHaveText([/Зона события 1.*1 клетка.*3, 3/]);
    await choose(page.getByTestId('area-map'), VAULT);
    await expect(page.getByTestId('area-list').getByRole('button')).toHaveText([/Зона события 1.*4 клетки.*5, 1/, /Зона события 2.*2 клетки.*5, 5/]);
    await expect(page.getByTestId('area-ok')).toBeDisabled();
    await cell(page, 'area-board', 5, 1);                                             // by pointing at the map
    await expect(at(page, 'area-board', 4, 0)).toHaveClass(/ lit/);
    await expect(at(page, 'area-board', 4, 4)).not.toHaveClass(/ lit/);
    await shot(page, 'w21-02-choose-area');
    await page.getByTestId('area-cancel').click();
    await expect(page.getByTestId('area-field')).toHaveAttribute('data-value', '');    // cancelled: nothing chosen
    await page.getByTestId('area-open').click();
    await choose(page.getByTestId('area-map'), VAULT);
    await page.getByTestId('area-list').getByRole('button').first().click();          // or by the list
    await page.getByTestId('area-ok').click();
    await expect(page.getByTestId('area-select').locator('option:checked')).toContainText('Зона события 1');
  });
  const right = await lever(RIGHT, async () => {
    await page.getByTestId('area-open').click();
    await choose(page.getByTestId('area-map'), VAULT);
    await cell(page, 'area-board', 4, 4);
    await page.getByTestId('area-ok').click();
  });
  const stored = (await (await page.request.get(`/api/v2/maps/${vault}`)).json()).map ?? await (await page.request.get(`/api/v2/maps/${vault}`)).json();
  const ids = (stored.regions as { id: string }[]).map((r) => r.id);
  expect([(await opened(page, left)).area, (await opened(page, right)).area]).toEqual(ids);
  await create(page, 'item', 'item', COIN);
  await create(page, 'item', 'item', RING);

  const camp = `Два рычага ${n}`;
  const cid = await createCampaign(page, camp, VAULT);
  await page.getByTestId('ws-tab-points').click();
  await page.getByTestId('scene-select').first().click().catch(() => null);
  await page.getByTestId('open-scene-map').click();
  await place(page, LEFT, 1, 1);
  await place(page, RIGHT, 1, 3);
  await place(page, COIN, 4, 1);
  await place(page, RING, 4, 4);
  await save(page, 'scene-save');
  await page.getByTestId('ws-back').click();
  await page.getByTestId('ws-tab-links').click();
  for (const x of [COIN, RING]) {
    const row = page.getByTestId('placement').filter({ hasText: x });
    await row.getByTestId('placement-config').click();
    await row.getByLabel(/Скрыт от/).check();
  }
  await save(page);

  // the card knows now where it stands: the area is named with its place, no other map in the way
  await page.goto(`/workshop/content/${encodeURIComponent(right)}`);
  await expect(page.getByTestId('area-select').locator('option:checked')).toHaveText(/Зона события 2 · 2 клетки.*5, 5/);
  await page.getByTestId('area-field').scrollIntoViewIfNeeded();
  await shot(page, 'w21-03-card');
  await page.getByTestId('area-open').click();
  await expect(at(page, 'area-board', 5, 4)).toHaveClass(/ lit/);                      // «Показать на карте» shows it at once
  await shot(page, 'w21-04-show-on-map');
  await language(page, 'en');
  await page.reload();
  await expect(page.getByTestId('area-select').locator('option:checked')).toHaveText(/Event area 2 · 2 cells.*5, 5/);
  await page.getByTestId('area-open').click();
  await shot(page, 'w21-04-show-on-map-en');
  await language(page, 'ru');

  await page.goto(`/workshop/campaigns/${encodeURIComponent(cid)}`);
  await publish(page);
  const pid = await start(page, camp, null, 'Марта');
  const game = table(page, pid, 'w21');
  const seen = async () => (await game.view()).objects.map((o) => String(o.name));
  let v = await game.go(1, 2);
  expect(await seen()).not.toEqual(expect.arrayContaining([expect.stringContaining('Монета')]));
  const obj = (name: string) => v.objects.find((o) => String(o.name) === name)!.id;
  const levers = { left: obj(LEFT), right: obj(RIGHT) };
  await game.run({ type: 'interact', hero: 'h1', object: levers.right, action: 'use' });
  expect((await seen()).filter((x) => x === RING || x === COIN)).toEqual([RING]);      // the right lever: only the right area
  await expect(page.getByTestId('player-panel')).not.toContainText('Ничего нового');
  await shot(page, 'w21-05-game-right-lever');
  await game.run({ type: 'interact', hero: 'h1', object: levers.left, action: 'use' });
  expect((await seen()).filter((x) => x === RING || x === COIN).sort()).toEqual([COIN, RING].sort());
  v = await game.view();
  await shot(page, 'w21-06-game-both');

  // the map gets another name and loses its first area; the area drawn there instead is another one
  await page.goto(`/workshop/maps/${vault}`);
  await page.getByTestId('map-tab-details').click();
  await page.getByTestId('map-name').fill(`Погреб ${n}`);
  await page.getByTestId('map-tab-layout').click();
  await page.getByTestId('tool-clearzone').click();
  for (const c of [[4, 0], [5, 0], [4, 1], [5, 1]] as [number, number][]) await cell(page, 'map-board', ...c);
  await page.getByTestId('tool-zone').click();
  await page.getByTestId('zone-kind').selectOption('area');
  await page.getByTestId('zone-area').selectOption('+');
  await cell(page, 'map-board', 6, 0);
  await saveMap(page);
  await page.goto(`/workshop/campaigns/${encodeURIComponent(cid)}?tab=scenes`);
  await expect(page.getByTestId('map-take').first()).toBeVisible();
  await page.goto(`/workshop/content/${encodeURIComponent(left)}`);                    // the campaign still holds the old version: nothing is lost
  await expect(page.getByTestId('area-select').locator('option:checked')).toContainText('Зона события 1 · 4 клетки');
  await expect(page.getByTestId('area-lost')).toHaveCount(0);
  await page.goto(`/workshop/campaigns/${encodeURIComponent(cid)}?tab=scenes`);
  await expect(page.getByTestId('map-take').first()).toBeVisible();
  await expect(async () => {                                                            // both scenes stand on it
    if (await page.getByTestId('map-take').count()) await page.getByTestId('map-take').first().click({ timeout: 1000 });
    await expect(page.getByTestId('map-take')).toHaveCount(0, { timeout: 500 });
  }).toPass();
  await save(page);
  await page.goto(`/workshop/content/${encodeURIComponent(left)}`);
  await expect(page.getByTestId('area-lost')).toBeVisible();
  await expect(page.getByTestId('area-field')).toHaveAttribute('data-value', ids[0]);  // still the lost one, not the newcomer
  await page.getByTestId('area-field').scrollIntoViewIfNeeded();
  await shot(page, 'w21-07-lost');
  await page.goto(`/workshop/content/${encodeURIComponent(right)}`);
  await expect(page.getByTestId('area-select').locator('option:checked')).toContainText('Зона события 2');
  await expect(page.getByTestId('area-lost')).toHaveCount(0);
  await page.goto(`/workshop/content/${encodeURIComponent(left)}`);
  await page.getByTestId('area-open').click();
  await cell(page, 'area-board', 6, 0);
  await page.getByTestId('area-ok').click();
  await expect(page.getByTestId('area-lost')).toHaveCount(0);
  await page.getByTestId('save').click();
  await expect.poll(async () => (await opened(page, left)).area).not.toBe(ids[0]);
});
