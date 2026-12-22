import { expect, test, type APIRequestContext, type Locator, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { clickCell, publishCampaign, shot, SHOTS, viewOf, shownPixel, pickHero } from './helpers';

/**
 * D0 (main menu), D1 (preparation as modals over the menu, the shared settings) and D2 (the solo 75/25 screen with
 * the clean public field and the physical-figure highlights) through the real UI, the real API and the real engine.
 * The empty-menu check lives in a0-empty-menu.spec.ts, which sorts first and so sees the run's fresh data folder.
 */
const DIR = resolve(SHOTS, '..', 'd0d2');
mkdirSync(DIR, { recursive: true });
const snap = (page: Page, name: string) => page.screenshot({ path: `${DIR}/${name}.png` });

/** An unexplored cell of the current scene (from the computer's own view: explored mask). */
async function fogCell(request: APIRequestContext, pid: string): Promise<{ x: number; y: number }> {
  const v = (await viewOf(request, pid)).view as unknown as { scene: { explored?: string[] } };
  const ex = v.scene.explored ?? [];
  for (let y = ex.length - 1; y >= 0; y--) for (let x = ex[y].length - 1; x >= 1; x--) if (ex[y][x] !== '1' && ex[y][x - 1] !== '1') return { x, y };
  throw new Error('no fogged cell');
}

/** Board cell (fractional) -> canvas pixel through the board's own transform (data-z/ox/oy, CSS px). */
async function cellOnCanvas(board: Locator, cx: number, cy: number): Promise<boolean> {
  const [z, ox, oy] = await Promise.all(['data-z', 'data-ox', 'data-oy'].map(async (a) => Number(await board.getAttribute(a))));
  const box = (await board.locator('canvas[role="application"]').boundingBox())!;
  const px = ox + cx * 48 * z, py = oy + cy * 48 * z;
  return px >= 2 && py >= 2 && px < box.width - 60 && py < box.height - 2;
}

async function pixel(board: Locator, cx: number, cy: number): Promise<number[]> {
  return shownPixel(board, cx, cy);   // what is on screen (WebKit's getImageData differs from its picture)
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
async function settings(request: APIRequestContext, patch: (s: Record<string, any>) => void) {
  const s = await (await request.get('/api/settings')).json();
  patch(s);
  const r = await request.put('/api/settings', { data: s });
  expect(r.status(), await r.text()).toBe(200);
}

test('D0 U29/U03/U30: the aurora visibly moves; full screen on and off (button, Esc); the layout follows the window', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto('/');
  await expect(page.getByTestId('main-menu')).toBeVisible();
  // the aurora drifts: its band moves by a visible amount within a few seconds (not a sub-pixel shimmer)
  const band = page.locator('.tb-aurora.a1');
  const x0 = (await band.boundingBox())!.x;
  await page.waitForTimeout(3000);
  const x1 = (await band.boundingBox())!.x;
  expect(Math.abs(x1 - x0), 'aurora moved').toBeGreaterThan(4);
  // the layout is not pinned to the first window size: maximizing re-flows the columns (U30)
  const col = page.locator('.tb-menu-col');
  const before = (await col.boundingBox())!;
  await page.setViewportSize({ width: 1920, height: 1080 });
  await expect.poll(async () => (await col.boundingBox())!.x).toBeGreaterThan(before.x + 200);
  const nav = (await page.getByTestId('menu-exit').boundingBox())!;
  expect(nav.x + nav.width).toBeLessThanOrEqual(1920);
  expect(nav.y + nav.height).toBeLessThanOrEqual(1080);
  await page.setViewportSize({ width: 1280, height: 720 });
  await expect.poll(async () => Math.round((await col.boundingBox())!.x)).toBe(Math.round(before.x));
  // full screen: an explicit control, Esc returns to the window
  const fs = page.getByTestId('menu-fullscreen');
  await expect(fs).toBeVisible();
  await fs.click();
  await expect.poll(() => page.evaluate(() => !!document.fullscreenElement)).toBe(true);
  await expect(fs).toHaveAttribute('aria-pressed', 'true');
  await snap(page, 'd0-fullscreen');
  await page.keyboard.press('Escape');
  await expect.poll(() => page.evaluate(() => !!document.fullscreenElement)).toBe(false);
  await expect(fs).toHaveAttribute('aria-pressed', 'false');
});

test('D1: modes (AI locked), catalog filters, content card, params, back/close, Escape', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'dflow');
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/');
  await page.getByTestId('menu-start').click();
  await expect(page.getByTestId('main-menu')).toBeAttached();   // the modal opens OVER the menu
  await expect(page.getByTestId('mode-ai_dynamic')).toBeDisabled();
  await snap(page, 'd1-mode');
  // 0.3.0 (owner's decision): the first choice is the kind of game; with/without a GM is asked inside a campaign
  await expect(page.getByTestId('mode-campaign')).toBeVisible();
  await expect(page.getByTestId('mode-free_table')).toBeVisible();
  await expect(page.getByTestId('mode-no_gm')).toHaveCount(0);
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('mode-campaign')).toHaveCount(0);
  await page.goto('/');
  await page.getByTestId('menu-start').click();
  await page.getByTestId('mode-campaign').click();   // 0.3.0: a campaign first, then with/without a GM
  await page.getByTestId('mode-no_gm').click();

  // real filters over the real catalog
  await expect(page.getByTestId('catalog-list')).toContainText(camp.name);
  await page.getByTestId('catalog-search').fill('zzz-nothing-like-this');
  await expect(page.getByTestId('catalog-none')).toBeVisible();
  await page.getByTestId('catalog-search').fill(camp.name);
  await expect(page.getByTestId('catalog-list').locator('li')).toHaveCount(1);
  await snap(page, 'd1-catalog-filtered');
  await page.getByTestId('start-back').click();
  await expect(page.getByTestId('mode-no_gm')).toBeVisible();
  await page.getByTestId('mode-no_gm').click();
  await page.getByTestId('catalog-list').locator('li', { hasText: camp.name }).getByTestId('catalog-choose').click();

  // the content card: public text only, voiceover honestly absent
  await expect(page.getByTestId('campaign-detail')).toContainText('Публичная завязка');
  await expect(page.getByTestId('detail-voice')).toBeVisible();
  await snap(page, 'd1-detail');
  await page.getByTestId('detail-prepare').click();

  // party parameters
  await expect(page.getByTestId('lobby-step1')).toBeVisible();
  await expect(page.getByTestId('devices-pc')).toBeChecked();   // solo works without a phone by default
  await expect(page.getByTestId('lobby-voice-on')).toBeDisabled();
  await page.getByTestId('lobby-count').fill('2');
  await page.getByTestId('lobby-dice-digital').check();
  await page.getByTestId('lobby-figures-physical').check();
  await snap(page, 'd1-params');
  await page.getByTestId('lobby-next').click();
  await expect(page.getByTestId('lobby-step2')).toBeVisible();
  await snap(page, 'd1-participants');
  await page.getByTestId('lobby-back-settings').click();
  await expect(page.getByTestId('lobby-step1')).toBeVisible();
  await expect(page.getByTestId('lobby-figures-physical')).toBeChecked();
});

