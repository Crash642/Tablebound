import { expect, test } from '@playwright/test';
import { deflateSync } from 'node:zlib';
import { pickHero, publishCampaign, shot, viewOf } from './helpers';

/**
 * 0.3.2 §5 — the Workshop card of an existing entity and the complaint «медиа прикреплено, но не видно», followed
 * through the whole chain: UI (card + upload) → request → answer → save → reopen → a new published version → the game.
 * Root cause found (store/test_ws_uploaded_icon_in_game.py): the game's view named only media-pack icons and dropped an
 * image uploaded from a file. Also checked here: readable numbers in words, no technical ids, direct description edit.
 */
function png(w: number, h: number, rgb: [number, number, number]): Buffer {
  const crcT = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
  const crc = (b: Buffer) => { let c = 0xffffffff; for (const x of b) c = crcT[(c ^ x) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
  const chunk = (type: string, data: Buffer) => { const len = Buffer.alloc(4); len.writeUInt32BE(data.length); const td = Buffer.concat([Buffer.from(type), data]); const c = Buffer.alloc(4); c.writeUInt32BE(crc(td)); return Buffer.concat([len, td, c]); };
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 2;
  const raw = Buffer.alloc((w * 3 + 1) * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const o = y * (w * 3 + 1) + 1 + x * 3; raw[o] = rgb[0]; raw[o + 1] = (x * 8) & 255; raw[o + 2] = rgb[2]; }
  return Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), chunk('IHDR', ihdr), chunk('IDAT', deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]);
}

