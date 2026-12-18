import { devices, expect, test, type Page } from '@playwright/test';
import { publishCampaign, shot, tapCell, viewOf } from '../tests-play/helpers';

/**
 * P0-LAN (software part): the phone opens the REAL private address the lobby shows (the QR link), never
 * 127.0.0.1/localhost, pairs, takes the seat, creates the hero, is ready; the PC starts; the phone plays over
 * the LAN listener (REST + WebSocket on that address); a reload reconnects to the same hero; LAN off cuts the
 * phone and LAN on brings it back; a wrong code is refused with a message. The firewall card is checked with a
 * stubbed status. A phone context on the same computer is not filtered by Windows Firewall: this is not the
 * physical-device acceptance, which stays MANUAL.
 */

const PRIVATE = /^http:\/\/(192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+):\d+\//;

async function lanOn(pc: Page) {
  const panel = pc.getByTestId('lobby-lan-panel');
  await expect(panel).toBeVisible();
  if ((await panel.getAttribute('data-enabled')) !== 'true') await pc.getByTestId('lobby-lan-toggle').click();
  await expect(panel).toHaveAttribute('data-enabled', 'true');
}

test('phone joins and plays through the real LAN address from the QR link', async ({ page: pc, browser, request }) => {
  const camp = await publishCampaign(request, 'lan', { maxHeroes: 1 });
  await pc.goto(`/game?campaign=${encodeURIComponent(camp.id)}&version=1&mode=no_gm`);
  await pc.getByTestId('devices-phones').check();
  await pc.getByTestId('lobby-count').fill('1');
  await pc.getByTestId('lobby-next').click();
  await expect(pc.getByTestId('lobby-step2')).toBeVisible();
  const pid = new URL(pc.url()).searchParams.get('playthrough')!;
  await lanOn(pc);
  await pc.getByTestId('lobby-invite').click();
  const url = (await pc.getByTestId('lobby-url').textContent())!.trim();
  expect(url, 'the invitation must carry a private LAN address, never loopback').toMatch(PRIVATE);
  expect(url).toContain('/play/join#pair=');
  const base = url.slice(0, url.indexOf('/play/join'));
  await shot(pc, 'lan-01-pc-invite');

  const ctx = await browser.newContext({ ...devices['Pixel 5'] });
  const phone = await ctx.newPage();
  const sockets: string[] = [];
  phone.on('websocket', (ws) => sockets.push(ws.url()));

  // a wrong code is refused with a readable message, nothing is paired
  await phone.goto(`${base}/phone`);
  await phone.getByTestId('phone-code').fill('WRONG-CODE-0');
  await phone.getByTestId('phone-pair-submit').click();
  await expect(phone.getByTestId('phone-error')).toBeVisible();

  // the QR link: the code arrives pre-filled and leaves the address bar
  await phone.goto(url);
  await expect(phone.getByTestId('phone-code')).not.toHaveValue('');
  expect(phone.url()).not.toContain('pair=');
  await phone.getByTestId('phone-name').fill('Телефон Ария');
  await phone.getByTestId('phone-pair-submit').click();
  await expect(phone.getByTestId('phone-lobby')).toBeVisible();
  await phone.getByTestId('phone-claim-h1').click();
  await phone.getByTestId('phone-hero-name').fill('Ария');
  await phone.getByTestId('phone-hero-template').selectOption({ index: 1 });
  await phone.getByTestId('phone-hero-ready').click();
  await expect(phone.getByTestId('phone-ready')).toBeVisible();
  await expect(pc.getByTestId('seat-ready-h1')).toHaveText(/готов|ready/);
  await pc.getByTestId('lobby-start').click();
  await expect(pc.getByTestId('host-screen')).toBeVisible();

  // play over the LAN listener
  await expect(phone.getByTestId('phone-hero')).toHaveAttribute('data-hero', 'h1');
  await expect(phone.getByTestId('phone-turn')).toContainText(/Ваш ход|Your turn/);
  const token = (JSON.parse((await phone.evaluate(() => localStorage.getItem('tb.v2.device')))!) as { token: string }).token;
  const v = await viewOf(request, pid, token);
  const [x, y] = (v.view.legal_moves as [number, number][])[0];
  await tapCell(phone.getByTestId('board'), x, y);
  await phone.getByTestId('act-move').tap();
  await expect.poll(async () => (await viewOf(request, pid)).view.heroes[0].pos).toMatchObject({ x, y });
  expect(sockets.some((s) => s.startsWith(base.replace('http', 'ws'))), `WebSocket over ${base}: ${sockets.join(', ')}`).toBe(true);
  await shot(phone, 'lan-02-phone-playing');

  // reconnect after a reload: the same hero, no new pairing
  await phone.reload();
  await expect(phone.getByTestId('phone-hero')).toHaveAttribute('data-hero', 'h1');

  // LAN off cuts the phone, LAN on brings it back with the same token
  await pc.request.post('/api/lan', { data: { enabled: false } });
  await expect(phone.getByTestId('phone-offline')).toBeVisible({ timeout: 20_000 });
  await pc.request.post('/api/lan', { data: { enabled: true } });
  await expect(phone.getByTestId('phone-offline')).toHaveCount(0, { timeout: 30_000 });
  await expect(phone.getByTestId('phone-hero')).toHaveAttribute('data-hero', 'h1');
  await ctx.close();
});