test('D1 free table: no game master and no phone required — the heroes are led from this computer', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/');
  await page.getByTestId('menu-start').click();
  await page.getByTestId('mode-free_table').click();
  await expect(page.getByTestId('start-catalog')).toContainText('Придорожный тракт');
  await page.getByTestId('catalog-list').locator('li', { hasText: 'Придорожный тракт' }).getByTestId('catalog-choose').click();
  await page.getByTestId('detail-prepare').click();
  await expect(page.getByTestId('lobby-step1')).toBeVisible();
  // no GM by default; this computer leads the heroes; a GM and phones stay optional
  await expect(page.getByTestId('lobby-gm-none')).toBeChecked();
  await expect(page.getByTestId('lobby-gm-with')).toBeEnabled();
  await expect(page.getByTestId('devices-pc')).toBeChecked();
  await expect(page.getByTestId('devices-phones')).toBeEnabled();
  await snap(page, 'd1-free-table-params');
  await page.getByTestId('lobby-gm-with').check();
  await expect(page.getByTestId('param-control')).toHaveCount(0);
  await page.getByTestId('lobby-gm-none').check();
  await expect(page.getByTestId('devices-pc')).toBeChecked();
  await page.getByTestId('lobby-count').fill('1');
  await page.getByTestId('lobby-next').click();
  // the seats are filled on this computer: no QR, no pairing code
  await expect(page.getByTestId('lobby-step2')).toBeVisible();
  await expect(page.getByTestId('solo-h1-pick')).toBeVisible();
  await expect(page.locator('[data-testid="lobby-invite"], [data-testid="lobby-pairing"]')).toHaveCount(0);
});

