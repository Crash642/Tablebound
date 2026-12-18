import { expect, test, type APIRequestContext, type Locator } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { publishCampaign, SHOTS, viewOf, shownPixel } from './helpers';

/**
 * D2-08 on the real table window (public view, WS as=display) with the real engine in a solo game with physical
 * dice (the faces are entered, so the hit is deterministic): a confirmed hit marks the enemy's cell red on the
 * canvas; an author narration (a big event) leaves the grid alone by default and lets it step aside only when the
 * owner enabled it — afterwards the grid pixel is exactly what it was (same contrast, same layout).
 * On b6ba843 there were no cell effects and the grid never stepped aside.
 */
const DIR = resolve(SHOTS, '..', 'd0d2');
mkdirSync(DIR, { recursive: true });
const FOG = [7, 8, 10];

/** How much a grid line at cell coordinate (cx, cy) stands out of the ground beside it (`groundDx` cells away): the
 * strongest difference over the device pixels across the line — a 1-px line drawn at a sub-pixel offset spreads over
 * two pixels, so one sample alone depends on the exact fit of the board. */
async function lineContrast(board: Locator, cx: number, cy: number, groundDx: number): Promise<number> {
  // read from the picture on screen (see shownPixel): the ground next to the line, then the line ±1 screen pixel
  const z = Number(await board.getAttribute('data-z'));
  const px = 1 / (48 * z);
  const ground = await shownPixel(board, cx + groundDx, cy);
  let best = 0;
  for (const d of [-1, 0, 1]) {
    const v = await shownPixel(board, cx + d * px, cy);
    best = Math.max(best, ...[0, 1, 2].map((i) => Math.abs(v[i] - ground[i])));
  }
  return best;
}

