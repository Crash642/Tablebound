import { readFileSync } from 'node:fs';
import zlib from 'node:zlib';
import { expect, test, type Page } from '@playwright/test';

/**
 * Audit C-FTS-12: a campaign travels as a package through the real Workshop UI. A campaign with real references
 * (a library entity placed on the scene, a library map with a grid, an uploaded picture, a story point with its
 * own text, two scenes and a transition) is exported from the sidebar «Экспорт данных»; then everything that was
 * exported (campaign, map, entity) is DELETED through the API and checked gone — the honest stand-in for a clean
 * profile, because the run has one data dir (uploaded pictures cannot be deleted through the API, so the picture
 * file stays; see the export warnings annotation) — and the zip is imported back through «Импорт данных»
 * (dry run → import). The imported draft is edited, checked, published behind the in-app confirmation and then
 * started: it is listed in «Начать игру» (real UI) and a new game is created from the published version (API).
 */
const SHOTS = process.env.UI_EVIDENCE_DIR;
const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: false });
};

/** A small valid PNG (solid colour) for the upload. */
function png(w: number, h: number, rgb: [number, number, number]): Buffer {
  const crcTable = Array.from({ length: 256 }, (_, n) => {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    return c >>> 0;
  });
  const crc = (b: Buffer) => { let c = 0xffffffff; for (const x of b) c = crcTable[(c ^ x) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
  const chunk = (type: string, data: Buffer) => {
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const td = Buffer.concat([Buffer.from(type, 'ascii'), data]);
    const c = Buffer.alloc(4); c.writeUInt32BE(crc(td));
    return Buffer.concat([len, td, c]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 2; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;
  const row = Buffer.concat([Buffer.from([0]), Buffer.alloc(w * 3).map((_, i) => rgb[i % 3])]);
  const raw = Buffer.concat(Array.from({ length: h }, () => row));
  return Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), chunk('IHDR', ihdr), chunk('IDAT', zlib.deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]);
}

test('C-FTS-12: export a campaign with references and a picture → delete → import through the UI → edit → check → publish → start', async ({ page, request }) => {
  const sfx = Date.now() % 100000;
  const NAME = `Переносимый склеп ${sfx}`;
  const defId = `e2e.transfer.key.${sfx}`;
  const mapId = `e2e.transfer.map.${sfx}`;
  const cid = `e2e.transfer.camp.${sfx}`;

  // --- fixture through the public API: an uploaded picture, a library entity, a map that uses both, a campaign
  const up = await request.post('/api/assets', { multipart: { file: { name: 'crypt.png', mimeType: 'image/png', buffer: png(512, 320, [70, 110, 90]) } } });
  expect(up.status()).toBe(200);
  const asset = (await up.json()).id as string;
  expect((await request.post('/api/v2/library/definitions', { data: { definition: { id: defId, kind: 'world_object', subtype: 'key', portable: true, name: `Ключ сторожа ${sfx}` } } })).status()).toBe(201);
  const map = {
    id: mapId, name: `Склеп ${sfx}`, image: asset, grid: { cols: 8, rows: 5, cell_px: 64 }, blocked: Array(5).fill('........'),
    points: [{ id: 'in', kind: 'entry', cell: { x: 0, y: 2 } }, { id: 'out', kind: 'exit', cell: { x: 7, y: 2 } }],
  };
  expect((await request.post('/api/v2/maps', { data: { map } })).status()).toBe(201);
  const campaign = {
    id: cid, name: NAME, premise: 'Герои ищут выход из склепа.', party: { min_heroes: 1, max_heroes: 2 },
    scenes: [
      { id: 'hall', map_id: mapId, map_version: 1, name: 'Зал', role: 'start',
        placements: [{ id: 'p1', ref: defId, cell: { x: 3, y: 1 }, pinned: true }],
        narrative: [{ id: 'point1', name: 'Холод', area: [{ x: 2, y: 2, w: 1, h: 1 }], who: 'any', n: 1, text_id: 'hall.point1', repeat: false }] },
      { id: 'exit', map_id: mapId, map_version: 1, name: 'Выход', role: 'terminal', outcome: 'victory' },
    ],
    transitions: [{ id: 't1', from_scene: 'hall', from_point: 'out', to_scene: 'exit', to_point: 'in', two_way: false, activation: 'confirm' }],
    start_scene: 'hall', start_point: 'in', texts: { 'hall.point1': 'Из-под плит тянет холодом.' },
  };
  expect((await request.post('/api/v2/campaigns', { data: { campaign } })).status()).toBe(201);

  // --- export through the sidebar «Экспорт данных»
  await page.goto('/workshop/campaigns');
  await page.getByTestId('ws-export').click();
  await expect(page.getByTestId('transfer-export')).toBeVisible();
  // the package is described before it is downloaded: the uploaded picture has no confirmed right and stays behind
  const row = page.getByTestId('export-row').filter({ hasText: NAME });
  await row.getByTestId('export-look').click();
  await expect(row.locator(`[data-testid="left-out-file"][data-asset="${asset}"]`)).toContainText(`фон карты «Склеп ${sfx}»`);     // own heroes of other tests may stay behind too
  const [download] = await Promise.all([page.waitForEvent('download'), row.getByTestId('export-one').click()]);
  const zipPath = await download.path();
  const zip = readFileSync(zipPath);
  expect(zip.subarray(0, 2).toString('latin1')).toBe('PK');
  const listing = zip.toString('latin1');
  expect(listing).toContain('campaign');
  expect(listing).toContain('maps/');
  expect(listing).toContain('definitions/');
  await shot(page, 'c-fts-12-01-export');
  // what the package says about the uploaded picture (an upload carries no licence → not packed, warned)
  const warnings = (await request.get(`/api/v2/campaigns/${cid}/export`)).headers()['x-export-warnings'] ?? '[]';
  const packedMedia = listing.includes(`media/${asset}`);
  test.info().annotations.push({ type: 'media', description: `picture packed: ${packedMedia}; export warnings: ${warnings}` });
  await page.getByTestId('dialog-close').click();

  // --- a clean profile, honestly: delete what was exported and check it is gone
  expect((await request.delete(`/api/v2/campaigns/${cid}`)).status()).toBe(200);
  expect((await request.delete(`/api/v2/maps/${mapId}`)).status()).toBe(200);
  expect((await request.delete(`/api/v2/library/definitions/${defId}`)).status()).toBe(200);
  expect((await request.get(`/api/v2/campaigns/${cid}`)).status()).toBe(404);
  expect((await request.get(`/api/v2/maps/${mapId}`)).status()).toBe(404);
  expect((await request.get(`/api/v2/library/definitions/${defId}`)).status()).toBe(404);

  // --- import the zip through «Импорт данных» (dry run first, then the import)
  await page.reload();
  await page.getByTestId('ws-import').click();
  await expect(page.getByTestId('transfer-import')).toBeVisible();
  await page.getByTestId('import-file').setInputFiles(zipPath);
  await expect(page.getByTestId('import-summary')).toBeVisible();
  await shot(page, 'c-fts-12-02-import-dry-run');
  await page.getByTestId('import-commit').click();
  await expect(page.getByTestId('import-summary')).toHaveClass(/ok/);
  await page.getByTestId('dialog-close').click();
  expect((await request.get(`/api/v2/campaigns/${cid}`)).status()).toBe(200);
  expect((await request.get(`/api/v2/maps/${mapId}`)).status()).toBe(200);
  expect((await request.get(`/api/v2/library/definitions/${defId}`)).status()).toBe(200);

  // --- edit the imported draft in the workspace: references, the story point and its text came back
  await page.getByTestId('campaign-search').fill(NAME);
  await page.getByTestId('campaign-tile').filter({ hasText: NAME }).getByTestId('campaign-open').click();
  await expect(page.getByTestId('campaign-workspace')).toBeVisible();
  await page.getByTestId('ws-tab-links').click();
  await expect(page.getByTestId('placement')).toContainText(`Ключ сторожа ${sfx}`);
  await expect(page.getByTestId('points-overview')).toContainText('Холод');
  await page.getByTestId('ws-tab-scenes').click();
  const thumb = page.getByTestId('scene-card').locator('img').first();
  await expect(thumb).toBeVisible();
  expect(await thumb.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0)).toBe(true);
  await page.getByTestId('ws-tab-params').click();
  await page.getByTestId('campaign-premise').fill('Герои ищут выход из склепа (после переноса).');
  await page.getByTestId('campaign-save').click();
  await expect(page.getByTestId('campaign-save')).toBeDisabled();
  const stored = await (await request.get(`/api/v2/campaigns/${cid}`)).json();
  expect(stored.campaign.premise).toBe('Герои ищут выход из склепа (после переноса).');
  expect(stored.campaign.texts['hall.point1']).toBe('Из-под плит тянет холодом.');

  // --- check and publish behind the in-app confirmation
  await page.getByTestId('ws-tab-check').click();
  await page.getByTestId('validate').click();
  await expect(page.getByTestId('error-count')).toHaveText(/^0 /, { timeout: 20_000 });
  await page.getByTestId('publish').click();
  await page.getByTestId('publish-confirm-ok').click();
  await expect(page.getByTestId('published')).toBeVisible();
  await shot(page, 'c-fts-12-03-published');

  // --- start: listed in «Начать игру» (real UI), and a new game is created from the published version (API)
  await page.goto('/');
  await page.getByTestId('menu-start').click();
  await page.getByTestId('mode-campaign').click();
  await page.getByTestId('mode-no_gm').click();
  await expect(page.getByTestId('catalog-list')).toContainText(NAME);
  await shot(page, 'c-fts-12-04-catalog');
  const game = await request.post('/api/v2/playthroughs', { data: { campaign_id: cid, version: 1, mode: 'solo', setup: {} } });
  expect(game.status()).toBe(201);
  expect((await game.json()).id).toBeTruthy();
});
