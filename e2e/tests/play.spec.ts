/**
 * G1.4–G1.5: the "Играть" screen. A short path through the adventure, the projector's privacy,
 * save slots, and save → server restart → continue (with a separately started server).
 */
import { spawn, type ChildProcess } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { offlineGuard } from './helpers';

const PYTHON = process.env.TABLETOP_PYTHON
  ?? (process.platform === 'win32' ? '..\\backend\\.venv\\Scripts\\python' : '../backend/.venv/bin/python');

/** While the table is dark, a new game shows it only with the explicit permission (G1-02). */
async function allowTable(page: Page) {
  await expect(page.getByTestId('start-black_tower')).toBeVisible();
  const show = page.getByTestId('show-table');
  if (await show.isVisible()) await show.check();
}

async function newAdventure(page: Page, mode: 'turns' | 'free' = 'turns') {
  await page.goto('/play?new');
  await page.getByTestId(`mode-${mode}`).click();
  await allowTable(page);
  await page.getByTestId('start-black_tower').click();
  await expect(page.getByTestId('node-title')).toHaveText('Двор у башни');
}

test('short path: actions, turn order, map on the monitor, projector shows only the public table', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 860 } });
  const external: string[] = [];
  await offlineGuard(ctx, external);
  const page = await ctx.newPage();
  await page.goto('/');
  await page.getByTestId('open-play').click();
  await expect(page).toHaveURL(/\/play$/);
  await page.goto('/play?new'); // a previous test may have left an adventure active
  await page.getByTestId('mode-turns').click();
  await allowTable(page);
  await page.getByTestId('start-black_tower').click();
  await expect(page.getByTestId('play-dark')).toHaveCount(0); // permitted: the table is shown
  await expect(page.getByTestId('node-title')).toHaveText('Двор у башни');
  await expect(page.getByTestId('turn')).toContainText('Тарн');

  const display = await ctx.newPage();
  const wire: string[] = [];
  display.on('websocket', (ws) => ws.on('framereceived', (f) => wire.push(String(f.payload))));
  await display.goto('/display');
  await expect(display.getByTestId('projection-canvas')).toBeVisible();

  await page.getByTestId('choice-campfire').click(); // Tarn acts, the turn passes
  await expect(page.getByTestId('turn')).toContainText('Мира');
  await expect(page.getByTestId('hero-tarn')).toContainText('Горький отвар');
  await expect(page.getByTestId('choice-campfire')).toHaveCount(0); // spent one-time action disappears

  await page.keyboard.press('2'); // keyboard: 2nd action = "Подойти к двери башни"
  await expect(page.getByTestId('node-title')).toHaveText('Дверь башни');
  await expect(page.getByTestId('adv-log')).toContainText('Окованная дверь');

  // A non-trivial map is drawn on this monitor by the production renderer.
  const lit = await page.evaluate(() => {
    const c = document.querySelector('[data-testid=projection-canvas]') as HTMLCanvasElement;
    const gl = c.getContext('webgl2');
    if (!gl) return -1;
    const px = new Uint8Array(4 * c.width * c.height);
    gl.readPixels(0, 0, c.width, c.height, gl.RGBA, gl.UNSIGNED_BYTE, px);
    let n = 0;
    for (let i = 0; i < px.length; i += 4 * 97) if (px[i] + px[i + 1] + px[i + 2] > 60) n++;
    return n;
  });
  expect(lit).not.toBe(0);

  // The projector got only public data: map, visible tokens — no story, no hidden raven.
  await expect.poll(() => wire.some((m) => m.includes('"ruins"'))).toBe(true);
  const all = wire.join('\n');
  for (const secret of ['Окованная дверь', 'Двор у башни', 'adventure', 'raven', 'Ворон', 'node_title']) {
    expect(all).not.toContain(secret);
  }
  expect(await display.locator('body').innerText()).not.toContain('Дверь');
  expect(external).toEqual([]);
  await ctx.close();
});