test('firewall card: blocked → explicit allow → allowed (stubbed status)', async ({ page }) => {
  let allowed = false;
  const status = () => ({
    enabled: true, port: 8071, addresses: ['192.168.1.20'], urls: ['http://192.168.1.20:8071'], join_path: '/play/join',
    checks: [{ address: '192.168.1.20', ok: true }], error: null, last_contact: null,
    interfaces: [{ address: '192.168.1.20', name: 'Wi-Fi', kind: 'wifi', recommended: true }],
    diagnostics: allowed ? ['network_public'] : ['firewall_blocked', 'network_public'],
    firewall: { state: allowed ? 'allowed' : 'no_rule', network: 'public' },
  });
  await page.route('**/api/lan', (r) => r.fulfill({ json: status() }));
  await page.route('**/api/lan/firewall', (r) => { allowed = true; return r.fulfill({ json: { result: 'done', lan: status() } }); });
  await page.goto('/settings');
  await expect(page.getByTestId('settings-lan-firewall')).toBeVisible();
  await expect(page.getByTestId('settings-lan-check-local')).toBeVisible();   // honest: answers HERE, not "a phone can"
  await expect(page.getByTestId('settings-lan-diag-network_public')).toBeVisible();
  await shot(page, 'lan-03-firewall-blocked');
  await page.getByTestId('settings-lan-firewall-allow').click();
  await expect(page.getByTestId('settings-lan-firewall-result')).toHaveAttribute('data-result', 'done');
  await expect(page.getByTestId('settings-lan-firewall')).toHaveCount(0);
  await expect(page.getByTestId('settings-lan-firewall-ok')).toBeVisible();
});

/** Opens a no-GM phone lobby for one hero with LAN on and an invitation; returns the playthrough, link and PIN. */
async function openPhoneLobby(pc: Page, campId: string) {
  await pc.goto(`/game?campaign=${encodeURIComponent(campId)}&version=1&mode=no_gm`);
  await pc.getByTestId('devices-phones').check();
  await pc.getByTestId('lobby-count').fill('1');
  await pc.getByTestId('lobby-next').click();
  await expect(pc.getByTestId('lobby-step2')).toBeVisible();
  const pid = new URL(pc.url()).searchParams.get('playthrough')!;
  await lanOn(pc);
  await pc.getByTestId('lobby-invite').click();
  const url = (await pc.getByTestId('lobby-url').textContent())!.trim();
  const pin = ((await pc.getByTestId('lobby-pin').textContent()) ?? '').replace(/\s/g, '');
  return { pid, url, pin, base: url.slice(0, url.indexOf('/play/join')) };
}

/** The phone takes seat h1 with a hero and is ready; the computer starts; the phone shows its hero's turn. */
async function seatAndStart(pc: Page, phone: Page, hero: string) {
  await expect(phone.getByTestId('phone-lobby')).toBeVisible();
  await phone.getByTestId('phone-claim-h1').click();
  await phone.getByTestId('phone-hero-name').fill(hero);
  await phone.getByTestId('phone-hero-template').selectOption({ index: 1 });
  await phone.getByTestId('phone-hero-ready').click();
  await expect(pc.getByTestId('seat-ready-h1')).toHaveText(/готов|ready/);
  await pc.getByTestId('lobby-start').click();
  await expect(pc.getByTestId('host-screen')).toBeVisible();
  await expect(phone.getByTestId('phone-hero')).toHaveAttribute('data-hero', 'h1');
}

