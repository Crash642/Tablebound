import { chromium, devices, expect, test, type Browser, type WebSocketRoute } from '@playwright/test';
import { freshCampaign, mapLum, offlineGuard } from './helpers';

/**
 * End-to-end regressions for the external M1 audit (2026-12-15): А-01 phone remote on a
 * NON-secure LAN origin, А-04 campaign switch while a window is offline, А-06 fail-closed
 * fog when a mask cannot load, А-10 WebGL context loss/restore. They failed on 2879351.
 */

const LAN_HOST = 'tablebound-lan.test';

async function gmAndDisplay(browser: Browser) {
  const external: string[] = [];
  const gmCtx = await browser.newContext({ viewport: { width: 1500, height: 900 } });
  const dispCtx = await browser.newContext({ viewport: { width: 1280, height: 720 } });
  await offlineGuard(gmCtx, external);
  await offlineGuard(dispCtx, external);
  const sid = await freshCampaign(gmCtx.request);
  const gm = await gmCtx.newPage();
  gm.on('dialog', (d) => d.accept());
  await gm.goto('/gm');
  await expect(gm.getByTestId('revision')).toBeVisible();
  return { gm, gmCtx, dispCtx, sid, external, close: async () => { await gmCtx.close(); await dispCtx.close(); } };
}

test('А-01: the phone remote works on a non-secure http LAN origin', async ({ browser }) => {
  const { gm, sid, close } = await gmAndDisplay(browser);
  await gm.getByTestId('publish').click();
  await gm.getByTestId('tab-phone').click();
  await gm.getByTestId('lan-toggle').click();
  await expect(gm.getByTestId('lan-toggle')).toBeChecked();
  await gm.getByTestId('invite').click();
  const invite = new URL((await gm.getByTestId('invite-url').first().textContent())!);
  // A name that is not loopback makes the page a plain-http origin, as on a phone in Wi-Fi
  // (http://192.168.x.y): no secure context, no crypto.randomUUID. It resolves to the test
  // LAN listener on 127.0.0.1, so nothing leaves this machine.
  const url = `http://${LAN_HOST}:${invite.port}${invite.pathname}${invite.hash}`;
  const phoneBrowser = await chromium.launch({ args: [`--host-resolver-rules=MAP ${LAN_HOST} 127.0.0.1`] });
  try {
    const phoneCtx = await phoneBrowser.newContext({ ...devices['Pixel 7'] });
    const external: string[] = [];
    await offlineGuard(phoneCtx, external, [LAN_HOST]);
    const phone = await phoneCtx.newPage();
    phone.on('dialog', (d) => d.accept());
    await phone.goto(url);
    await expect(phone.getByTestId('remote-beat')).toHaveText('Вход в склеп');
    expect(await phone.evaluate(() => window.isSecureContext)).toBe(false);
    expect(await phone.evaluate(() => typeof (crypto as Crypto & { randomUUID?: unknown }).randomUUID)).toBe('undefined');

    // Blackout, event, stage and dice from the phone — confirmed on the SERVER, not only in the UI
    const state = async () => (await gm.request.get(`/api/sessions/${sid}/state`)).json();
    await phone.getByTestId('remote-blackout').click();
    await expect.poll(async () => (await state()).blackout).toBe(false);
    await phone.getByTestId('remote-ev-ev-passage').click();
    await expect.poll(async () => Object.keys((await state()).executed)).toContain('ev-passage');
    await phone.getByTestId('remote-go-b-keeper').click();
    await expect.poll(async () => (await state()).story.current_beat_id).toBe('b-keeper');
    await phone.getByTestId('dice-roll').click();
    await expect(phone.getByTestId('roll-line').first()).toContainText('1d20');
    const rolls = (await (await gm.request.get(`/api/sessions/${sid}/dice`)).json()).rolls;
    expect(rolls.some((r: { initiator: string }) => r.initiator.startsWith('remote'))).toBe(true);
    expect(external).toEqual([]);
  } finally {
    await phoneBrowser.close();
    // devices are global (not per campaign): revoke ours so later tests start without it
    for (const d of (await (await gm.request.get('/api/remote/devices')).json()).devices) {
      if (!d.revoked) await gm.request.delete(`/api/remote/devices/${d.id}`);
    }
    await gm.getByTestId('lan-toggle').click();
    await close();
  }
});

test('А-04: a window that was offline during a campaign switch reconnects to the new campaign', async ({ browser }) => {
  const { gmCtx, dispCtx, sid: campA, close } = await gmAndDisplay(browser);
  let offline = false;
  const opened: string[] = [];
  const sockets: WebSocketRoute[] = [];
  await dispCtx.routeWebSocket(/\/ws\/sessions\//, (ws) => {
    if (offline) return ws.close({ code: 1006 }); // the network is down: nothing connects
    opened.push(ws.url());
    sockets.push(ws);
    ws.connectToServer();
  });
  await dispCtx.route('**/api/active', (r) => (offline ? r.abort() : r.continue()));
  const display = await dispCtx.newPage();
  await display.goto('/display');
  await expect.poll(() => opened.length).toBe(1);
  expect(opened[0]).toContain(campA);

  offline = true;
  for (const s of sockets.splice(0)) await s.close({ code: 1006 });
  const campB = await freshCampaign(gmCtx.request); // switch while the display is cut off: active_changed is missed
  await display.waitForTimeout(1500);
  offline = false;

  await expect.poll(() => opened.at(-1), { timeout: 10_000 }).toContain(campB);
  const after = opened.slice(1);
  expect(after.every((u) => !u.includes(campA))).toBe(true); // never back to the old campaign
  await close();
});

