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