test('D1-07: the form offers only the death rules the campaign allows; nothing is created by a refusal', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'lenient', { deathModes: ['lenient'] });
  await page.goto(`/game?campaign=${encodeURIComponent(camp.id)}&version=1&mode=no_gm`);
  await expect(page.getByTestId('lobby-death-permadeath')).toBeDisabled();
  await expect(page.getByTestId('lobby-death-lenient')).toBeChecked();
  await page.getByTestId('devices-pc').check();
  await page.getByTestId('lobby-next').click();
  await expect(page.getByTestId('lobby-step2')).toBeVisible();
  const pid = new URL(page.url()).searchParams.get('playthrough')!;
  expect(((await (await request.get(`/api/v2/play/${pid}/lobby`)).json()) as { settings: { death_mode: string } }).settings.death_mode).toBe('lenient');
  // a hand-made invalid request is refused before anything exists
  const bad = await request.post('/api/v2/play/lobbies', { data: { campaign_id: camp.id, version: 1, mode: 'solo',
    settings: { hero_count: 1, dice_mode: 'digital', death_mode: 'permadeath', display: false, figures: 'virtual' } } });
  expect(bad.status()).toBe(422);   // 'nothing created' is asserted on the store in tests/play/test_d1_launch_rules.py
});

test('D1 settings: grid contrast and highlight time persist; the preview follows', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/settings');
  await expect(page.getByTestId('settings-modal')).toBeVisible();
  await page.getByTestId('settings-tab-game').click();
  await expect(page.getByTestId('setting-grid-contrast')).toHaveValue('75');   // default
  await expect(page.getByTestId('setting-highlight-time')).toHaveValue('10');
  await page.getByTestId('setting-grid-contrast').fill('40');
  await expect(page.getByTestId('setting-grid-contrast-value')).toContainText('40');
  await page.getByTestId('setting-highlight-time').selectOption('5');
  await snap(page, 'd1-settings-game');
  await expect.poll(async () => (await (await page.request.get('/api/settings')).json()).gameplay)
    .toMatchObject({ grid_contrast: 40, figure_highlight_s: 5 });
  await page.reload();
  await page.getByTestId('settings-tab-game').click();
  await expect(page.getByTestId('setting-grid-contrast')).toHaveValue('40');
  await expect(page.getByTestId('setting-highlight-time')).toHaveValue('5');
  await page.getByTestId('settings-tab-sound').click();
  for (const id of ['vol-master', 'vol-music', 'vol-sfx', 'vol-voice']) await expect(page.getByTestId(id)).toBeVisible();
  const r = await page.request.get('/api/settings');
  const s = await r.json();
  s.gameplay.grid_contrast = 75; s.gameplay.figure_highlight_s = 10;
  expect((await page.request.put('/api/settings', { data: s })).status()).toBe(200);
});