test('А-06: the table goes dark instead of keeping a more revealed fog mask when the new one cannot load', async ({ browser }) => {
  const { gm, dispCtx, close } = await gmAndDisplay(browser);
  const display = await dispCtx.newPage();
  await display.goto('/display');
  await gm.getByTestId('publish').click();
  await gm.getByTestId('blackout').click();
  const vault = { x: 1750, y: 1150 }, hall = { x: 385, y: 280 };
  await gm.getByTestId('region-reveal-Хранилище').click();
  await expect.poll(() => mapLum(display, vault.x, vault.y)).toBeGreaterThan(30);

  let failFog = true;
  await dispCtx.route('**/fog.png*', (r) => (failFog ? r.fulfill({ status: 500, body: 'down' }) : r.continue()));
  await gm.getByTestId('region-hide-Хранилище').click(); // the GM hides the vault again
  // the hidden vault must not stay visible: fail closed (no map at all) within the stale window
  await expect.poll(() => mapLum(display, vault.x, vault.y), { timeout: 4000 }).toBe(0);
  expect(await mapLum(display, hall.x, hall.y)).toBe(0); // the whole map is withheld, not just the vault

  failFog = false; // the server is reachable again: the retry loads the current mask without a new command
  await expect.poll(() => mapLum(display, hall.x, hall.y), { timeout: 10_000 }).toBeGreaterThan(60);
  expect(await mapLum(display, vault.x, vault.y)).toBe(0);
  await close();
});

test('А-06: while a slow mask loads, a hide goes dark at once; a reveal may keep the more closed mask', async ({ browser }) => {
  const { gm, dispCtx, close } = await gmAndDisplay(browser);
  const display = await dispCtx.newPage();
  await display.goto('/display');
  await gm.getByTestId('publish').click();
  await gm.getByTestId('blackout').click();
  const vault = { x: 1750, y: 1150 }, hall = { x: 385, y: 280 };
  await gm.getByTestId('region-reveal-Хранилище').click();
  await expect.poll(() => mapLum(display, hall.x, hall.y)).toBeGreaterThan(60);
  await expect.poll(() => mapLum(display, vault.x, vault.y)).toBeGreaterThan(30);

  // every new mask now takes 2.5 s to arrive (slow disk/CPU), longer than the 1.5 s stale window
  await dispCtx.route('**/fog.png*', async (r) => {
    await new Promise((f) => setTimeout(f, 2500));
    await r.continue().catch(() => {});
  });
  await gm.getByTestId('region-hide-Хранилище').click();
  // the older mask is MORE open: it must not stand in even briefly — dark well before the window ends
  await expect.poll(() => mapLum(display, vault.x, vault.y), { timeout: 700 }).toBe(0);
  await expect.poll(() => mapLum(display, hall.x, hall.y), { timeout: 5000 }).toBeGreaterThan(60); // new mask arrived
  expect(await mapLum(display, vault.x, vault.y)).toBe(0);

  await gm.getByTestId('region-reveal-Хранилище').click(); // a reveal: the older, more closed mask may stay meanwhile
  await display.waitForTimeout(500);
  expect(await mapLum(display, hall.x, hall.y)).toBeGreaterThan(60); // no black flash on a reveal
  await expect.poll(() => mapLum(display, vault.x, vault.y), { timeout: 5000 }).toBeGreaterThan(30);
  await close();
});

test('M1-12: a map that failed to load once is loaded again without a page reload', async ({ browser }) => {
  const { gm, dispCtx, close } = await gmAndDisplay(browser);
  let failMap = true;
  await dispCtx.route('**/demo/**', (r) => (failMap ? r.fulfill({ status: 503, body: 'busy' }) : r.continue()));
  const display = await dispCtx.newPage();
  await display.goto('/display');
  await gm.getByTestId('publish').click();
  await gm.getByTestId('blackout').click();
  const vault = { x: 1750, y: 1150 };
  await gm.getByTestId('region-reveal-Хранилище').click();
  await display.waitForTimeout(1500);
  expect(await mapLum(display, vault.x, vault.y)).toBe(0); // no map yet: black, not a broken frame
  failMap = false; // the server answers again: the retry shows the map without a reload or a new command
  await expect.poll(() => mapLum(display, vault.x, vault.y), { timeout: 10_000 }).toBeGreaterThan(30);
  await close();
});

test('А-10: after a WebGL context loss and restore the static table is drawn again', async ({ browser }) => {
  const { gm, dispCtx, close } = await gmAndDisplay(browser);
  const display = await dispCtx.newPage();
  await display.goto('/display');
  await gm.getByTestId('publish').click();
  await gm.getByTestId('blackout').click();
  const hall = { x: 385, y: 280 };
  await expect.poll(() => mapLum(display, hall.x, hall.y)).toBeGreaterThan(60);
  const supported = await display.evaluate(() => {
    const c = document.querySelector('[data-testid=projection-canvas]') as HTMLCanvasElement;
    const ext = c.getContext('webgl2')?.getExtension('WEBGL_lose_context');
    (window as unknown as { __lose?: WEBGL_lose_context | null }).__lose = ext;
    return !!ext;
  });
  test.skip(!supported, 'WEBGL_lose_context is not available: skipped, not passed');
  await display.evaluate(() => (window as unknown as { __lose: WEBGL_lose_context }).__lose.loseContext());
  await display.waitForTimeout(200);
  await display.evaluate(() => (window as unknown as { __lose: WEBGL_lose_context }).__lose.restoreContext());
  // no GM command in between: the renderer itself must redraw the current state
  await expect.poll(() => mapLum(display, hall.x, hall.y), { timeout: 5000 }).toBeGreaterThan(60);
  await close();
});
