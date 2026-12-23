import { expect, test, type Page } from '@playwright/test';
import { asFile, at, cell, choose, create, createCampaign, createMap, drag, exported, language, lastId, publish, save, shot, table } from './author';
import { start } from './play';

/**
 * 0.3.3 W25: in «Связи» the place of an event is chosen on the scene's map and is seen there; the exact numbers stay.
 * Choose, zoom, cancel, save, open again, a package there and back, and the event in a real game on its own cell.
 */
test.use({ actionTimeout: 15_000 });
const numbers = (page: Page) => Promise.all(['x', 'y', 'w', 'h'].map((k) => page.getByTestId(`trigger-${k}`).inputValue()));

test('W25: the place of an event is chosen on the map and works there', async ({ page }) => {
  test.setTimeout(240_000);
  const n = Date.now() % 100000;
  const MAP = `Болото ${n}`, COIN = `Монета ${n}`, CAMP = `Кочка ${n}`;
  await createMap(page, MAP, [0, 2], [9, 2], async () => {
    await page.getByTestId('tool-block').click();
    await cell(page, 'map-board', 6, 6);
  });
  await create(page, 'item', 'item', COIN);
  const cid = await createCampaign(page, CAMP, MAP);
  await page.getByTestId('ws-tab-links').click();
  await page.getByTestId('add-trigger').click();
  await page.getByTestId('trigger-source').selectOption('area');
  await expect(page.getByTestId('trigger-place-none')).toBeVisible();

  await page.getByTestId('trigger-place-map').click();
  await expect(page.getByTestId('place-ok')).toBeDisabled();
  await drag(page, 'place-board', [4, 5], [2, 4]);                                      // backwards over 3 × 2 cells
  await expect(at(page, 'place-board', 3, 4)).toHaveClass(/ lit/);
  await expect(at(page, 'place-board', 5, 4)).not.toHaveClass(/ lit/);
  await expect(page.getByTestId('place-picked')).toContainText('3 × 2');
  await page.waitForTimeout(300);
  await shot(page, 'w25-01-choose');
  const size = async () => Number(await page.getByTestId('place-board').getAttribute('data-cell-size'));
  const before = await size();
  await page.getByTestId('place-dialog').getByTestId('zoom-in').click();
  await page.getByTestId('place-dialog').getByTestId('zoom-in').click();
  expect(await size()).toBeGreaterThan(before);
  await expect(page.getByTestId('place-picked')).toContainText('3 × 2');                // the zoom keeps the choice
  await shot(page, 'w25-02-zoom');
  await cell(page, 'place-board', 8, 6);                                                // and the cells answer at any zoom
  await expect(page.getByTestId('place-picked')).toContainText('9, 7');
  await cell(page, 'place-board', 6, 6);
  await expect(page.getByTestId('place-trouble')).toBeVisible();                        // a wall alone: nobody can enter
  await expect(page.getByTestId('place-ok')).toBeDisabled();
  await page.getByTestId('place-cancel').click();
  await expect(page.getByTestId('trigger-place-none')).toBeVisible();                   // cancelled: nothing changed

  await page.getByTestId('trigger-place-map').click();
  await cell(page, 'place-board', 3, 2);
  await page.getByTestId('place-ok').click();
  expect(await numbers(page)).toEqual(['4', '3', '1', '1']);
  await page.getByTestId('trigger-ops-add').selectOption('give_item');
  await choose(page.getByTestId('trigger-ops').getByLabel('предмет'), COIN);
  await page.getByTestId('trigger-place').scrollIntoViewIfNeeded();
  await shot(page, 'w25-03-card');
  await save(page);
  await page.reload();
  expect(await numbers(page)).toEqual(['4', '3', '1', '1']);
  await page.getByTestId('trigger-place-map').click();
  await expect(at(page, 'place-board', 3, 2)).toHaveClass(/ lit/);
  await expect(page.getByTestId('place-board').locator('.lit')).toHaveCount(1);
  await page.getByTestId('place-cancel').click();

  await page.getByTestId('trigger-w').fill('99');                                       // the exact numbers work as before
  await expect(page.getByTestId('trigger-place-trouble')).toBeVisible();
  await page.getByTestId('trigger-w').fill('1');
  await expect(page.getByTestId('trigger-place-trouble')).toHaveCount(0);

  await language(page, 'en');
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.reload();
  await page.getByTestId('trigger-place').scrollIntoViewIfNeeded();
  await shot(page, 'w25-04-card-en');
  await page.getByTestId('trigger-place-map').click();
  await page.waitForTimeout(300);
  await shot(page, 'w25-05-choose-en');
  await page.getByTestId('place-cancel').click();
  await language(page, 'ru');
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.reload();

  await publish(page);
  const zip = await exported(page);
  await page.getByTestId('ws-import').click();
  await page.getByTestId('import-file').setInputFiles(asFile(zip));
  await page.getByTestId('import-rename').fill(`Копия ${n}`);
  await page.getByTestId('import-recheck').click();
  await page.getByTestId('import-commit').click();
  await page.getByTestId('import-to-campaign').click();
  await expect(page.getByTestId('transfer-import')).toHaveCount(0);
  await expect.poll(() => lastId(page)).not.toBe(cid);
  await page.getByTestId('ws-tab-links').click();
  expect(await numbers(page)).toEqual(['4', '3', '1', '1']);                            // the place travelled with the package

  const pid = await start(page, CAMP, null, 'Марта');
  const game = table(page, pid, 'w25');
  const bag = async () => ((await game.view()) as unknown as { me: { inventory: string[] } }).me.inventory.length;
  const had = await bag();
  for (const [x, y] of [[1, 2], [2, 2], [2, 3], [3, 3], [4, 3], [4, 2]] as const) await game.go(x, y);   // all around the cell
  expect(await bag()).toBe(had);
  await game.go(3, 2);
  expect(await bag()).toBe(had + 1);
  await shot(page, 'w25-06-game');
});

