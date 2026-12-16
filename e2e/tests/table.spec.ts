// Projection table session (kept infrastructure, ADR-0012): Settings → Projector drives /display.
// Replaces the prototype /gm + /display specs (sync/m1/audit), whose pages were removed with the G1 engine.
import { expect, test, type Page } from '@playwright/test';

const PUBLIC_KEYS = ['blackout', 'dice', 'projection', 'revision', 'scene', 'test_pattern'];

/** Fraction of sampled canvas pixels that are not black (WebGL2 with preserveDrawingBuffer). */
async function litFraction(page: Page): Promise<number> {
  return page.evaluate(() => {
    const c = document.querySelector('[data-testid=projection-canvas]') as HTMLCanvasElement | null;
    const gl = c?.getContext('webgl2');
    if (!c || !gl) return -1;
    let lit = 0;
    let n = 0;
    const px = new Uint8Array(4);
    for (let y = 8; y < c.height; y += Math.max(8, c.height >> 4)) {
      for (let x = 8; x < c.width; x += Math.max(8, c.width >> 4)) {
        gl.readPixels(x, y, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
        n += 1;
        if (px[0] + px[1] + px[2] > 30) lit += 1;
      }
    }
    return n ? lit / n : 0;
  });
}

test('settings projector lights the table and shows the test pattern on /display; the wire carries only the public DTO', async ({ browser }) => {
  const dispCtx = await browser.newContext({ viewport: { width: 1280, height: 720 } });
  const display = await dispCtx.newPage();
  const frames: string[] = [];
  display.on('websocket', (ws) => ws.on('framereceived', (f) => frames.push(String(f.payload))));
  await display.goto('/display');
  await expect(display.getByTestId('projection-canvas')).toBeVisible();

  const gm = await browser.newPage();
  await gm.goto('/settings?tab=projector');
  await expect(gm.getByTestId('test-pattern')).toBeVisible();
  await gm.getByTestId('test-pattern').click(); // controlled: checked once the server committed
  await expect(gm.getByTestId('test-pattern')).toBeChecked();
  await expect.poll(() => litFraction(display)).toBe(0); // blackout wins: still dark
  await gm.getByTestId('table-lit').click();
  await expect(gm.getByTestId('table-lit')).toBeChecked();
  await expect.poll(() => litFraction(display), { timeout: 5000 }).toBeGreaterThan(0.05);
  const sid = (await (await gm.request.get('/api/active')).json()).session_id;
  const pub = await (await gm.request.get(`/api/sessions/${sid}/public-state`)).json();
  expect(pub.blackout).toBe(false);
  expect(pub.test_pattern).toBe(true);
  await gm.getByTestId('table-lit').click();
  await expect(gm.getByTestId('table-lit')).not.toBeChecked();
  await expect.poll(() => litFraction(display), { timeout: 5000 }).toBe(0);

  const states = frames.map((f) => JSON.parse(f)).filter((m) => m.type === 'state');
  expect(states.length).toBeGreaterThan(1);
  for (const m of states) {
    expect(m.role).toBe('display');
    expect(Object.keys(m.state).sort()).toEqual(PUBLIC_KEYS);
    expect(m.state.scene).toBeNull();
  }
  await dispCtx.close();
});

test('invalid calibration is rejected with a readable error, profile unchanged', async ({ page }) => {
  await page.goto('/settings?tab=projector');
  await expect(page.getByTestId('test-pattern')).toBeVisible();
  const sid = (await (await page.request.get('/api/active')).json()).session_id;
  const before = await (await page.request.get(`/api/sessions/${sid}/state`)).json();
  // Move corner 3 (BR) to x=0 -> collapses onto the BL side -> invalid quad
  const brX = page.locator('table.corners tr').nth(2).locator('input').first();
  await brX.fill('0');
  await brX.press('Enter');
  await expect(page.getByRole('status')).toContainText('Калибровка отклонена');
  const after = await (await page.request.get(`/api/sessions/${sid}/state`)).json();
  expect(after.projection).toEqual(before.projection);
});

test('removed prototype pages are gone and the old routes answer 404', async ({ page }) => {
  for (const path of ['/gm', '/remote']) {
    await page.goto(path);
    await expect(page.getByText(/Неизвестный адрес|Unknown address/).first()).toBeVisible();
  }
  for (const url of ['/api/campaigns', '/api/adventures', '/api/library/packs', '/api/tablesets']) {
    expect((await page.request.get(url)).status()).toBe(404);
  }
});