async function pixel(board: Locator, cx: number, cy: number): Promise<number[]> {
  return shownPixel(board, cx, cy);   // what is on screen (WebKit's getImageData differs from its picture)
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
async function gameplay(request: APIRequestContext, patch: Record<string, any>) {
  const s = await (await request.get('/api/settings')).json();
  s.gameplay = { ...s.gameplay, ...patch };
  expect((await request.put('/api/settings', { data: s })).status()).toBe(200);
}

const P = '/api/v2/play';
async function cmd(request: APIRequestContext, pid: string, type: string, payload: Record<string, unknown>) {
  const rev = (await viewOf(request, pid)).revision;
  const r = await request.post(`${P}/${pid}/commands`, { data: { command_id: `${type}${Date.now()}${Math.random()}`.replace('.', '').slice(0, 60), type, expected_revision: rev, payload } });
  expect(r.status(), await r.text()).toBe(200);
  const b = await r.json();
  expect(b.status, JSON.stringify(b)).toBe('committed');
}

async function hitThug(request: APIRequestContext, pid: string) {
  await cmd(request, pid, 'attack', { hero: 'h1', target: 's1.thug1' });
  const pend = (await viewOf(request, pid)).view.pending as { check: string };
  await cmd(request, pid, 'roll', { hero: 'h1', check_id: pend.check, faces: [6, 6] });
}

test('D2-08: a confirmed hit marks the cell; a narration hides the grid only when enabled and restores it', async ({ page, request }) => {
  await gameplay(request, { event_hide_grid: false, grid_contrast: 75 });
  const camp = await publishCampaign(request, 'devt', { enemy: true, narrative: true, maxHeroes: 1 });
  const lb = await (await request.post(`${P}/lobbies`, { data: { campaign_id: camp.id, version: 1, mode: 'solo',
    settings: { hero_count: 1, dice_mode: 'physical', death_mode: 'permadeath', display: true, figures: 'virtual' } } })).json();
  const pid = lb.playthrough_id as string;
  expect((await request.post(`${P}/${pid}/seats/h1/claim`)).status()).toBe(200);
  expect((await request.put(`${P}/${pid}/seats/h1/hero`, { data: { template_id: 'hero_template.berserker.raging', name: 'Борн' } })).status()).toBe(200);
  expect((await request.post(`${P}/${pid}/seats/h1/ready`, { data: { ready: true } })).status()).toBe(200);
  expect((await request.post(`${P}/${pid}/start`)).status()).toBe(200);

  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto(`/table/${pid}`);
  const board = page.getByTestId('table-board');
  await expect(board).toBeVisible();

  // a real hit: the thug's cell (4,1) turns red on the canvas for a moment, by itself
  await cmd(request, pid, 'move', { hero: 'h1', x: 3, y: 1 });
  await expect.poll(async () => (await pixel(board, 4.12, 1.5)).join()).not.toBe(FOG.join());
  const calm = await pixel(board, 4.12, 1.5);
  await hitThug(request, pid);
  await expect(page.getByTestId('table-fx').and(page.locator('[data-x="4"][data-y="1"]'))).toHaveAttribute('data-kind', 'damage');
  // §11: the number of the damage rises over the thug's cell (a DOM mark above the canvas, gone by itself)
  // (two sixes may fell the thug at once: then the mark is «−N ✕»)
  await expect(board.getByTestId('board-fx').locator('.board-fx-mark')).toHaveText(/^−\d+( ✕)?$/);
  // the settings' «reduced motion» (data-motion on <html>, applyMotion) turns the rising mark into a fade (audit C-FTS-01)
  const still = await board.getByTestId('board-fx').locator('.board-fx-mark').first().evaluate((el) => {
    document.documentElement.dataset.motion = 'reduce';
    const name = getComputedStyle(el).animationName;
    delete document.documentElement.dataset.motion;
    return name;
  });
  expect(still).toBe('board-fx-fade');
  const hurt = await pixel(board, 4.12, 1.5);
  expect(hurt[0] - hurt[1]).toBeGreaterThan(calm[0] - calm[1] + 30);
  await page.screenshot({ path: `${DIR}/d2-08-damage.png` });
  await expect(page.getByTestId('table-fx').and(page.locator('[data-x="4"]'))).toHaveCount(0, { timeout: 6000 });
  await expect(board.getByTestId('board-fx')).toHaveCount(0);
  expect(await pixel(board, 4.12, 1.5)).toEqual(calm);
  const thug = ((await viewOf(request, pid)).view.enemies as { id: string; alive: boolean }[]).find((e) => e.id === 's1.thug1');
  if (thug?.alive) await hitThug(request, pid);    // the thug falls; the way is free
  await cmd(request, pid, 'end_turn', { hero: 'h1' });

  // narration with the setting OFF (default): the event card shows, the grid stays
  // a grid line between two explored, empty cells (2,2)|(3,2), away from the hero and its move highlight
  // (the ground is drawn art since night task §3: «no line» = the line pixel looks like the ground right next to it)
  const L = [3, 2.5] as const, F = [3.5, 2.5] as const;
  await cmd(request, pid, 'move', { hero: 'h1', x: 2, y: 3 });
  await expect(page.getByTestId('table-event')).toContainText('Из темноты тянет холодом');
  await expect(board).toHaveAttribute('data-grid-hidden', '0');
  expect(await pixel(board, ...L)).not.toEqual(await pixel(board, ...F));
  let pause = (await viewOf(request, pid)).view.pause as { id: string };
  await cmd(request, pid, 'ack', { hero: 'h1', accept: true, pause: pause.id });
  await expect(page.getByTestId('table-event')).toHaveCount(0);

  // the owner enables it: the next narration hides the grid, the end of it brings back the very same pixels
  await gameplay(request, { event_hide_grid: true });
  // the moved figure's highlight glows around its cell for a while: measure the ground once it has faded
  await expect(page.locator('[data-testid^="table-highlight"]')).toHaveCount(0, { timeout: 15_000 });
  const gridBefore = await pixel(board, ...L), cellBefore = await pixel(board, ...F);
  expect(gridBefore).not.toEqual(cellBefore);
  expect(await lineContrast(board, ...L, 0.12)).toBeGreaterThan(40);                // the line stands out of the ground
  await cmd(request, pid, 'move', { hero: 'h1', x: 0, y: 2 });
  await expect(page.getByTestId('table-event')).toContainText('Под ногами скрипят');
  await expect(board).toHaveAttribute('data-grid-hidden', '1');
  expect(await lineContrast(board, ...L, 0.12)).toBeLessThan(24);                   // no line between the cells now
  expect(await pixel(board, ...L)).not.toEqual(gridBefore);
  await page.screenshot({ path: `${DIR}/d2-08-event-no-grid.png` });
  pause = (await viewOf(request, pid)).view.pause as { id: string };
  await cmd(request, pid, 'ack', { hero: 'h1', accept: true, pause: pause.id });
  await expect(page.getByTestId('table-event')).toHaveCount(0);
  await expect(board).toHaveAttribute('data-grid-hidden', '0');
  await expect(board).toHaveAttribute('data-grid-contrast', '75');
  expect(await pixel(board, ...L)).toEqual(gridBefore);                    // same contrast, same place
  await page.screenshot({ path: `${DIR}/d2-08-event-done.png` });
  await gameplay(request, { event_hide_grid: false });
});
