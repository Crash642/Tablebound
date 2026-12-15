import { expect, test, type Page } from '@playwright/test';
import { freshCampaign } from './helpers';

test.beforeEach(async ({ request }) => {
  await freshCampaign(request);
});

/** Centre pixel of the projector canvas (WebGL2 with preserveDrawingBuffer). */
async function centerPixel(page: Page): Promise<number[]> {
  return page.evaluate(() => {
    const c = document.querySelector('[data-testid=projection-canvas]') as HTMLCanvasElement;
    const gl = c.getContext('webgl2')!;
    const px = new Uint8Array(4);
    gl.readPixels(c.width >> 1, c.height >> 1, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
    return [...px];
  });
}

test('GM + display: publish, blackout sync, reload keeps blackout, no GM data on the wire', async ({ browser }) => {
  const gmCtx = await browser.newContext({ viewport: { width: 1600, height: 900 } });
  const dispCtx = await browser.newContext({ viewport: { width: 1280, height: 720 } });
  const gm = await gmCtx.newPage();
  const display = await dispCtx.newPage();

  const frames: string[] = [];
  display.on('websocket', (ws) => ws.on('framereceived', (f) => frames.push(String(f.payload))));

  await gm.goto('/gm');
  await display.goto('/display');
  await gm.getByTestId('tab-calibration').click();
  await expect(gm.getByText('Экран 1: 1280×720')).toBeVisible();

  // Initially dark (blackout is a persisted server flag)
  expect(await centerPixel(display)).toEqual([0, 0, 0, 255]);

  await gm.getByTestId('tab-map').click();
  await gm.getByTestId('publish').click();
  await gm.getByTestId('tab-calibration').click();
  // Server-confirmed checkbox: click once, then wait for the state pushed back over WS.
  await gm.getByTestId('test-pattern').click();
  await expect(gm.getByTestId('test-pattern')).toBeChecked();
  await gm.getByTestId('blackout').click(); // lift blackout
  await expect.poll(() => centerPixel(display).then((p) => p[0] + p[1] + p[2])).toBeGreaterThan(0);

  await gm.getByTestId('blackout').click(); // blackout on
  await expect.poll(() => centerPixel(display)).toEqual([0, 0, 0, 255]);

  // AC-10: reload the display window — still black
  await display.reload();
  await expect(display.getByTestId('projection-canvas')).toBeVisible();
  await display.waitForTimeout(300);
  expect(await centerPixel(display)).toEqual([0, 0, 0, 255]);

  // AC-02: protocol-level check — display never receives the GM snapshot
  const states = frames.map((f) => JSON.parse(f)).filter((m) => m.type === 'state');
  expect(states.length).toBeGreaterThan(2);
  for (const m of states) {
    expect(m.role).toBe('display');
    expect(m.state).not.toHaveProperty('scenes');
    expect(m.state).not.toHaveProperty('working_scene_id');
  }

  // Unknown roles are refused by the server
  // (rejected before the handshake completes → the browser only sees an abnormal close, no data)
  const denied = await display.evaluate(
    () =>
      new Promise<{ opened: boolean; messages: number }>((resolve) => {
        let opened = false, messages = 0;
        const ws = new WebSocket(`ws://${location.host}/ws/sessions/x?role=admin`);
        ws.onopen = () => (opened = true);
        ws.onmessage = () => messages++;
        ws.onclose = () => resolve({ opened, messages });
      }),
  );
  expect(denied).toEqual({ opened: false, messages: 0 });

  await gmCtx.close();
  await dispCtx.close();
});

test('invalid calibration is rejected with a readable error, profile unchanged', async ({ page }) => {
  await page.goto('/gm');
  await page.getByTestId('tab-calibration').click();
  const sid = (await (await page.request.get('/api/active')).json()).session_id;
  const before = await (await page.request.get(`/api/sessions/${sid}/state`)).json();
  // Move corner 3 (BR) to x=0 → collapses onto BL side → invalid quad
  const brX = page.locator('table.corners tr').nth(2).locator('input').first();
  await brX.fill('0');
  await brX.press('Enter');
  await expect(page.getByTestId('toast')).toContainText('Калибровка отклонена');
  const after = await (await page.request.get(`/api/sessions/${sid}/state`)).json();
  expect(after.projection).toEqual(before.projection);
});