test('D2 solo: 75/25, clean public field, physical-figure highlights expire without ending the turn, contrast', async ({ page, request }) => {
  await settings(request, (s) => { s.gameplay.figure_highlight_s = 3; });
  const camp = await publishCampaign(request, 'dsolo');
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`/game?campaign=${encodeURIComponent(camp.id)}&version=1&mode=no_gm`);
  await page.getByTestId('devices-pc').check();
  await page.getByTestId('lobby-count').fill('1');
  await page.getByTestId('lobby-figures-physical').check();
  await page.getByTestId('lobby-next').click();
  await pickHero(page, 'solo-h1', { index: 1 });
  await page.getByTestId('solo-h1-name').fill('Ирма');
  await page.getByTestId('solo-h1-ready').click();
  await page.getByTestId('lobby-start').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  const pid = new URL(page.url()).searchParams.get('playthrough')!;

  // the split: about three quarters field, one quarter the same player panel as the phone
  const field = await page.getByTestId('field').boundingBox();
  const panel = await page.getByTestId('player-panel').boundingBox();
  expect(field && panel).toBeTruthy();
  const share = field!.width / (field!.width + panel!.width);
  expect(share).toBeGreaterThan(0.68);
  expect(share).toBeLessThan(0.8);

  // the public field: no HUD, no buttons, no personal marks, physical heroes not drawn again
  const fb = page.getByTestId('field-board');
  await expect(fb).toHaveAttribute('data-public', '1');
  await expect(fb).toHaveAttribute('data-heroes-drawn', '0');
  await expect(fb).toHaveAttribute('data-grid-contrast', '75');
  await expect(page.getByTestId('field').locator('button')).toHaveCount(0);
  await expect(page.getByTestId('field').getByTestId('turn-bar')).toHaveCount(0);

  // placement after the real map opened: highlight, repeat, «table ready»
  await expect(page.getByTestId('placement')).toBeVisible();
  await snap(page, 'd2-solo-placement');
  await expect(page.getByTestId('field-place')).toHaveCount(0, { timeout: 6000 });   // 3 s, by itself
  await page.getByTestId('place-again').click();
  await expect(page.getByTestId('field-place')).toHaveCount(1);
  await page.getByTestId('place-ready').click();
  await expect(page.getByTestId('placement')).toHaveCount(0);

  // an accepted move highlights start and destination for 3 s; the turn is NOT ended by the timer
  const before = await viewOf(request, pid);
  await clickCell(page.getByTestId('board'), 1, 0);
  await page.getByTestId('act-move').click();
  await expect(page.getByTestId('field-highlight')).toHaveAttribute('data-x', '1');
  await expect(page.getByTestId('field-highlight-from')).toHaveAttribute('data-x', '0');
  await snap(page, 'd2-solo-highlight');
  await expect(page.getByTestId('field-highlight')).toHaveCount(0, { timeout: 6000 });
  const after = await viewOf(request, pid);
  expect(after.view.round).toBe(before.view.round);
  expect((after.view.turn as { active: string }).active).toBe((before.view.turn as { active: string }).active);
  await expect(page.getByTestId('end-turn')).toBeEnabled();

  // three contrast levels reach the field; real canvas pixels: the closed fog is opaque on BOTH maps (no art shows
  // through) and the grid is drawn over the fog, stronger with the contrast (audit D2-01/02)
  const FOG = [7, 8, 10];
  const fogLine: Record<number, number> = {};
  for (const c of [10, 75, 100]) {
    await settings(request, (s) => { s.gameplay.grid_contrast = c; });
    await page.reload();
    await expect(page.getByTestId('field-board')).toHaveAttribute('data-grid-contrast', String(c));
    const fc = await fogCell(request, pid);
    for (const id of ['field-board', 'board']) {
      const b = page.getByTestId(id);
      if (!(await cellOnCanvas(b, fc.x, fc.y))) continue;
      expect(await pixel(b, fc.x + 0.5, fc.y + 0.5), `${id}: hidden cell interior is the closed fog`).toEqual(FOG);
    }
    const line = await pixel(page.getByTestId('field-board'), fc.x, fc.y + 0.5);
    expect(line, 'the grid is visible over the fog').not.toEqual(FOG);
    fogLine[c] = line[0] + line[1] + line[2];
    await snap(page, `d2-solo-contrast-${c}`);
  }
  expect(fogLine[100]).toBeGreaterThan(fogLine[10]);

  // the table window in a NEW browser context (no shared storage) knows the figures are physical — from the server
  const tctx = await page.context().browser()!.newContext({ viewport: { width: 1280, height: 720 } });
  const table = await tctx.newPage();
  await table.goto(`/table/${pid}`);
  await expect(table.getByTestId('table-board')).toHaveAttribute('data-heroes-drawn', '0');
  await expect(table.getByTestId('table-place')).toHaveCount(1);          // placement cells on opening the map

  // save, leave, continue the SAME map: a new entry — place the figures again (audit D1/D2-04)
  const rev = (await viewOf(request, pid)).revision;
  expect((await request.post(`/api/v2/play/${pid}/save-and-finish`, { data: { expected_revision: rev } })).status()).toBe(200);
  await expect(page.getByTestId('game-closed')).toBeVisible();            // 0.3.3 S1: the open screen learns of it first
  await page.goto(`/game?playthrough=${pid}`);
  await page.getByTestId('continue-pc').click();                          // D1-06: keep this computer
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  await expect(page.getByTestId('placement')).toBeVisible();
  await expect(table.getByTestId('table-place')).toHaveCount(1);          // the table window follows by itself
  await tctx.close();
  for (const [w, h] of [[1280, 720], [1920, 1080]] as const) {
    await page.setViewportSize({ width: w, height: h });
    await expect(page.getByTestId('player-panel')).toBeVisible();
    await snap(page, `d2-solo-${w}x${h}`);
  }
  await settings(request, (s) => { s.gameplay.figure_highlight_s = 10; s.gameplay.grid_contrast = 75; });
});

