import { devices, expect, test, type BrowserContext, type Page } from '@playwright/test';
import { freshCampaign } from './helpers';

/**
 * M1 end-to-end on one monitor: GM page + /display window (+ a phone context over the
 * real LAN listener, bound to 127.0.0.1 in tests). Pixel checks read the projector canvas.
 */

// Demo placement: true scale, 70 px cells = 25.4 mm, map anchor (1050,700) at table centre (450,250);
// default profile 900×500 mm → 1920×1080; display window 1280×720 → uniform factor 2/3.
function mapToDisplayPx(x: number, y: number) {
  const mm = { x: 450 + (x - 1050) * (25.4 / 70), y: 250 + (y - 700) * (25.4 / 70) };
  return { x: Math.round(((mm.x * 1920) / 900) * (2 / 3)), y: Math.round(((mm.y * 1080) / 500) * (2 / 3)) };
}

async function pixel(page: Page, x: number, y: number): Promise<number[]> {
  return page.evaluate(([px, py]) => {
    const c = document.querySelector('[data-testid=projection-canvas]') as HTMLCanvasElement;
    const gl = c.getContext('webgl2')!;
    const out = new Uint8Array(4);
    gl.readPixels(px, c.height - 1 - py, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, out);
    return [...out];
  }, [x, y]);
}
const lum = (p: number[]) => p[0] + p[1] + p[2];
const mapLum = (page: Page, x: number, y: number) => {
  const d = mapToDisplayPx(x, y);
  return pixel(page, d.x, d.y).then(lum);
};

/** Any request to a non-loopback host is recorded and aborted (offline guarantee). */
async function offlineGuard(ctx: BrowserContext, external: string[]) {
  await ctx.route('**/*', (route) => {
    const host = new URL(route.request().url()).hostname;
    if (host === '127.0.0.1' || host === 'localhost') return route.continue();
    external.push(route.request().url());
    return route.abort();
  });
}

function collectFrames(page: Page) {
  const frames: Record<string, unknown>[] = [];
  page.on('websocket', (ws) => ws.on('framereceived', (f) => frames.push(JSON.parse(String(f.payload)))));
  return frames;
}

async function openGmAndDisplay(browser: import('@playwright/test').Browser) {
  const external: string[] = [];
  const gmCtx = await browser.newContext({ viewport: { width: 1500, height: 900 } });
  const dispCtx = await browser.newContext({ viewport: { width: 1280, height: 720 } });
  await offlineGuard(gmCtx, external);
  await offlineGuard(dispCtx, external);
  await freshCampaign(gmCtx.request);
  const gm = await gmCtx.newPage();
  const display = await dispCtx.newPage();
  const frames = collectFrames(display);
  gm.on('dialog', (d) => d.accept());
  await gm.goto('/gm');
  await display.goto('/display');
  await expect(gm.getByTestId('revision')).toBeVisible();
  return { gm, display, frames, external, close: async () => { await gmCtx.close(); await dispCtx.close(); } };
}

test('session walkthrough: fog, hidden token, events, stages, blackout priority, offline', async ({ browser }) => {
  const { gm, display, frames, external, close } = await openGmAndDisplay(browser);

  await gm.getByTestId('publish').click();
  await gm.getByTestId('blackout').click(); // show the table
  await expect(gm.getByTestId('blackout')).toHaveText(/Затемнить/);

  const hall = { x: 385, y: 280 }, keeperHall = { x: 1300, y: 300 };
  await expect.poll(() => mapLum(display, hall.x, hall.y)).toBeGreaterThan(60); // revealed demo room
  expect(await mapLum(display, keeperHall.x, keeperHall.y)).toBe(0); // still under fog

  // Hidden token never reaches the display
  const wire = () => JSON.stringify(frames);
  expect(wire()).not.toContain('Хранитель');

  // Stage transition runs the on-enter event: room revealed, keeper shown
  await gm.getByTestId('tab-story').click();
  await gm.getByTestId('go-b-keeper').click();
  await expect(gm.getByTestId('current-beat')).toHaveText('Зал хранителя');
  await expect.poll(() => mapLum(display, keeperHall.x, keeperHall.y)).toBeGreaterThan(30);
  await expect.poll(() => wire()).toContain('Хранитель');

  // One-shot: the event is now done and cannot run again
  await expect(gm.getByTestId('trigger-ev-keeper')).toBeDisabled();

  // Collapse event (confirm dialog auto-accepted) turns blackout ON; nothing can lift it but the GM
  await gm.getByTestId('trigger-ev-collapse').click();
  await expect.poll(() => mapLum(display, hall.x, hall.y)).toBe(0);
  await expect(gm.getByTestId('blackout')).toHaveText(/показать/);

  // Reload during blackout: still black
  await display.reload();
  await display.waitForTimeout(400);
  expect(await mapLum(display, hall.x, hall.y)).toBe(0);

  // Display wire never carried GM-only data
  for (const m of frames.filter((f) => f.type === 'state')) {
    const s = JSON.stringify(m);
    for (const secret of ['regions', 'events', 'story', 'Входной зал', 'Склеп под часовней']) expect(s).not.toContain(secret);
  }
  expect(external).toEqual([]);
  await close();
});