async function phoneMoves(phone: Page, request: import('@playwright/test').APIRequestContext, pid: string) {
  const token = (JSON.parse((await phone.evaluate(() => localStorage.getItem('tb.v2.device')))!) as { token: string }).token;
  const v = await viewOf(request, pid, token);
  const [x, y] = (v.view.legal_moves as [number, number][])[0];
  await tapCell(phone.getByTestId('board'), x, y);
  await phone.getByTestId('act-move').tap();
  await expect.poll(async () => (await viewOf(request, pid)).view.heroes[0].pos).toMatchObject({ x, y });
  return token;
}

test('rejoin: game A → save and finish → game B by a new QR, then game C by PIN, one phone profile', async ({ page: pc, browser, request }) => {
  const camp = await publishCampaign(request, 'rejoin', { maxHeroes: 1 });
  const ctx = await browser.newContext({ ...devices['Pixel 5'] });   // ONE browser profile for the whole scenario
  const phone = await ctx.newPage();

  // game A: QR, hero, a move
  const a = await openPhoneLobby(pc, camp.id);
  await phone.goto(a.url);
  await phone.getByTestId('phone-name').fill('Телефон');
  await phone.getByTestId('phone-pair-submit').click();
  await seatAndStart(pc, phone, 'Ария');
  const tokenA = await phoneMoves(phone, request, a.pid);

  // A ends the normal way: «save and finish» on the computer; the phone says the game is closed
  await pc.getByTestId('open-menu').click();
  await pc.getByTestId('session-save').click();
  await expect(pc).toHaveURL(/\/$/);
  await expect(phone.getByTestId('phone-closed')).toBeVisible({ timeout: 20_000 });
  await shot(phone, 'rejoin-01-phone-a-closed');

  // game B: the same phone opens the NEW QR without clearing anything — it must pair with B, not show closed A
  const b = await openPhoneLobby(pc, camp.id);
  expect(b.pid).not.toBe(a.pid);
  await phone.goto(b.url);
  await expect(phone.getByTestId('phone-pair')).toBeVisible();
  await expect(phone.getByTestId('phone-replacing')).toBeVisible();
  await expect(phone.getByTestId('phone-code')).not.toHaveValue('');
  await shot(phone, 'rejoin-02-phone-new-qr');
  await phone.getByTestId('phone-pair-submit').click();
  await seatAndStart(pc, phone, 'Бран');
  const tokenB = await phoneMoves(phone, request, b.pid);
  expect(tokenB).not.toBe(tokenA);
  await shot(phone, 'rejoin-03-phone-b-playing');

  // security: the old token never reads B, the new one never reads A; the old token still sees only its own A
  expect([401, 403]).toContain((await request.get(`/api/v2/play/${b.pid}/view`, { headers: { Authorization: `Bearer ${tokenA}` } })).status());
  expect([401, 403]).toContain((await request.get(`/api/v2/play/${a.pid}/view`, { headers: { Authorization: `Bearer ${tokenB}` } })).status());
  // reconnect to the active game B after a reload keeps B
  await phone.reload();
  await expect(phone.getByTestId('phone-hero')).toHaveAttribute('data-hero', 'h1');
  expect(JSON.parse((await phone.evaluate(() => localStorage.getItem('tb.v2.device')))!).token).toBe(tokenB);

  // B ends with «exit without saving»; the closed screen offers joining another game, no loop back to B
  await pc.getByTestId('open-menu').click();
  await pc.getByTestId('session-exit').click();
  await pc.getByTestId('session-exit-confirm').click();
  await expect(phone.getByTestId('phone-closed')).toBeVisible({ timeout: 20_000 });
  const c = await openPhoneLobby(pc, camp.id);
  await phone.getByTestId('phone-join-other').click();
  await expect(phone.getByTestId('phone-pair')).toBeVisible();
  // a wrong PIN pairs nothing and keeps the phone where it was
  await phone.getByTestId('phone-code').fill('000000');
  await phone.getByTestId('phone-pair-submit').click();
  await expect(phone.getByTestId('phone-error')).toBeVisible();
  expect(JSON.parse((await phone.evaluate(() => localStorage.getItem('tb.v2.device')))!).token).toBe(tokenB);
  // the right PIN joins C
  await phone.getByTestId('phone-code').fill(c.pin);
  await phone.getByTestId('phone-pair-submit').click();
  await seatAndStart(pc, phone, 'Вега');
  const tokenC = await phoneMoves(phone, request, c.pid);
  expect(new Set([tokenA, tokenB, tokenC]).size).toBe(3);
  expect([401, 403]).toContain((await request.get(`/api/v2/play/${c.pid}/view`, { headers: { Authorization: `Bearer ${tokenB}` } })).status());
  await shot(phone, 'rejoin-04-phone-c-by-pin');
  await ctx.close();
});
