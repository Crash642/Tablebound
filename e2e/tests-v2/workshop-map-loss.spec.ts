import { expect, test, type Page } from '@playwright/test';

/**
 * F06 / F10 (independent audit adc84fe) through the real map editor: a story point with its text survives turning the
 * grid off — the editor lists it first, «Отменить» brings it back with its text, and a confirmed grid-off keeps it as
 * «не размещена» with its text; a smaller grid lists what falls outside and is undoable; tags typed by hand stay two.
 */
const cell = (page: Page, x: number, y: number) => page.locator(`[data-testid="map-board"] [data-x="${x}"][data-y="${y}"]`);
const TEXT = 'Из колодца тянет холодом и сыростью.';

async function newMapWithStory(page: Page) {
  await page.goto('/workshop/maps/new');
  await expect(page.getByTestId('map-editor')).toBeVisible();
  await page.getByTestId('tool-narration').click();
  await cell(page, 5, 5).click();
  await expect(page.getByTestId('story-card')).toBeVisible();
  await page.getByTestId('sp-name').fill('Колодец');
  await page.getByTestId('sp-text').fill(TEXT);
  await expect(page.getByTestId('story-list')).toContainText('Колодец');
}

test('F06: grid off lists the story point, undo restores it with its text; confirmed, it stays unplaced with its text', async ({ page }) => {
  await newMapWithStory(page);
  const storyId = (await page.getByTestId('story-list').locator('[data-testid^="story-item-"]').first().getAttribute('data-testid'))!.replace('story-item-', '');

  // grid off: nothing happens silently — the dialog names the story point
  await page.getByTestId('map-tab-details').click();
  await page.getByTestId('grid-on').click();   // asks first: the box stays checked until confirmed
  const dlg = page.getByTestId('loss-dialog');
  await expect(dlg).toBeVisible();
  await expect(dlg.getByTestId(`loss-story-${storyId}`)).toContainText('Колодец');
  await expect(dlg.getByTestId('loss-story-kept')).toBeVisible();
  // «Отмена» changes nothing
  await dlg.getByTestId('loss-cancel').click();
  await expect(dlg).toHaveCount(0);
  await expect(page.getByTestId('grid-on')).toBeChecked();

  // confirmed: undo (button) brings the point back on its cell with its text
  await page.getByTestId('grid-on').click();   // asks first: the box stays checked until confirmed
  await page.getByTestId('loss-confirm').click();
  await expect(page.getByTestId('grid-on')).not.toBeChecked();
  await expect(page.getByTestId('map-undo')).toBeEnabled();
  await page.getByTestId('map-undo').click();
  await expect(page.getByTestId('grid-on')).toBeChecked();
  await page.getByTestId('map-tab-layout').click();
  await expect(page.getByTestId(`story-item-${storyId}`)).toHaveAttribute('data-unplaced', '0');
  await expect(page.getByTestId(`story-item-${storyId}`)).toContainText('6, 6');
  await page.getByTestId(`story-item-${storyId}`).click();
  await expect(page.getByTestId('sp-text')).toHaveValue(TEXT);

  // Ctrl+Z works too (outside text fields)
  await page.getByTestId('map-tab-details').click();
  await page.getByTestId('grid-on').click();   // asks first: the box stays checked until confirmed
  await page.getByTestId('loss-confirm').click();
  await page.getByTestId('map-details').click({ position: { x: 5, y: 5 } });
  await page.keyboard.press('Control+z');
  await expect(page.getByTestId('grid-on')).toBeChecked();

  // grid off confirmed and grid on again: the point is listed as unplaced with its name and text
  await page.getByTestId('grid-on').click();   // asks first: the box stays checked until confirmed
  await page.getByTestId('loss-confirm').click();
  await page.getByTestId('map-tab-layout').click();
  await expect(page.getByTestId(`story-item-${storyId}`)).toHaveAttribute('data-unplaced', '1');
  await page.getByTestId(`story-item-${storyId}`).click();
  await expect(page.getByTestId('sp-unplaced-note')).toBeVisible();
  await expect(page.getByTestId('sp-text')).toHaveValue(TEXT);
  await page.getByTestId('map-tab-details').click();
  await page.getByTestId('grid-on').check();
  await page.getByTestId('map-name').fill('Двор F06');
  await page.getByTestId('map-tab-layout').click();
  await expect(page.getByTestId(`story-item-${storyId}`)).toHaveAttribute('data-unplaced', '1');
  // saving a gridded map with an unplaced point is refused with a clear message (the text is not lost)
  await page.getByTestId('map-save').click();
  await expect(page.getByTestId('map-checks')).toContainText('Колодец');
  // place it again by a click (the list armed the «move» tool)
  await page.getByTestId(`story-item-${storyId}`).click();
  await cell(page, 2, 3).click();
  await expect(page.getByTestId(`story-item-${storyId}`)).toHaveAttribute('data-unplaced', '0');
  await page.getByTestId(`story-item-${storyId}`).click();
  await expect(page.getByTestId('sp-text')).toHaveValue(TEXT);
});