test('wrong hero in turn mode is refused with a readable message; free mode lets either act', async ({ page }) => {
  await newAdventure(page, 'free');
  await page.getByTestId('actor-mira').click();
  await page.getByTestId('choice-campfire').click();
  await expect(page.getByTestId('hero-mira')).toContainText('Горький отвар');
  // the server is the authority: a direct command with the wrong hero in turns mode is refused
  await newAdventure(page, 'turns');
  const sid = (await (await page.request.get('/api/active')).json()).session_id;
  const seen = (await (await page.request.get(`/api/sessions/${sid}/player-state`)).json()).revision;
  const r = await page.request.post(`/api/sessions/${sid}/commands`, {
    data: { command_id: `e2e${Date.now()}`, type: 'adv.choose', expected_revision: seen,
      payload: { node_id: 'yard', choice_id: 'campfire', hero_id: 'mira' } },
  });
  expect((await r.json()).error.code).toBe('not_your_turn');
});

test('save slot → continue → load returns to the saved place', async ({ page }) => {
  page.on('dialog', (d) => d.accept());
  await newAdventure(page);
  await page.getByTestId('saves-toggle').click();
  await page.getByTestId('save-1').click();
  await expect(page.getByTestId('slot-1')).toContainText('Двор у башни');
  await page.getByTestId('choice-to_door').click();
  await expect(page.getByTestId('node-title')).toHaveText('Дверь башни');
  await page.reload(); // progress itself is persisted per action
  await expect(page.getByTestId('node-title')).toHaveText('Дверь башни');
  await page.getByTestId('saves-toggle').click();
  await page.getByTestId('load-1').click();
  await expect(page.getByTestId('node-title')).toHaveText('Двор у башни');
});

// --- restart: a dedicated server process on its own data dir ------------------------------------

function startServer(port: number, dir: string): ChildProcess {
  return spawn(PYTHON, ['-m', 'uvicorn', 'app.main:create_app', '--factory', '--app-dir', '../backend',
    '--host', '127.0.0.1', '--port', String(port)], {
    env: { ...process.env, TABLETOP_DATA_DIR: dir, TABLETOP_LAN_HOST: '127.0.0.1', TABLETOP_LAN_PORT: String(port + 1) },
    stdio: 'ignore',
  });
}

async function waitHealthy(page: Page, base: string) {
  await expect.poll(async () => {
    try {
      return (await page.request.get(`${base}/api/health`)).ok();
    } catch {
      return false;
    }
  }, { timeout: 20_000 }).toBe(true);
}

async function stopServer(p: ChildProcess) {
  if (p.exitCode !== null) return;
  const done = new Promise((r) => p.once('exit', r));
  p.kill();
  await done;
}

test('save → server restart → continue from the start screen and load the slot', async ({ page }) => {
  test.setTimeout(90_000);
  page.on('dialog', (d) => d.accept());
  const port = 8030;
  const base = `http://127.0.0.1:${port}`;
  const dir = `.tmp-data/restart-${Date.now()}`;
  mkdirSync(dir, { recursive: true });
  let srv = startServer(port, dir);
  try {
    await waitHealthy(page, base);
    await page.goto(`${base}/play`);
    await page.getByTestId('start-black_tower').click();
    await expect(page.getByTestId('node-title')).toHaveText('Двор у башни');
    await page.getByTestId('choice-to_door').click();
    await expect(page.getByTestId('node-title')).toHaveText('Дверь башни');
    await page.getByTestId('saves-toggle').click();
    await page.getByTestId('save-3').click();
    await expect(page.getByTestId('slot-3')).toContainText('Дверь башни');
    await page.getByTestId('choice-back').click();
    await expect(page.getByTestId('node-title')).toHaveText('Двор у башни');

    await stopServer(srv);
    srv = startServer(port, dir);
    await waitHealthy(page, base);

    await page.goto(`${base}/play`); // the adventure campaign is still active: game continues at once
    await expect(page.getByTestId('node-title')).toHaveText('Двор у башни');
    await page.getByTestId('saves-toggle').click();
    await expect(page.getByTestId('slot-3')).toContainText('Дверь башни');
    await page.getByTestId('load-3').click();
    await expect(page.getByTestId('node-title')).toHaveText('Дверь башни');
  } finally {
    await stopServer(srv);
  }
});
