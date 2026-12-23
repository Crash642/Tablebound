import { expect, test, type Page } from '@playwright/test';
import { asFile, cell, create, createCampaign, createMap, exported, language, lastId, place, publish, save, saveMap, shot } from './author';

/**
 * 0.3.3 W17: after an import the window says what is really there now (a draft, not checked and not published; a new
 * version of a map; nothing new) and leads to the next step. Cancelled and refused imports say that nothing was added.
 * Nothing is ever published by an import.
 */
test.use({ actionTimeout: 15_000 });
const listed = async (page: Page) => ((await (await page.request.get('/api/v2/campaigns')).json()) as { id: string; name: string; latest_version?: number | null }[]);
const pick = async (page: Page, zip: Buffer) => {
  await page.getByTestId('ws-import').click();
  await page.getByTestId('import-file').setInputFiles(asFile(zip));
};

test('W17: a campaign: cancelled, broken, refused, beside its own published one, and new', async ({ page }) => {
  test.setTimeout(240_000);
  const n = Date.now() % 100000;
  const MAP = `Двор ${n}`, COIN = `Монета ${n}`, CAMP = `Привезённая ${n}`;
  const map = await createMap(page, MAP, [0, 2], [7, 2]);
  const coin = await create(page, 'item', 'item', COIN);
  const cid = await createCampaign(page, CAMP, MAP);
  await page.getByTestId('ws-tab-points').click();
  await page.getByTestId('open-scene-map').click();
  await place(page, COIN, 3, 3);
  await save(page, 'scene-save');
  await page.getByTestId('ws-back').click();
  const zip = await exported(page);
  const of = async (id: string) => (await (await page.request.get(`/api/v2/campaigns/${id}`)).json()) as { latest_version: number | null };
  const outcome = page.getByTestId('import-outcome');

  // as on a computer that has never seen it
  expect((await page.request.delete(`/api/v2/campaigns/${cid}`)).status()).toBe(200);
  expect((await page.request.delete(`/api/v2/maps/${map}`)).status()).toBe(200);
  expect((await page.request.delete(`/api/v2/library/definitions/${encodeURIComponent(coin)}`)).status()).toBe(200);
  await page.goto('/workshop/campaigns');
  await pick(page, zip);
  await page.getByTestId('import-commit').click();
  await expect(outcome).toContainText(`«${CAMP}» добавлена как черновик`);
  await expect(page.getByTestId('import-own')).toHaveCount(0);
  await expect(page.getByTestId('import-taken')).toHaveCount(0);
  expect((await of(cid)).latest_version).toBeNull();
  const offered = async () => {
    const tab = await page.context().newPage();
    await tab.goto('/');
    await tab.getByTestId('menu-start').click();
    await tab.getByTestId('mode-campaign').click();
    await tab.getByTestId('mode-no_gm').click();
    await expect(tab.getByTestId('catalog-list').locator('li').first()).toBeVisible();
    const has = await tab.getByTestId('catalog-list').locator('li', { hasText: CAMP }).count();
    await tab.close();
    return has;
  };
  expect(await offered()).toBe(0);                                                        // not in a game before it is published
  await page.getByTestId('import-to-check').click();
  await expect(page.getByTestId('validate')).toBeVisible();
  await shot(page, 'w17-05-check');
  await publish(page);
  expect(await offered()).toBe(1);

  const count = async () => (await listed(page)).length;
  const had = await count();

  // beside the campaign that is already here and published
  await page.goto('/workshop/campaigns');
  await pick(page, zip);
  await expect(page.getByTestId('import-conflicts')).toContainText('Ничего не импортировано');
  await page.getByTestId('import-rename').fill(`Копия ${n}`);
  await page.getByTestId('import-recheck').click();
  await expect(page.getByTestId('import-before')).toContainText('Пока ничего не добавлено');
  await shot(page, 'w17-01-before');
  await page.getByTestId('import-cancel').click();                                       // changed one's mind
  await expect(page.getByTestId('import-cancelled')).toBeVisible();
  await expect(page.getByTestId('import-commit')).toHaveCount(0);
  await shot(page, 'w17-02-cancelled');
  expect(await count()).toBe(had);

  await page.getByTestId('import-file').setInputFiles(asFile(Buffer.from('not a package'), 'отпуск.zip'));
  await expect(page.getByTestId('import-error')).toContainText('Ничего не импортировано');
  await expect(page.getByTestId('import-cancelled')).toHaveCount(0);
  await shot(page, 'w17-03-error');

  await page.getByTestId('import-file').setInputFiles(asFile(zip));
  await page.getByTestId('import-rename').fill(`Копия ${n}`);
  await page.getByTestId('import-recheck').click();
  await page.route('**/api/v2/import', (r) => r.abort(), { times: 1 });                  // the answer never came
  await page.getByTestId('import-commit').click();
  await expect(page.getByTestId('import-error')).toContainText('итог неизвестен');
  await expect(page.getByTestId('import-outcome')).toHaveCount(0);
  await page.getByTestId('import-commit').click();
  await expect(outcome).toHaveAttribute('data-state', 'draft');
  await expect(outcome).toContainText(`«Копия ${n}» добавлена как черновик`);
  await expect(outcome).toContainText('не проверена и не опубликована');
  await expect(page.getByTestId('import-own')).toContainText(`«${CAMP}» осталась как была: в новой игре по-прежнему её снимок v1`);
  await shot(page, 'w17-04-draft-beside');
  const copy = (await listed(page)).find((c) => c.name === `Копия ${n}`)!;
  expect((await of(copy.id)).latest_version).toBeNull();
  expect((await of(cid)).latest_version).toBe(1);
  await page.getByTestId('import-to-campaign').click();
  await expect(page.getByTestId('transfer-import')).toHaveCount(0);
  await expect.poll(() => lastId(page)).toBe(copy.id);

  // the author's newer card gives way to the package's one, and it is said
  await page.goto(`/workshop/content/${encodeURIComponent(coin)}`);
  await page.getByTestId('f-flavor').fill('Моя правка.');
  await page.getByTestId('save').click();
  await expect(page.getByTestId('def-version')).toContainText('2');
  await pick(page, zip);
  await page.getByTestId('import-rename').fill(`Ещё одна ${n}`);
  await page.getByTestId('import-take').check();
  await page.getByTestId('import-recheck').click();
  await page.getByTestId('import-commit').click();
  await expect(page.getByTestId('import-taken')).toContainText('Обновлена 1 ваша карточка');
  await shot(page, 'w17-06-card-updated');
  await language(page, 'en');
  await page.reload();
  await pick(page, zip);
  await page.getByTestId('import-rename').fill(`One more ${n}`);
  await page.getByTestId('import-recheck').click();
  await expect(page.getByTestId('import-before')).toBeVisible();
  await shot(page, 'w17-07-before-en');
  await page.getByTestId('import-commit').click();
  await expect(outcome).toContainText(`“One more ${n}” was added as a draft`);
  await shot(page, 'w17-08-draft-en');
  await language(page, 'ru');
});