test('F06: a smaller grid lists the story point outside, undo restores it; F10: typed tags stay two', async ({ page }) => {
  await newMapWithStory(page);
  await page.getByTestId('map-tab-details').click();
  // typing «4» over «12» rows: nothing is cut while typing; leaving the field asks first
  const rows = page.getByTestId('grid-rows');
  await rows.fill('4');
  await expect(page.getByTestId('loss-dialog')).toHaveCount(0);
  await rows.press('Enter');
  const dlg = page.getByTestId('loss-dialog');
  await expect(dlg).toBeVisible();
  await expect(dlg.getByTestId('loss-story')).toContainText('Колодец');
  await dlg.getByTestId('loss-confirm').click();
  await expect(rows).toHaveValue('4');
  await page.getByTestId('map-undo').click();
  await expect(rows).toHaveValue('8');
  await page.getByTestId('map-tab-layout').click();
  await expect(page.getByTestId('story-list').locator('[data-unplaced="0"]')).toHaveCount(1);
  await page.getByTestId('map-tab-details').click();
  // growing never asks
  await page.getByTestId('grid-cols').fill('14');
  await expect(page.getByTestId('loss-dialog')).toHaveCount(0);

  const tags = page.getByTestId('map-tags');
  await tags.click();
  await tags.pressSequentially('лес, горы');
  await expect(tags).toHaveValue('лес, горы');
  await tags.press('Enter');
  await page.getByTestId('map-name').click();
  await expect(tags).toHaveValue('лес, горы');
  await page.getByTestId('map-name').fill('Теги F10');
  await page.getByTestId('map-save').click();
  await expect(page).toHaveURL(/\/workshop\/maps\/map\./);
  const id = decodeURIComponent(new URL(page.url()).pathname.split('/').pop()!);
  const stored = await (await page.request.get(`/api/v2/maps/${encodeURIComponent(id)}`)).json();
  expect((stored.map ?? stored).tags).toEqual(['лес', 'горы']);
});

test('F06: in the scene editor a deleted story point comes back with its text by «Отменить»', async ({ page }) => {
  const sfx = Date.now() % 100000;
  const mapId = `map.e2e_loss_${sfx}`, cid = `camp.e2e_loss_${sfx}`;
  const map = { id: mapId, name: `Двор ${sfx}`, grid: { cols: 8, rows: 6, cell_px: 64 }, blocked: Array.from({ length: 6 }, () => '........'),
    points: [{ id: 'in', kind: 'entry', cell: { x: 0, y: 0 } }] };
  expect((await page.request.post('/api/v2/maps', { data: { map } })).status()).toBe(201);
  const campaign = { id: cid, name: `Отмена ${sfx}`, premise: 'Проверка отмены', party: { min_heroes: 1, max_heroes: 2 },
    scenes: [{ id: 'yard', map_id: mapId, map_version: 1, name: 'Двор', role: 'start', placements: [] }], start_scene: 'yard', start_point: 'in' };
  expect((await page.request.post('/api/v2/campaigns', { data: { campaign } })).status()).toBe(201);
  await page.goto(`/workshop/campaigns/${encodeURIComponent(cid)}?tab=points`);
  await page.getByTestId('new-story-point').click();
  await expect(page.getByTestId('scene-map-editor')).toBeVisible();
  await page.locator('[data-testid="scene-board"] [data-x="3"][data-y="2"]').click();
  await page.getByTestId('sp-name').fill('Колесо');
  await page.getByTestId('sp-text').fill(TEXT);
  await expect(page.getByTestId('scene-undo')).toBeDisabled();
  await page.getByTestId('sp-delete').click();
  await expect(page.getByTestId('story-list-point')).toHaveCount(0);
  await page.getByTestId('scene-undo').click();
  await expect(page.getByTestId('story-list-point')).toHaveCount(1);
  await page.getByTestId('story-list-point').click();
  await expect(page.getByTestId('sp-name')).toHaveValue('Колесо');
  await expect(page.getByTestId('sp-text')).toHaveValue(TEXT);
});
