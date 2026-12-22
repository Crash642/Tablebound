import { expect, test } from '@playwright/test';

/** A scene keeps the map version it was made from. A map corrected later must be offered to the scene, not lost silently. */
test('a scene is offered the corrected version of its library map', async ({ page }) => {
  const tag = Date.now().toString(36), mapId = `map.e2e_ver_${tag}`, id = `camp.e2e_ver_${tag}`;
  const map = { id: mapId, name: `Штольня ${tag}`, grid: { cols: 8, rows: 6, cell_px: 64 }, blocked: Array.from({ length: 6 }, (_, y) => (y === 2 ? '...#....' : '........')),
    points: [{ id: 'in', kind: 'entry', cell: { x: 0, y: 0 } }] };
  expect((await page.request.post('/api/v2/maps', { data: { map } })).status()).toBe(201);
  const body = { id, name: `Версия карты ${tag}`, premise: 'Проверка.', party: { min_heroes: 1, max_heroes: 2 }, start_scene: 'a', start_point: 'in',
    scenes: [{ id: 'a', map_id: mapId, map_version: 1, name: 'Штольня', role: 'start', placements: [{ id: 'p1', ref: 'item.quest.none', cell: { x: 5, y: 1 } }] }] };
  expect((await page.request.post('/api/v2/campaigns', { data: { campaign: body } })).status()).toBe(201);
  const url = `/workshop/campaigns/${encodeURIComponent(id)}?tab=scenes`;
  await page.goto(url);
  await expect(page.getByTestId('scene-template')).toContainText('версия 1');
  await expect(page.getByTestId('map-newer')).toHaveCount(0);
  // the author removes the wall in the library map, exactly where the scene editor sends for it
  const fixed = { ...map, blocked: Array.from({ length: 6 }, () => '........') };
  expect((await page.request.put(`/api/v2/maps/${encodeURIComponent(mapId)}`, { data: { map: fixed, expected_version: 1 } })).status()).toBe(200);
  await page.goto(url);
  await expect(page.getByTestId('map-newer')).toContainText('версия 2');
  await page.getByTestId('map-take').click();
  await expect(page.getByTestId('scene-template')).toContainText('версия 2');
  await expect(page.getByTestId('map-newer')).toHaveCount(0);
  await page.getByTestId('campaign-save').click();
  await expect(page.getByTestId('campaign-save')).toBeDisabled();
  const scene = (await (await page.request.get(`/api/v2/campaigns/${encodeURIComponent(id)}`)).json()).campaign.scenes[0];
  expect(scene.map_version).toBe(2);
  expect(scene.placements).toHaveLength(1);
});
