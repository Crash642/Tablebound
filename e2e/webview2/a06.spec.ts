// Targeted A-06 check inside the REAL WebView2 window of desktop/launcher.py (over CDP),
// separate from the general WebGL2 self-test. Run: desktop/check_webview2_a06.ps1 (docs/PACKAGING_SPIKE.md).
import { chromium, expect, request as pwRequest, test } from '@playwright/test';
import { freshCampaign, mapLum } from '../tests/helpers';

test('WebView2: A-06 — failed and slow fog masks', async () => {
  const BASE = process.env.TB_BASE!;
  const api = await pwRequest.newContext({ baseURL: BASE });
  const sid = await freshCampaign(api);
  const cmd = (type: string, payload: object) =>
    api.post(`/api/sessions/${sid}/commands`, { data: { command_id: crypto.randomUUID(), type, payload } });
  const st = await (await api.get(`/api/sessions/${sid}/state`)).json();
  const crypt = Object.values(st.scenes as Record<string, any>).find((s) => s.name.startsWith('Склеп'));
  const vaultId = Object.values(crypt.regions as Record<string, any>).find((r) => r.name === 'Хранилище').id;
  const region = (mode: string) => cmd('fog.region', { scene_id: crypt.id, region_id: vaultId, mode });

  const browser = await chromium.connectOverCDP(process.env.TB_CDP!);
  let page = browser.contexts()[0]?.pages()[0];
  for (let i = 0; !page && i < 40; i++) { await new Promise((f) => setTimeout(f, 250)); page = browser.contexts()[0]?.pages()[0]; }
  if (!page) throw new Error('no WebView2 page');
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto(`${BASE}/display`);
  const info = await page.evaluate(() => {
    const gl = document.createElement('canvas').getContext('webgl2')!;
    const d = gl.getExtension('WEBGL_debug_renderer_info');
    return { ua: navigator.userAgent, renderer: d ? gl.getParameter(d.UNMASKED_RENDERER_WEBGL) : 'n/a' };
  });
  console.log('WEBVIEW2', JSON.stringify(info));
  expect(info.ua).toContain('Edg/');
  await cmd('scene.publish', { scene_id: crypt.id });
  await cmd('blackout.set', { on: false });
  const vault = { x: 1750, y: 1150 }, hall = { x: 385, y: 280 };
  await region('reveal');
  await expect.poll(() => mapLum(page, vault.x, vault.y)).toBeGreaterThan(30);

  // 1) slow mask: a hide goes dark at once
  await page.route('**/fog.png*', async (r) => { await new Promise((f) => setTimeout(f, 2500)); await r.continue().catch(() => {}); });
  await region('hide');
  await expect.poll(() => mapLum(page, vault.x, vault.y), { timeout: 700 }).toBe(0);
  await expect.poll(() => mapLum(page, hall.x, hall.y), { timeout: 5000 }).toBeGreaterThan(60);
  await page.unroute('**/fog.png*');
  await region('reveal');
  await expect.poll(() => mapLum(page, vault.x, vault.y)).toBeGreaterThan(30);

  // 2) failed mask (the auditor's scenario): dark until the server answers again
  let fail = true;
  await page.route('**/fog.png*', (r) => (fail ? r.fulfill({ status: 500, body: 'down' }) : r.continue()));
  await region('hide');
  await expect.poll(() => mapLum(page, vault.x, vault.y), { timeout: 4000 }).toBe(0);
  expect(await mapLum(page, hall.x, hall.y)).toBe(0);
  for (let t = 0; t < 4; t++) { // stays dark while failing — the auditor saw the old frame here for 6 s
    await page.waitForTimeout(1000);
    expect(await mapLum(page, vault.x, vault.y)).toBe(0);
  }
  fail = false;
  await expect.poll(() => mapLum(page, hall.x, hall.y), { timeout: 10_000 }).toBeGreaterThan(60);
  expect(await mapLum(page, vault.x, vault.y)).toBe(0);
});