// §8: the scene's light atmosphere — drawn over the map at a steady frame rate, takes no click, changes no geometry,
// and is gone with reduced motion; a scene without it draws nothing extra
test('§8 atmosphere: mist and embers over the map move, take no click, keep the geometry; reduced motion stops them', async ({ browser, request }) => {
  const camp = await publishCampaign(request, 'atmo', { ambience: ['mist', 'embers'], maxHeroes: 1 });
  const cat = await (await request.get('/api/v2/catalog')).json() as { campaign_id: string; version: number }[];
  const ver = cat.find((c) => c.campaign_id === camp.id)!.version;
  const P = '/api/v2/play';
  const lb = await (await request.post(`${P}/lobbies`, { data: { campaign_id: camp.id, version: ver, mode: 'solo',
    settings: { hero_count: 1, dice_mode: 'digital', death_mode: 'permadeath', display: false, figures: 'virtual' } } })).json();
  const pid = lb.playthrough_id as string;
  expect((await request.post(`${P}/${pid}/seats/h1/claim`)).status()).toBe(200);
  expect((await request.put(`${P}/${pid}/seats/h1/hero`, { data: { template_id: 'hero_template.berserker.raging', name: 'Ирма' } })).status()).toBe(200);
  expect((await request.post(`${P}/${pid}/seats/h1/ready`, { data: { ready: true } })).status()).toBe(200);
  expect((await request.post(`${P}/${pid}/start`)).status()).toBe(200);
  expect(((await viewOf(request, pid)).view as { scene: { ambience?: string[] } }).scene.ambience).toEqual(['mist', 'embers']);

  for (const reduce of [false, true] as const) {
    const ctx = await browser.newContext({ reducedMotion: reduce ? 'reduce' : 'no-preference', viewport: { width: 1280, height: 720 } });
    const page = await ctx.newPage();
    await page.goto(`/game?playthrough=${pid}`);
    const atmo = page.getByTestId('board-atmo');
    await expect(atmo).toHaveAttribute('data-kinds', 'mist,embers');
    await expect(atmo).toHaveCSS('pointer-events', 'none');
    const frames = async () => Number(await atmo.getAttribute('data-frames') ?? '0');
    if (reduce) {
      await page.waitForTimeout(1200);
      expect(await frames(), 'reduced motion: not a single frame').toBe(0);
    } else {
      const f0 = await frames();
      await page.waitForTimeout(2000);
      const fps = (await frames() - f0) / 2;
      expect(fps, 'a steady light frame rate (capped near 30)').toBeGreaterThan(15);
      expect(fps).toBeLessThan(40);
      // the layer covers exactly the map canvas and the map still takes a click
      const [a, b] = await Promise.all([atmo.boundingBox(), page.getByTestId('board-canvas').boundingBox()]);
      expect(Math.abs(a!.width - b!.width) + Math.abs(a!.height - b!.height)).toBeLessThan(2);
      const v = (await viewOf(request, pid)).view as { legal_moves_by_hero?: Record<string, [number, number][]> };
      const [x, y] = v.legal_moves_by_hero!.h1[0];
      await clickCell(page.getByTestId('board'), x, y);
      await expect(page.getByTestId('act-move')).toBeVisible();
      await shot(page, 'atmo-mist-embers-1280');
    }
    await ctx.close();
  }
});

