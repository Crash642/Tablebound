import { expect, test, type Page } from '@playwright/test';

/**
 * D4 v3 library map editor through the real UI and the real /api/v2 store (U01, D4-S05):
 * - tool column with help, legend and status; blocked cells explained in the inspector;
 * - placement: grouped picker with search → the chosen object is placed by a click on a free cell;
 * - a painted generation zone, an entry/exit, a library story point with its own text (stored on the map);
 * - random filling: the same layout number gives the same layout; an impossible request is refused atomically
 *   (the map does not change) and the refusal is explained;
 * - the editor fits the window (no outer scroll) at 1280×720, 1366×768 and 1920×1080;
 * - leaving an unsaved map asks inside the app.
 */
const cell = (page: Page, x: number, y: number) => page.locator(`[data-testid="map-cell"][data-x="${x}"][data-y="${y}"]`);

async function fits(page: Page) {
  const d = await page.evaluate(() => {
    const m = document.querySelector('.wsx .main') as HTMLElement;
    return { mw: m.scrollWidth - m.clientWidth, mh: m.scrollHeight - m.clientHeight, dw: document.documentElement.scrollWidth - innerWidth, dh: document.documentElement.scrollHeight - innerHeight };
  });
  expect(d).toEqual({ mw: 0, mh: 0, dw: 0, dh: 0 });
  const board = (await page.getByTestId('map-board').boundingBox())!;
  const frame = (await page.locator('.mapframe').boundingBox())!;
  expect(board.width).toBeLessThanOrEqual(frame.width + 1);
  expect(board.height).toBeLessThanOrEqual(frame.height + 1);
}