test('fog brush via the editor and undo reach the display', async ({ browser }) => {
  const { gm, display, close } = await openGmAndDisplay(browser);
  await gm.getByTestId('publish').click();
  await gm.getByTestId('blackout').click();
  const target = { x: 1750, y: 1150 }; // inside "Хранилище", hidden at start
  await expect.poll(() => mapLum(display, 385, 280)).toBeGreaterThan(60);
  expect(await mapLum(display, target.x, target.y)).toBe(0);

  await gm.getByTestId('region-reveal-Хранилище').click();
  await expect.poll(() => mapLum(display, target.x, target.y)).toBeGreaterThan(30);
  await gm.getByTestId('fog-undo').click();
  await expect.poll(() => mapLum(display, target.x, target.y)).toBe(0);

  // Brush: drag across the editor canvas over the vault, then the display shows it
  await gm.getByTestId('tool-reveal').click();
  const box = (await gm.getByTestId('editor-canvas').boundingBox())!;
  const view = await gm.evaluate(() => {
    const c = document.querySelector('[data-testid=editor-canvas]') as HTMLCanvasElement;
    return { w: c.clientWidth, h: c.clientHeight };
  });
  // fitView: z = min((w-48)/2100, (h-48)/1400), centred
  const z = Math.min((view.w - 48) / 2100, (view.h - 48) / 1400);
  const tx = (view.w - 2100 * z) / 2, ty = (view.h - 1400 * z) / 2;
  const toScreen = (x: number, y: number) => ({ x: box.x + tx + x * z, y: box.y + ty + y * z });
  // a hidden room in the lower-left (the bottom-right corner is covered by the "table now" mini preview)
  const room = { x: 650, y: 1050 };
  expect(await mapLum(display, room.x, room.y)).toBe(0);
  const a = toScreen(room.x - 60, room.y), b = toScreen(room.x + 60, room.y);
  await gm.mouse.move(a.x, a.y);
  await gm.mouse.down();
  await gm.mouse.move(b.x, b.y, { steps: 8 });
  await gm.mouse.up();
  await expect.poll(() => mapLum(display, room.x, room.y)).toBeGreaterThan(30);
  await close();
});

test('dice: public on the table, secret only for the GM, no replay after reload', async ({ browser }) => {
  const { gm, display, frames, close } = await openGmAndDisplay(browser);
  await gm.getByTestId('publish').click();
  await gm.getByTestId('blackout').click();
  await gm.getByTestId('tab-dice').click();

  await gm.getByTestId('die-d8').click();
  await gm.getByTestId('dice-roll').click();
  await expect(gm.getByTestId('roll-line').first()).toContainText('1d8');
  await expect.poll(() => frames.filter((f) => f.type === 'dice').length).toBe(1);
  const pub = frames.find((f) => f.type === 'dice') as { roll: { total: number; sides: number } };
  expect(pub.roll.sides).toBe(8);
  await expect(gm.getByTestId('roll-line').first().locator('.roll-total')).toHaveText(String(pub.roll.total));

  await gm.getByTestId('dice-secret').check();
  await gm.getByTestId('die-d20').click();
  await gm.getByTestId('dice-roll').click();
  await expect(gm.getByTestId('roll-line').first()).toContainText('тайно');
  await gm.getByTestId('dice-secret').uncheck();
  await gm.getByTestId('dice-manual').check();
  await gm.getByTestId('die-d6').click();
  await gm.getByTestId('dice-values').fill('7');
  await gm.getByTestId('dice-roll').click();
  await expect(gm.getByTestId('toast')).toContainText('Проверьте значения');
  await gm.getByTestId('dice-values').fill('5');
  await gm.getByTestId('dice-roll').click();
  await expect(gm.getByTestId('roll-line').first()).toContainText('вручную');
  await expect.poll(() => frames.filter((f) => f.type === 'dice').length).toBe(2); // public manual one
  expect(frames.filter((f) => f.type === 'dice').some((f) => JSON.stringify(f).includes('"secret"'))).toBe(false);

  frames.length = 0;
  await display.reload();
  await display.waitForTimeout(800);
  expect(frames.some((f) => f.type === 'dice')).toBe(false); // nothing replayed
  await close();
});