// ---------------------------------------------------------------- 0.3.2 owner's remarks 3–5 (windows over the book)

type Rect = { x: number; y: number; w: number; h: number };
const meet = (a: Rect, b: Rect) => Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)) * Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));
const SIZES: [number, number, number][] = [[1280, 720, 1], [1366, 768, 1], [1920, 1080, 1], [1141, 743, 1], [900, 700, 1], [1280, 720, 1.25], [1280, 720, 1.5], [390, 844, 1], [360, 640, 1]];

async function toDetail(page: Page, name: string) {
  await page.goto('/start?mode=no_gm');
  await page.getByTestId('catalog-search').fill(name);
  await page.getByTestId('catalog-list').locator('li', { hasText: name }).first().getByTestId('catalog-choose').click();
  await expect(page.getByTestId('campaign-detail')).toBeVisible();
  await page.evaluate(async () => { await document.fonts.ready; });
}

test('0.3.2 content card: the picture and the text are independent areas at every size and scale; long text wraps; actions reachable', async ({ browser }) => {
  test.setTimeout(400_000);
  for (const [width, height, deviceScaleFactor] of SIZES) {
    const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor });
    const page = await ctx.newPage();
    // long strings: the real Ведьмы card with a very long name and premise answered for the UI
    await page.route('**/api/v2/catalog', async (route) => {
      const r = await route.fetch();
      const list = await r.json();
      for (const i of list) if (i.campaign_id === 'witches_spoon') { i.name = 'Ведьмы седьмой ложки Подгорья и окрестных хуторов'; i.premise = `${i.premise} ${i.premise}`; }
      await route.fulfill({ response: r, json: list });
    });
    await toDetail(page, 'Ведьмы седьмой');
    const m = await page.evaluate(() => {
      const r = (el: Element | null) => { const b = el!.getBoundingClientRect(); return { x: b.x, y: b.y, w: b.width, h: b.height }; };
      const d = document.querySelector('[data-testid=campaign-detail]')!;
      const body = document.querySelector('.tb-modal-body')!;
      return { pic: r(d.querySelector('.tb-detail-art .tb-cover')), col: r(d.querySelector('.tb-detail-art')), text: r(d.querySelector('.tb-detail-text')),
        h3: r(d.querySelector('h3')), premise: r(d.querySelector('.tb-premise')), facts: r(d.querySelector('.tb-facts')),
        hscroll: body.scrollWidth > body.clientWidth + 1 || document.documentElement.scrollWidth > innerWidth };
    });
    const at = `${width}×${height}@${deviceScaleFactor}`;
    for (const k of ['h3', 'premise', 'facts', 'text'] as const) expect(meet(m.pic, m[k]), `${at}: picture over ${k}`).toBe(0);
    expect(m.pic.x + m.pic.w, `${at}: picture inside its column`).toBeLessThanOrEqual(m.col.x + m.col.w + 0.5);
    expect(m.hscroll, `${at}: no sideways scroll`).toBe(false);
    // the end of the long text and the three actions are reachable
    await page.locator('.tb-facts').scrollIntoViewIfNeeded();
    await expect(page.locator('.tb-facts')).toBeInViewport();
    for (const id of ['start-back', 'modal-close', 'detail-prepare']) await expect(page.getByTestId(id), `${at}: ${id}`).toBeInViewport();
    if (deviceScaleFactor === 1 && [1366, 390].includes(width)) await page.locator('.tb-modal').screenshot({ path: `${DIR}/d1-detail-032-${width}x${height}.png` });
    await page.unrouteAll({ behavior: 'wait' });      // a catalog answer may still be on its way through the route above
    await ctx.close();
  }
});