test('map editor v3: tools, picker placement, zone, story point, atomic seeded filling, fit, leave', async ({ page, request }) => {
  const name = `Склад ${Date.now() % 100000}`;
  await page.goto('/workshop/maps/new');
  await expect(page.getByTestId('map-editor')).toBeVisible();
  await expect(page.getByTestId('map-legend')).toBeVisible();
  await expect(page.getByTestId('map-status')).toBeVisible();
  await fits(page);
  await page.getByTestId('map-tab-details').click();
  await page.getByTestId('map-name').fill(name);
  await page.getByTestId('map-tab-layout').click();

  // block a cell; the inspector explains it
  await page.getByTestId('tool-block').click();
  await expect(page.getByTestId('tool-help')).toContainText(/нельзя|nobody/i);
  await cell(page, 4, 4).click();
  await expect(cell(page, 4, 4)).toHaveClass(/blocked/);
  await page.getByTestId('tool-select').click();
  await cell(page, 4, 4).click();
  await expect(page.getByTestId('cell-state')).toContainText(/Недоступно|Blocked/);

  // entry and exit
  await page.getByTestId('tool-entry').click();
  await cell(page, 0, 0).click();
  await page.getByTestId('tool-exit').click();
  await cell(page, 11, 7).click();
  await expect(page.getByTestId('map-status')).toContainText(/Вход и выход заданы|Entry and exit set/);

  // placement: the picker opens, is grouped and searchable; the choice is placed by a click
  await page.getByTestId('tool-place').click();
  await expect(page.getByTestId('placement-picker')).toBeVisible();
  await expect(page.getByTestId('placement-picker').locator('.picker-group').first()).toBeVisible();
  const firstName = (await page.getByTestId('pick-row').first().locator('strong').innerText()).trim();
  await page.getByTestId('picker-search').fill(firstName);
  await expect(page.getByTestId('pick-row').first()).toContainText(firstName);
  await page.getByTestId('pick-row').first().getByTestId('pick-choose').click();
  await expect(page.getByTestId('placement-picker')).toHaveCount(0);
  await expect(page.getByTestId('selected-object')).toContainText(firstName);
  await expect(page.getByTestId('object-list').locator('button')).toHaveCount(0);     // chosen, not placed yet
  await cell(page, 2, 2).click();
  await expect(page.getByTestId('object-list').locator('button')).toHaveCount(1);
  await expect(cell(page, 2, 2)).toHaveClass(/occupied/);
  await cell(page, 4, 4).click();                                                      // blocked: refused
  await expect(page.getByTestId('object-list').locator('button')).toHaveCount(1);

  // a generation zone painted for enemies
  await page.getByTestId('tool-zone').click();
  await page.getByTestId('zone-kind').selectOption('enemy');
  for (const x of [6, 7, 8]) await cell(page, x, 1).click();
  await expect(cell(page, 7, 1)).toHaveClass(/zone-enemy/);

  // a library story point: click → card → own name and text
  await page.getByTestId('tool-narration').click();
  await cell(page, 4, 4).click();                                                      // blocked: refused
  await expect(page.getByTestId('story-card')).toHaveCount(0);
  await cell(page, 5, 5).click();
  await page.getByTestId('sp-name').fill('У костра');
  await page.getByTestId('sp-text').fill('Тлеющие угли ещё тёплые.');
  await page.getByTestId('sp-who').selectOption('n');
  await page.getByTestId('sp-n').fill('2');
  await page.getByTestId('sp-repeat').selectOption('always');
  await page.getByTestId('sp-w').fill('2');
  await expect(page.getByTestId('story-list')).toContainText('У костра');

  await page.getByTestId('map-save').click();
  await expect(page).toHaveURL(/\/workshop\/maps\/map\./);
  const id = decodeURIComponent(new URL(page.url()).pathname.split('/').pop()!);
  const stored = await (await request.get(`/api/v2/maps/${encodeURIComponent(id)}`)).json();
  expect(stored.map.name).toBe(name);
  expect(stored.map.objects).toHaveLength(1);
  expect(stored.map.story_points[0]).toMatchObject({ name: 'У костра', text: 'Тлеющие угли ещё тёплые.', who: 'n', n: 2, repeat: true, area: [{ x: 5, y: 5, w: 2, h: 1 }] });
  expect(stored.map.regions.some((r: { kinds: string[] }) => r.kinds.includes('enemy'))).toBe(true);

  // random filling: an impossible request is refused and changes nothing
  // a group that really fills this map (probed through the same API the editor uses)
  await page.getByTestId('fill-open').click();
  const options = await page.getByTestId('fill-group').first().locator('option').evaluateAll((os) => os.map((o) => (o as HTMLOptionElement).value).filter(Boolean));
  await page.getByTestId('dialog-close').click();
  let good = '';
  for (const group of options) {
    const r = await (await request.post('/api/v2/maps/fill', { data: { map: stored.map, seed: 5, requests: [{ group, count: 1 }] } })).json();
    if (r.ok) { good = group; break; }
  }
  expect(good).not.toBe('');
  const fillGroup = async () => { await page.getByTestId('fill-group').first().selectOption(good); };
  await page.getByTestId('fill-open').click();
  await fillGroup();
  await page.getByTestId('fill-count').first().fill('50');
  await page.getByTestId('fill-run').click();
  await expect(page.getByTestId('fill-refused')).toBeVisible();
  await expect(page.getByTestId('dialog-close')).toBeVisible();
  await page.getByTestId('dialog-close').click();
  await expect(page.getByTestId('object-list').locator('button')).toHaveCount(1);

  // the same layout number gives the same layout
  const run = async () => {
    await page.getByTestId('fill-open').click();
    await fillGroup();
    await page.getByTestId('fill-count').first().fill('1');   // a small map: the capacity budget allows one per category
    await page.getByTestId('fill-seed').fill('5');
    await page.getByTestId('fill-run').click();
    const refused = page.getByTestId('fill-refused');
    await expect.poll(async () => (await refused.isVisible()) || (await page.getByTestId('fill-dialog').count()) === 0).toBe(true);
    if (await refused.isVisible()) {
      await page.getByTestId('dialog-close').click();
      return null;
    }
    await expect(page.getByTestId('fill-dialog')).toHaveCount(0);
    return page.getByTestId('object-list').locator('button').allInnerTexts();
  };
  const a = await run();
  const b = await run();
  expect(a).not.toBeNull();
  expect(b).toEqual(a);
  {
    expect(a!.length).toBe(2);
    await page.getByTestId('fill-clear').click();
    // F06: clearing lists the generated object it takes away first (and stays undoable)
    await expect(page.getByTestId('loss-dialog').getByTestId('loss-objects').locator('li')).toHaveCount(1);
    await page.getByTestId('loss-confirm').click();
    await expect(page.getByTestId('object-list').locator('button')).toHaveCount(1);   // the manual one stays
    await page.getByTestId('map-undo').click();
    await expect(page.getByTestId('object-list').locator('button')).toHaveCount(2);
    await page.getByTestId('fill-clear').click();
    await page.getByTestId('loss-confirm').click();
    await expect(page.getByTestId('object-list').locator('button')).toHaveCount(1);
  }

  // fits the window at other sizes too
  for (const [w, h] of [[1280, 720], [1920, 1080]]) {
    await page.setViewportSize({ width: w, height: h });
    await page.waitForTimeout(150);
    await fits(page);
  }
  await page.setViewportSize({ width: 1366, height: 768 });

  // leaving an unsaved map asks inside the app
  await page.getByTestId('tool-block').click();
  await cell(page, 9, 6).click();
  await page.getByTestId('ws-section-content').click();
  await expect(page.getByTestId('leave-dialog')).toBeVisible();
  await page.getByTestId('leave-stay').click();
  await expect(page.getByTestId('map-editor')).toBeVisible();
  await page.getByTestId('ws-section-content').click();
  await page.getByTestId('leave-discard').click();
  await expect(page).toHaveURL(/\/workshop\/content/);
});
