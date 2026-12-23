import { expect, test, type APIRequestContext, type Browser, type Page } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';

/**
 * Night task §13 evidence on the real server with the shipped campaigns «Ведьмы» and «Царство теней»:
 * - the menu, the catalog card, the solo game and the public table at 1280×720, 1440×900 and 1920×1080;
 * - the phone of a no-GM game at 320, 360, 390 and 430 px — no screen may scroll sideways;
 * - the Workshop scene preview and map editor with the campaign's own background;
 * - board render timing while zooming at 1920×1080 (rAF frame intervals), written to render.json.
 * Screenshots go to test-results/evidence/matrix (outside Git).
 */

const DIR = path.resolve(import.meta.dirname, '../../test-results/evidence/matrix');
mkdirSync(DIR, { recursive: true });
const P = '/api/v2/play';
const CAMPS = ['witches', 'shadow_kingdom'] as const;
const DESKTOP = [[1280, 720], [1440, 900], [1920, 1080]] as const;
const PHONES = [[320, 640], [360, 740], [390, 844], [430, 932]] as const;

const snap = (page: Page, name: string) => page.screenshot({ path: path.join(DIR, `${name}.png`) });
/** 0.3.2 D2: an opening narration is a screen of its own over the column's map — «to the map» looks at the map
 * without answering it (the narration stays pending, one tap away). */
async function peekMap(page: Page) {
  await expect(page.getByTestId('player-panel')).toBeVisible();
  const peek = page.getByTestId('pp-event-map');
  if (await peek.isVisible()) await peek.click();
}

async function entry(request: APIRequestContext, cid: string) {
  const cat = await (await request.get('/api/v2/catalog')).json() as { campaign_id: string; version: number; name: string }[];
  // Historical art comparisons use the original fair (wt.map.fair).
  if (cid === 'witches') return { campaign_id: cid, version: 1, name: 'Ведьмы' };
  return cat.find((c) => c.campaign_id === cid)!;
}

async function soloGame(request: APIRequestContext, cid: string): Promise<string> {
  const e = await entry(request, cid);
  const lb = await (await request.post(`${P}/lobbies`, { data: { campaign_id: cid, version: e.version, mode: 'solo',
    settings: { hero_count: 1, dice_mode: 'digital', death_mode: 'permadeath', display: true, figures: 'virtual' } } })).json();
  const pid = lb.playthrough_id as string;
  expect((await request.post(`${P}/${pid}/seats/h1/claim`)).status()).toBe(200);
  expect((await request.put(`${P}/${pid}/seats/h1/hero`, { data: { template_id: 'hero_template.ranger.pathfinder', name: 'Ярина' } })).status()).toBe(200);
  expect((await request.post(`${P}/${pid}/seats/h1/ready`, { data: { ready: true } })).status()).toBe(200);
  expect((await request.post(`${P}/${pid}/start`)).status()).toBe(200);
  return pid;
}

/** A no-GM game with the hero on a paired phone: the device credentials for the phone page. */
async function phoneGame(request: APIRequestContext, cid: string) {
  const e = await entry(request, cid);
  const lb = await (await request.post(`${P}/lobbies`, { data: { campaign_id: cid, version: e.version, mode: 'no_gm',
    settings: { hero_count: 1, dice_mode: 'digital', death_mode: 'permadeath', display: true, figures: 'virtual' } } })).json();
  const pid = lb.playthrough_id as string;
  const inv = await (await request.post(`${P}/${pid}/invitations`, { data: { role: 'hero' } })).json();
  const paired = await (await request.post(`${P}/pair`, { data: { code: inv.code, name: 'Телефон' } })).json();
  const auth = { headers: { Authorization: `Bearer ${paired.token}` } };
  expect((await request.post(`${P}/${pid}/seats/h1/claim`, auth)).status()).toBe(200);
  expect((await request.put(`${P}/${pid}/seats/h1/hero`, { ...auth, data: { template_id: 'hero_template.mage.cryomancer', name: 'Олеся' } })).status()).toBe(200);
  expect((await request.post(`${P}/${pid}/seats/h1/ready`, { ...auth, data: { ready: true } })).status()).toBe(200);
  expect((await request.post(`${P}/${pid}/start`)).status()).toBe(200);
  return { pid, cred: { device_id: paired.device_id as string, token: paired.token as string, name: 'Телефон' } };
}

async function noSideScroll(page: Page, what: string) {
  const [sw, iw] = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(sw, `${what}: the page scrolls sideways`).toBeLessThanOrEqual(iw + 1);
}

test('§13 desktop sizes: menu, catalog card, solo game and public table of both campaigns', async ({ page, request }) => {
  test.setTimeout(240_000);
  const games = Object.fromEntries(await Promise.all(CAMPS.map(async (c) => [c, await soloGame(request, c)] as const)));
  for (const [w, h] of DESKTOP) {
    await page.setViewportSize({ width: w, height: h });
    await page.goto('/');
    await expect(page.getByTestId('main-menu')).toBeVisible();
    await snap(page, `${w}x${h}-menu`);
    for (const cid of CAMPS) {
      const e = await entry(request, cid);
      await page.goto('/start?mode=no_gm');
      await page.getByTestId('catalog-list').locator('li', { hasText: e.name }).getByTestId('catalog-choose').click();
      await expect(page.getByTestId('campaign-detail')).toBeVisible();
      await snap(page, `${w}x${h}-${cid}-card`);
      await page.goto(`/game?playthrough=${games[cid]}`);
      await peekMap(page);
      await expect(page.getByTestId('board-canvas').first()).toBeVisible();
      await page.waitForTimeout(600);                       // the background picture loads
      await snap(page, `${w}x${h}-${cid}-solo`);
      await noSideScroll(page, `${cid} solo ${w}`);
      await page.goto(`/table/${games[cid]}`);
      await expect(page.getByTestId('table-board')).toBeVisible();
      await page.waitForTimeout(600);
      await snap(page, `${w}x${h}-${cid}-table`);
    }
  }
});