async function toHeroes(page: Page, count: number) {
  await toDetail(page, 'Ведьмы');
  await page.getByTestId('detail-prepare').click();
  await expect(page.getByTestId('lobby-step1')).toBeVisible();
  await page.getByTestId('lobby-count').fill(String(count));
  await page.getByTestId('lobby-next').click();
  await expect(page.getByTestId('lobby-step2')).toBeVisible();
  await page.evaluate(async () => { await document.fonts.ready; });
}

/** On every hero card: the badge over no line box of the name, nothing over anything in the head. */
async function badgeHits(page: Page) {
  return page.evaluate(() => {
    const hits: string[] = [];
    for (const c of document.querySelectorAll<HTMLElement>('.hero-card[data-testid$="-card"]')) {
      const chip = c.querySelector('.fit-chip'), name = c.querySelector('.hero-card-head strong'), cls = c.querySelector('.hero-card-head .muted');
      if (!chip || !name) continue;
      const a = chip.getBoundingClientRect();
      const range = document.createRange();
      range.selectNodeContents(name);
      const boxes = [...range.getClientRects(), ...(cls ? [cls.getBoundingClientRect()] : [])];
      for (const b of boxes) {
        if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 0.5 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 0.5) { hits.push(name.textContent ?? '?'); break; }
      }
      if (name.scrollWidth > name.clientWidth + 1) hits.push(`${name.textContent}: cut`);
      // and no two pieces of text anywhere in the card (name, class, badge, role, stats, weapon, buttons) overlap
      const pieces: { t: string; r: DOMRect }[] = [];
      const walk = document.createTreeWalker(c, NodeFilter.SHOW_TEXT);
      for (let n = walk.nextNode(); n; n = walk.nextNode()) {
        if (!n.textContent?.trim()) continue;
        const rg = document.createRange();
        rg.selectNodeContents(n);
        for (const r of rg.getClientRects()) if (r.width > 1 && r.height > 1) pieces.push({ t: n.textContent.trim(), r });
      }
      for (let i = 0; i < pieces.length; i++) for (let j = i + 1; j < pieces.length; j++) {
        const a2 = pieces[i].r, b2 = pieces[j].r;
        if (Math.min(a2.right, b2.right) - Math.max(a2.left, b2.left) > 1 && Math.min(a2.bottom, b2.bottom) - Math.max(a2.top, b2.top) > 1) hits.push(`${pieces[i].t} × ${pieces[j].t}`);
      }
    }
    return hits;
  });
}

