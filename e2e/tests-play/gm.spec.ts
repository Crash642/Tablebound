import { devices, expect, test, type APIRequestContext } from '@playwright/test';
import { publishCampaign, shot, viewOf } from './helpers';

/**
 * GM mode (U08 basics, U10 GM remote): a hero phone is paired through the real play API (bearer token,
 * the same calls the phone UI makes), the GM desktop switches the whole enemy side auto ↔ manual, the table
 * display gets only the public view, and a GM remote phone (Playwright emulation, not a real device)
 * switches it back with its short whitelist of commands.
 */
async function gmPlaythrough(request: APIRequestContext) {
  const camp = await publishCampaign(request, 'gm', { enemy: true, maxHeroes: 1 });
  const lb = await (await request.post('/api/v2/play/lobbies', { data: { campaign_id: camp.id, version: 1, mode: 'gm' } })).json();
  const pid = lb.playthrough_id as string;
  expect((await request.put(`/api/v2/play/${pid}/lobby/settings`, { data: { hero_count: 1, dice_mode: 'digital', death_mode: 'permadeath', display: true, figures: 'virtual' } })).status()).toBe(200);
  const inv = await (await request.post(`/api/v2/play/${pid}/invitations`, { data: { role: 'hero' } })).json();
  const paired = await (await request.post('/api/v2/play/pair', { data: { code: inv.code, name: 'Телефон героя' } })).json();
  const auth = { headers: { Authorization: `Bearer ${paired.token}` } };
  expect((await request.post(`/api/v2/play/${pid}/seats/h1/claim`, auth)).status()).toBe(200);
  const tpl = lb.templates[0];
  expect((await request.put(`/api/v2/play/${pid}/seats/h1/hero`, { ...auth, data: { template_id: tpl.id, name: 'Гедда' } })).status()).toBe(200);
  expect((await request.post(`/api/v2/play/${pid}/seats/h1/ready`, { ...auth, data: { ready: true } })).status()).toBe(200);
  const st = await request.post(`/api/v2/play/${pid}/start`);
  expect(st.status(), await st.text()).toBe(200);
  return { pid, token: paired.token as string };
}

test('GM desktop: enemy side auto ↔ manual, public table display, GM remote phone', async ({ page, browser, request }) => {
  const { pid } = await gmPlaythrough(request);
  await page.goto(`/game?playthrough=${pid}`);
  await expect(page.getByTestId('gm-screen')).toBeVisible();
  await expect(page.getByTestId('gm-enemy-auto')).toHaveAttribute('aria-pressed', 'true');
  await shot(page, 'gm-01-desktop');

  await page.getByTestId('gm-enemy-manual').click();
  await expect.poll(async () => {
    const v = (await viewOf(request, pid)).view;
    return v.enemy_control === 'manual' || v.enemy_control_requested === 'manual';
  }).toBe(true);
  await expect(page.getByTestId('command-error')).toHaveCount(0);
  await shot(page, 'gm-02-enemy-manual');

  // the table display (a second window of the same browser on this computer) receives the public view only
  const display = await page.context().newPage();
  const frames: string[] = [];
  display.on('websocket', (ws) => ws.on('framereceived', (f) => frames.push(String(f.payload))));
  await display.goto(`/table/${pid}`);
  await expect(display.getByTestId('table-board')).toBeVisible();
  const views = frames.map((f) => JSON.parse(f)).filter((m) => m.type === 'view');
  expect(views.length).toBeGreaterThan(0);
  for (const m of views) {
    expect(m.view).not.toHaveProperty('state');
    expect(m.view).not.toHaveProperty('enemy_control_requested');
    expect(m.view).not.toHaveProperty('me');
  }
  // blackout from the GM screen hides the table
  await page.getByTestId('gm-blackout').click();
  await expect(display.getByTestId('table-blackout')).toBeVisible();
  await shot(display, 'gm-03-display-blackout');
  await page.getByTestId('gm-blackout').click();
  await expect(display.getByTestId('table-board')).toBeVisible();

  // GM remote phone (emulated) — pairing through its own UI
  const inv = await (await request.post(`/api/v2/play/${pid}/invitations`, { data: { role: 'gm_remote' } })).json();
  const rctx = await browser.newContext({ ...devices['Pixel 5'] });
  const remote = await rctx.newPage();
  await remote.goto('/phone');
  await remote.getByTestId('phone-code').fill(inv.code);
  await remote.getByTestId('phone-pair-submit').click();
  await expect(remote.getByTestId('gm-remote')).toBeVisible();
  await shot(remote, 'gm-04-remote');
  await remote.getByTestId('remote-enemy-auto').tap();
  await expect.poll(async () => {
    const v = (await viewOf(request, pid)).view;
    return v.enemy_control_requested === 'auto' || (v.enemy_control === 'auto' && !v.enemy_control_requested);
  }).toBe(true);
  await shot(remote, 'gm-05-remote-auto');
  await expect(remote.getByTestId('remote-events')).toContainText('Подготовленные события');
  // C-FTS-17: the phone speaks the computer's language — switched in Settings, it follows live
  const saved = await (await request.get('/api/settings')).json();
  try {
    expect((await request.put('/api/settings', { data: { ...saved, language: 'en' } })).status()).toBe(200);
    await expect(remote.getByTestId('remote-events')).toContainText('Prepared events');
    await shot(remote, 'gm-06-remote-en');
  } finally {
    await request.put('/api/settings', { data: saved });
  }
  await expect(remote.getByTestId('remote-events')).toContainText('Подготовленные события');
  await Promise.all([display.close(), rctx.close()]);
});