async function phonePage(browser: Browser, w: number, h: number, cred: object) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 });
  await ctx.addInitScript(([c]) => localStorage.setItem('tb.v2.device', c as string), [JSON.stringify(cred)]);
  const p = await ctx.newPage();
  await p.goto('/phone');
  return { ctx, p };
}

test('§13 phone widths 320–430: the hero phone of both campaigns, nothing scrolls sideways', async ({ browser, request }) => {
  test.setTimeout(240_000);
  for (const cid of CAMPS) {
    const { cred } = await phoneGame(request, cid);
    for (const [w, h] of PHONES) {
      const { ctx, p } = await phonePage(browser, w, h, cred);
      await expect(p.getByTestId('board-canvas').or(p.getByTestId('phone-narrative')).or(p.locator('[data-testid^="phone-"]')).first()).toBeVisible();
      await p.waitForTimeout(800);
      // the opening narration starts in sight: the focused answer button must not scroll its beginning away
      const text = p.getByTestId('narrative-text');
      await expect(text).toBeVisible();
      const [tb, db] = [await text.boundingBox(), await p.getByTestId('pp-dock').boundingBox()];
      expect(tb!.y, `${cid} ${w}: the narration begins under the map`).toBeGreaterThanOrEqual(db!.y - 1);
      await expect(p.getByTestId('pause-ack')).toBeFocused();
      await p.screenshot({ path: path.join(DIR, `phone${w}-${cid}.png`) });
      await noSideScroll(p, `${cid} phone ${w}`);
      await ctx.close();
    }
  }
});

test('§11 the Workshop shows the campaign background: scene preview and map editor', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  for (const [cid, map] of [['witches_spoon', 'sp.map.fair.n33'], ['shadow_kingdom', 'sk.map.street']] as const) {
    // the previews draw the picture on a canvas: the proof is the media request by the map's own image id
    const bg = (p: Page) => p.waitForResponse((r) => r.url().endsWith(`/media/${map}.bg`) && r.status() === 200);
    let got = bg(page);
    await page.goto(`/workshop/campaigns/${cid}?tab=events`);
    await got;
    await page.waitForTimeout(500);
    await snap(page, `workshop-${cid}-scene`);
    got = bg(page);
    await page.goto(`/workshop/maps/${encodeURIComponent(map)}`);
    await got;
    await page.waitForTimeout(500);
    await snap(page, `workshop-${cid}-map`);
  }
});

test('§11 board render timing at 1920×1080 while zooming (both campaigns)', async ({ page, request, browserName }) => {
  const out: Record<string, unknown> = {};
  await page.setViewportSize({ width: 1920, height: 1080 });
  for (const cid of CAMPS) {
    const pid = await soloGame(request, cid);
    await page.goto(`/game?playthrough=${pid}`);
    await peekMap(page);
    const canvas = page.getByTestId('board-canvas').first();
    await expect(canvas).toBeVisible();
    await page.waitForTimeout(800);
    await canvas.focus();
    for (const rate of browserName === 'chromium' ? [1, 6] : [1]) {        // CPU throttling is a Chromium (CDP) feature
    const cdp = browserName === 'chromium' ? await page.context().newCDPSession(page) : null;
    await cdp?.send('Emulation.setCPUThrottlingRate', { rate });
    const t = await page.evaluate(async () => {
      const frames: number[] = [];
      let last = performance.now();
      let on = true;
      const tick = (now: number) => { frames.push(now - last); last = now; if (on) requestAnimationFrame(tick); };
      requestAnimationFrame(tick);
      const el = document.activeElement as HTMLElement;
      const board = el.closest('.board') as HTMLElement;
      let zooms = 0;
      const mo = new MutationObserver(() => { zooms++; });
      mo.observe(board, { attributes: true, attributeFilter: ['data-z'] });
      for (let i = 0; i < 24; i++) {
        el.dispatchEvent(new KeyboardEvent('keydown', { key: i % 12 < 6 ? '+' : '-', bubbles: true }));
        await new Promise((r) => setTimeout(r, 50));
      }
      on = false;
      mo.disconnect();
      const s = frames.slice(1).sort((a, b) => a - b);
      const q = (p: number) => Math.round(s[Math.min(s.length - 1, Math.floor(p * s.length))] * 10) / 10;
      return { frames: s.length, p50_ms: q(0.5), p95_ms: q(0.95), max_ms: q(1), over_33ms: s.filter((x) => x > 33.4).length, zoom_redraws: zooms };
    });
    await cdp?.send('Emulation.setCPUThrottlingRate', { rate: 1 });
    await cdp?.detach();
    out[`${cid}@${browserName}@cpu${rate}x`] = { ...t, viewport: '1920x1080', dpr: await page.evaluate(() => devicePixelRatio) };
    expect(t.frames).toBeGreaterThan(5);
    expect(t.zoom_redraws, 'the keys really zoom the map').toBeGreaterThan(10);
    }
  }
  out.note = 'rAF frame intervals while zooming 24 steps, 50 ms apart, on the development PC (headless Chromium, vsync 60 Hz). '
    + 'cpu6x = Chromium CPU throttling ×6, a rough stand-in only: the weak target PC itself is NOT TESTED.';
  writeFileSync(path.join(DIR, `render-${browserName}.json`), JSON.stringify(out, null, 1));
});