test('entity card: picture, role, numbers in words, description edited in place; an uploaded icon survives save, reopen and reaches the game', async ({ page, request }) => {
  const clone = await request.post('/api/v2/library/definitions/enemy.bandit.thug/clone', { data: { name: `Громила с портретом ${Date.now() % 100000}` } });
  expect(clone.status(), await clone.text()).toBeLessThan(300);
  const C = ((await clone.json()) as { definition?: { id: string }; id?: string });
  const id = C.definition?.id ?? C.id!;
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`/workshop/content/${encodeURIComponent(id)}`);
  const card = page.getByTestId('entity-card');
  await expect(card).toBeVisible();
  await expect(page.getByTestId('entity-name')).toContainText('Громила с портретом');
  await expect(card.getByTestId('card-role')).toContainText(/Роль/);
  await expect(card.getByTestId('card-hp')).toContainText(/\d+/);
  await expect(card.getByTestId('card-attack').first()).toContainText(/урон \d+/);
  const stats = (await page.getByTestId('entity-stats').textContent()) ?? '';
  expect(stats, 'no technical ids in the card').not.toMatch(/\b(enemy|effect|ability)\.[a-z_]+|apply_effect|undead\b/);
  await shot(page, 'ws-01-entity-card-before');

  // attach an icon from a local file on the icon slot (replacing the pack id the original had)
  const att = page.getByTestId('media-attachment').filter({ has: page.locator('[data-testid="media-slot"] option:checked[value="icon"]') });
  let target = att.first();
  if (!(await att.count())) {
    await page.getByTestId('add-media').click();
    target = page.getByTestId('media-attachment').last();
    await target.getByTestId('media-slot').selectOption('icon');
  }
  const [up] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/api/assets') && r.request().method() === 'POST'),
    target.getByTestId('media-file').setInputFiles({ name: 'portrait.png', mimeType: 'image/png', buffer: png(64, 64, [180, 40, 30]) }),
  ]);
  expect(up.status()).toBe(200);
  const sha = ((await up.json()) as { id: string }).id;
  expect(sha).toMatch(/^[0-9a-f]{64}$/);
  await expect(target.getByTestId('media-preview')).toBeVisible();
  await expect(page.getByTestId('entity-picture')).toHaveAttribute('data-src-kind', 'upload');
  // an upload has no licence: the export would leave it out — the author marks it as their own work
  await expect(target.getByTestId('media-license')).toHaveAttribute('data-exportable', 'false');
  await target.getByTestId('media-own').check();
  await expect(target.getByTestId('media-license')).toHaveAttribute('data-exportable', 'true');
  // the description, edited right in the card
  await page.getByTestId('entity-flavor').fill('Широкоплечий громила с перебитым носом.');
  await page.getByTestId('save').click();
  await expect(page.getByTestId('card-msg')).toBeVisible();
  await expect(page.getByTestId('def-version')).toContainText('2');
  await shot(page, 'ws-02-entity-card-saved');

  // reopen: the stored definition carries the uploaded icon and the description
  await page.reload();
  await expect(page.getByTestId('entity-picture')).toHaveAttribute('data-src-kind', 'upload');
  await expect(page.getByTestId('entity-picture')).toHaveJSProperty('complete', true);
  expect(await page.getByTestId('entity-picture').evaluate((i: HTMLImageElement) => i.naturalWidth)).toBe(64);
  await expect(page.getByTestId('entity-flavor')).toHaveValue('Широкоплечий громила с перебитым носом.');
  const stored = (await (await request.get(`/api/v2/library/definitions/${encodeURIComponent(id)}`)).json()) as { definition: { media: { icon: string }; flavor: string } };
  expect(stored.definition.media.icon).toBe(sha);

  // a new published campaign version with this enemy: the game's view names the uploaded icon, the combat card shows it
  const camp = await publishCampaign(request, 'wsmedia', { enemy: true, enemyRef: id, maxHeroes: 1 });
  await page.goto(`/game?campaign=${encodeURIComponent(camp.id)}&version=1&mode=no_gm`);
  await page.getByTestId('devices-pc').check();
  await page.getByTestId('lobby-count').fill('1');
  await page.getByTestId('lobby-next').click();
  await pickHero(page, 'solo-h1', { index: 1 });
  await page.getByTestId('solo-h1-name').fill('Ирма');
  await page.getByTestId('solo-h1-ready').click();
  await page.getByTestId('lobby-start').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  const pid = new URL(page.url()).searchParams.get('playthrough')!;
  const v = await viewOf(request, pid);
  expect((v.view.names as Record<string, { icon?: string | null }>)[id]?.icon, 'the uploaded icon reaches the game view').toBe(sha);
  const ack = page.getByTestId('pause-ack');
  if (await ack.isVisible().catch(() => false)) await ack.click();
  await expect(page.getByTestId('combat-cards')).toBeVisible();
  await expect(page.getByTestId('combat-card-img')).toBeVisible();
  expect(await page.getByTestId('combat-card-img').evaluate((i: HTMLImageElement) => i.naturalWidth)).toBe(64);
  await shot(page, 'ws-03-in-game-combat-card');

  // export: the marked upload goes into the package, nothing is reported left out — on the server and on the screen
  const ex = await request.get(`/api/v2/campaigns/${encodeURIComponent(camp.id)}/export`);
  expect(ex.status()).toBe(200);
  // (a fresh test data folder has no media pack imported, so sounds of the pack may be listed as not local — honest)
  const warns = JSON.parse(ex.headers()['x-export-warnings'] ?? '[]') as { code: string; asset_id?: string }[];
  expect(warns.filter((w) => w.asset_id === sha || w.code === 'media_license_unknown')).toEqual([]);
  expect((await ex.body()).includes(Buffer.from(`media/${sha}.png`))).toBe(true);
  await page.goto(`/workshop/campaigns/${encodeURIComponent(camp.id)}?tab=check`);
  const [dl] = await Promise.all([page.waitForEvent('download'), page.getByTestId('campaign-export').click()]);
  expect(dl.suggestedFilename()).toMatch(/\.campaign\.zip$/);
  // the screen lists exactly what the server left out (the header a plain download link never showed)
  if (warns.length) {
    await expect(page.getByTestId('campaign-export-warnings').locator('li')).toHaveCount(new Set(warns.map((w) => w.code)).size);
    await expect(page.getByTestId('campaign-export-warnings').locator('li[data-code="media_license_unknown"]')).toHaveCount(0);
  } else await expect(page.getByTestId('campaign-export-clean')).toBeVisible();
  await page.getByTestId(warns.length ? 'campaign-export-warnings' : 'campaign-export-clean').scrollIntoViewIfNeeded();
  await shot(page, 'ws-04-export-complete');
});