test('0.3.2 hero picker: the badge has its own line — never over a name — at every size, scale, RU/EN, one and three heroes; the last card and its buttons reachable', async ({ browser, request }) => {
  test.setTimeout(400_000);
  for (const [width, height, deviceScaleFactor] of SIZES) {
    const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor });
    const page = await ctx.newPage();
    await toHeroes(page, width === 1366 || width === 390 ? 3 : 1);
    const at = `${width}×${height}@${deviceScaleFactor}`;
    expect(await badgeHits(page), at).toEqual([]);
    // the last card of the first seat: «Подробнее» and «Выбрать» reachable after scrolling, not under the footer
    const cards = page.locator('.seat').first().locator('.hero-card[data-testid$="-card"]');
    const last = cards.last();
    for (const sel of ['button.link', 'button.primary']) {
      const b = last.locator(sel);
      await b.scrollIntoViewIfNeeded();
      await expect(b, `${at}: ${sel}`).toBeInViewport();
      const box = (await b.boundingBox())!;
      const top = await page.evaluate(([x, y]) => document.elementFromPoint(x, y)?.closest('button')?.className ?? '', [box.x + box.width / 2, box.y + box.height / 2]);
      expect(top, `${at}: ${sel} is the element under its own centre (not the footer)`).toContain(sel.split('.')[1]);
    }
    // «Подробнее» opens the details without breaking the head
    for (const c of await cards.all()) await c.locator('button.link').click();
    expect(await badgeHits(page), `${at} details open`).toEqual([]);
    if (deviceScaleFactor === 1 && [1366, 1107, 390].includes(width)) await page.locator('.tb-modal').screenshot({ path: `${DIR}/d1-heroes-032-${width}x${height}.png` });
    await ctx.close();
  }
  // English
  await settings(request, (s) => { s.language = 'en'; });
  try {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 } });
    const page = await ctx.newPage();
    await toHeroes(page, 1);
    await expect(page.locator('.fit-chip').first()).not.toHaveText(/Справится|Лучше/);
    expect(await badgeHits(page), 'EN').toEqual([]);
    await page.locator('.tb-modal').screenshot({ path: `${DIR}/d1-heroes-032-en-1280x720.png` });
    await ctx.close();
  } finally {
    await settings(request, (s) => { s.language = 'ru'; });
  }
});

test('0.3.2 windows over the book: navy panels, warm serif headings, thin gold rule, turquoise focus — on every menu window, and only there', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const look = () => page.evaluate(() => {
    const m = document.querySelector('.tb-modal')!, s = getComputedStyle(m), t = getComputedStyle(document.querySelector('.tb-modal-title')!);
    const rgb = (c: string) => (c.match(/[\d.]+/g) ?? []).slice(0, 3).map(Number);
    const firstStop = rgb(s.backgroundImage.replace(/^[^(]*\(\s*[^,]*,/, ''));
    return { bg: firstStop, border: rgb(s.borderTopColor), title: rgb(t.color), serif: /Cambria|Georgia|serif/.test(t.fontFamily) };
  });
  for (const url of ['/start', '/start?mode=campaign', '/start?mode=no_gm', '/settings', '/?saves=all']) {
    await page.goto(url);
    await expect(page.locator('.tb-modal')).toBeVisible();
    const l = await look();
    expect(l.bg[2] > l.bg[1] && l.bg[2] > l.bg[0], `${url}: a navy panel ${l.bg}`).toBe(true);       // blue dominates, not teal
    expect(l.border[0] > l.border[2], `${url}: a gold rule ${l.border}`).toBe(true);                    // warm, not grey-teal
    expect(l.title[0] >= l.title[2] && l.title[0] > 200, `${url}: a warm light heading ${l.title}`).toBe(true);
    expect(l.serif, `${url}: the book's serif`).toBe(true);
  }
  // keyboard focus inside a window is turquoise
  await page.goto('/start');
  await page.keyboard.press('Tab');
  const outline = await page.evaluate(() => getComputedStyle(document.activeElement!).outlineColor);
  const [r, g, b] = (outline.match(/[\d.]+/g) ?? []).map(Number);
  expect(g > r && b > r, `focus ${outline}`).toBe(true);
  // and only there: the Workshop (not a menu window) keeps its own look
  await page.goto('/workshop');
  await expect(page.locator('.tb-modal')).toHaveCount(0);
  expect(await page.evaluate(() => getComputedStyle(document.body).getPropertyValue('--tb-head'))).toBe('');
});