test('W17: a map: the same, new, a new version', async ({ page }) => {
  test.setTimeout(120_000);
  const n = Date.now() % 100000, MAP = `Роща ${n}`;
  const map = await createMap(page, MAP, [0, 0], [5, 0]);
  const pack = async () => (await page.request.get(`/api/v2/maps/${map}/export`)).body();
  const first = await pack();
  await page.getByTestId('tool-block').click();
  await cell(page, 'map-board', 3, 3);
  await saveMap(page);
  const second = await pack();
  const outcome = page.getByTestId('import-outcome');
  await pick(page, first);                                                                // an earlier version that is here already
  await expect(page.getByTestId('import-before')).toContainText('Карты и сцены');
  await page.getByTestId('import-commit').click();
  await expect(outcome).toHaveAttribute('data-state', 'same');
  await expect(outcome).toContainText('Ничего не изменилось: сейчас у вас версия 2');
  await page.getByTestId('dialog-close').click();

  expect((await page.request.delete(`/api/v2/maps/${map}`)).status()).toBe(200);
  await page.goto('/workshop/maps');
  await pick(page, first);
  await page.getByTestId('import-commit').click();
  await expect(outcome).toHaveAttribute('data-state', 'map');
  await expect(outcome).toContainText(`«${MAP}» добавлена`);
  await page.getByTestId('import-file').setInputFiles(asFile(second));
  await expect(page.getByTestId('import-conflicts')).toContainText('Ничего не импортировано');
  await page.getByTestId('import-take').check();
  await page.getByTestId('import-recheck').click();
  await page.getByTestId('import-commit').click();
  await expect(outcome).toContainText('обновлена: теперь это версия 2');
  await shot(page, 'w17-09-map-version');
  await page.getByTestId('import-to-map').click();
  await expect(page.getByTestId('map-editor')).toBeVisible();
  await expect(page.locator('[data-testid="map-board"] [data-x="3"][data-y="3"]')).toHaveClass(/blocked/);
});