test('phone remote: QR pairing over LAN, control, revocation', async ({ browser, baseURL }) => {
  const { gm, close } = await openGmAndDisplay(browser);
  await gm.getByTestId('publish').click();
  await gm.getByTestId('tab-phone').click();
  await gm.getByTestId('lan-toggle').click(); // server-confirmed checkbox
  await expect(gm.getByTestId('lan-toggle')).toBeChecked();
  await gm.getByTestId('invite').click();
  const url = (await gm.getByTestId('invite-url').first().textContent())!;
  expect(url).toMatch(/^http:\/\/127\.0\.0\.1:\d+\/remote#pair=/);
  expect(url).not.toContain(new URL(baseURL!).port + '/'); // the LAN listener, not the GM one

  const phoneCtx = await browser.newContext({ ...devices['Pixel 7'] });
  const external: string[] = [];
  await offlineGuard(phoneCtx, external);
  const phone = await phoneCtx.newPage();
  phone.on('dialog', (d) => d.accept());
  await phone.goto(url);
  await expect(phone.getByTestId('remote-beat')).toHaveText('Вход в склеп');
  expect(phone.url()).not.toContain('pair='); // one-time code removed from the address bar

  // The phone is never GM on the LAN listener
  const lan = new URL(url).origin;
  const sid = (await (await gm.request.get('/api/active')).json()).session_id;
  expect((await phone.request.get(`${lan}/api/sessions/${sid}/state`)).status()).toBe(401);
  expect((await phone.request.get(`${lan}/api/sessions/${sid}/public-state`)).status()).toBe(403);

  // Control from the phone, visible on the GM PC
  await phone.getByTestId('remote-blackout').click(); // lift (confirm accepted)
  await expect(gm.getByTestId('blackout')).toHaveText(/Затемнить/);
  await phone.getByTestId('remote-ev-ev-passage').click();
  await expect(phone.getByTestId('remote-ev-ev-passage')).toBeDisabled();
  await gm.getByTestId('tab-story').click();
  await expect(gm.getByTestId('trigger-ev-passage')).toBeDisabled();
  await phone.getByTestId('remote-go-b-keeper').click();
  await expect(gm.getByTestId('current-beat')).toHaveText('Зал хранителя');

  // Dice from the phone
  await phone.getByTestId('dice-roll').click();
  await expect(phone.getByTestId('roll-line').first()).toContainText('1d20');

  // Revocation cuts the phone off immediately
  await gm.getByTestId('tab-phone').click();
  await gm.locator('[data-testid^=revoke-]').first().click();
  await expect(phone.getByText('отключён ведущим')).toBeVisible();
  await phone.reload();
  await expect(phone.getByText('Отсканируйте')).toBeVisible();

  await gm.getByTestId('lan-toggle').click();
  await expect(gm.getByTestId('lan-toggle')).not.toBeChecked();
  expect(external).toEqual([]);
  await phoneCtx.close();
  await close();
});

test('map upload through the UI creates a scene; a corrupt file shows an error', async ({ browser }) => {
  const { gm, close } = await openGmAndDisplay(browser);
  await gm.getByTestId('upload-input').setInputFiles('../assets/demo/ruins.png');
  await expect(gm.getByTestId('toast')).toContainText('Карта загружена');
  await expect(gm.getByTestId('scene-ruins')).toBeVisible();
  await expect(gm.locator('.editor-bar strong')).toHaveText('ruins');
  await gm.getByTestId('upload-input').setInputFiles({ name: 'broken.png', mimeType: 'image/png', buffer: Buffer.from('not an image') });
  await expect(gm.getByTestId('toast')).toContainText('повреждён');
  await close();
});