test('W25: an event of several rectangles from an older package keeps the ones the form does not edit', async ({ page, request }) => {
  const n = Date.now() % 100000, map = `e2e.place.${n}`, camp = `e2e.placecamp.${n}`;
  expect((await request.post('/api/v2/maps', { data: { map: { id: map, name: `Коридор ${n}`, grid: { cols: 8, rows: 5, cell_px: 64 }, blocked: Array(5).fill('........'),
    points: [{ id: 'entry1', kind: 'entry', cell: { x: 0, y: 0 } }] } } })).status()).toBe(201);
  const old = [{ x: 1, y: 1, w: 2, h: 1 }, { x: 5, y: 3, w: 1, h: 2 }];
  expect((await request.post('/api/v2/campaigns', { data: { campaign: { id: camp, name: `Старая ${n}`, premise: 'x', start_scene: 's1', start_point: 'entry1',
    scenes: [{ id: 's1', map_id: map, map_version: 1, name: 'Коридор', role: 'start', triggers: [{ id: 'tr1', source: 'area', area: old, ops: [{ op: 'set_flag', flag: 'seen' }] }] }] } } })).status()).toBe(201);
  await page.goto(`/workshop/campaigns/${camp}?tab=links`);
  expect(await numbers(page)).toEqual(['2', '2', '2', '1']);
  await page.getByTestId('trigger-place-map').click();
  for (const [x, y] of [[1, 1], [2, 1], [5, 3], [5, 4]] as const) await expect(at(page, 'place-board', x, y)).toHaveClass(/ lit/);
  await cell(page, 'place-board', 3, 1);
  await page.getByTestId('place-ok').click();
  await save(page);
  const stored = (await (await request.get(`/api/v2/campaigns/${camp}`)).json()).campaign.scenes[0].triggers[0].area;
  expect(stored).toEqual([{ x: 3, y: 1, w: 1, h: 1 }, old[1]]);
});
