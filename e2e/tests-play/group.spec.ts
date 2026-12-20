import { devices, expect, test, type Browser, type BrowserContext, type Page } from '@playwright/test';
import { openSection, publishCampaign, shot, tapCell, viewOf, pickHero } from './helpers';

/**
 * No-GM group (U09/U10, V5 basics): the PC hosts, two INDEPENDENT browser contexts emulate two phones
 * (Playwright device emulation: Pixel 5 and iPhone 12 viewports/touch/UA — NOT real Android/iOS devices),
 * a third context is the table display. Pairing by the code shown on the PC, seat + hero + ready on each
 * phone, start on the PC; each phone controls only its hero; the other hero's private data is absent from
 * the DOM and from everything the phone received over the network; a reload keeps the seat; the display
 * highlights the accepted destination; save and finish on the PC, then continue the same playthrough.
 */

type Frames = { payloads: unknown[] };

function recordNetwork(page: Page): Frames {
  const rec: Frames = { payloads: [] };
  page.on('websocket', (ws) => ws.on('framereceived', (f) => {
    try {
      rec.payloads.push(JSON.parse(String(f.payload)));
    } catch { /* binary / non-JSON */ }
  }));
  page.on('response', async (r) => {
    if (!r.url().includes('/api/v2/play/')) return;
    try {
      rec.payloads.push(await r.json());
    } catch { /* not JSON */ }
  });
  return rec;
}

/** Every view object found anywhere in what a client received. */
function viewsIn(x: unknown, out: Record<string, unknown>[] = []): Record<string, unknown>[] {
  if (Array.isArray(x)) x.forEach((y) => viewsIn(y, out));
  else if (x && typeof x === 'object') {
    const o = x as Record<string, unknown>;
    if ('heroes' in o && 'turn' in o) out.push(o);
    Object.values(o).forEach((y) => viewsIn(y, out));
  }
  return out;
}

async function phone(browser: Browser, device: string): Promise<{ ctx: BrowserContext; page: Page; net: Frames }> {
  const ctx = await browser.newContext({ ...devices[device] });
  const page = await ctx.newPage();
  const net = recordNetwork(page);
  return { ctx, page, net };
}

async function invite(pc: Page): Promise<string> {
  const code = pc.getByTestId('lobby-code');
  const before = (await code.count()) ? await code.textContent() : null;
  await pc.getByTestId('lobby-invite').click();
  await expect(code).toBeVisible();
  if (before) await expect(code).not.toHaveText(before);
  return (await pc.getByTestId('lobby-code').textContent())!.trim();
}

/** The short PIN of the invitation just shown (typed by hand on the phone, as it is displayed: «123 456»). */
async function invitePin(pc: Page): Promise<string> {
  await invite(pc);
  return (await pc.getByTestId('lobby-pin').textContent())!.trim();
}

async function joinAndReady(p: Page, code: string, seat: string, heroName: string, templateIndex: number) {
  await p.goto('/phone');
  await p.getByTestId('phone-code').fill(code);
  await p.getByTestId('phone-name').fill(`Телефон ${heroName}`);
  await p.getByTestId('phone-pair-submit').click();
  await expect(p.getByTestId('phone-lobby')).toBeVisible();
  await p.getByTestId(`phone-claim-${seat}`).click();
  await pickHero(p, 'phone-hero', { index: templateIndex });
  await p.getByTestId('phone-hero-name').fill(heroName);
  await p.getByTestId('phone-hero-ready').click();
  await expect(p.getByTestId('phone-ready')).toBeVisible();
}

const tokenOf = async (p: Page) => (JSON.parse((await p.evaluate(() => localStorage.getItem('tb.v2.device')))!) as { token: string }).token;

test('group without GM: two emulated phones + table display, isolation, reconnect, save and continue', async ({ page: pc, browser, request }) => {
  const camp = await publishCampaign(request, 'grp');
  await pc.goto(`/game?campaign=${encodeURIComponent(camp.id)}&version=1&mode=no_gm`);
  await pc.getByTestId('lobby-count').fill('2');
  await pc.getByTestId('devices-phones').check();   // D1: phones are a party parameter (this computer is the default)
  await pc.getByTestId('lobby-figures-physical').check();   // the highlight time is Settings → Game (default 10 s)
  await pc.getByTestId('lobby-next').click();
  await expect(pc.getByTestId('lobby-step2')).toBeVisible();
  const pid = new URL(pc.url()).searchParams.get('playthrough')!;

  const p1 = await phone(browser, 'Pixel 5');
  const p2 = await phone(browser, 'iPhone 12');
  await joinAndReady(p1.page, await invite(pc), 'h1', 'Ария', 1);
  await joinAndReady(p2.page, await invitePin(pc), 'h2', 'Брен', 2);     // the second phone types the PIN
  await expect(pc.getByTestId('seat-ready-h1')).toHaveText(/готов|ready/);
  await expect(pc.getByTestId('seat-ready-h2')).toHaveText(/готов|ready/);
  await shot(pc, 'group-01-pc-lobby');
  await shot(p2.page, 'group-02-phone2-lobby');
  await pc.getByTestId('lobby-start').click();
  await expect(pc.getByTestId('host-screen')).toBeVisible();

  // D2-09: this PC as the only shared screen — the field takes the whole area, the host tools stay reachable
  const vw = pc.viewportSize()!.width;
  const narrow = (await pc.getByTestId('field-board').boundingBox())!.width;
  await pc.getByTestId('host-clean').click();
  await expect(pc.getByTestId('host-screen')).toHaveAttribute('data-clean', '1');
  await expect(pc.locator('.host-side')).toHaveCount(0);
  await expect.poll(async () => (await pc.getByTestId('field').boundingBox())!.width).toBeGreaterThan(vw - 2);
  expect((await pc.getByTestId('field-board').boundingBox())!.width).toBeGreaterThan(narrow);
  await expect(pc.getByTestId('host-tools')).toBeVisible();
  await shot(pc, 'group-01b-pc-field-only');
  await pc.keyboard.press('Escape');                                  // save / exit / reconnect stay one key away
  await expect(pc.getByTestId('session-menu')).toBeVisible();
  await expect(pc.getByTestId('host-invite')).toBeVisible();
  await pc.getByTestId('session-resume').click();
  await pc.reload();                                                  // remembered for this playthrough
  await expect(pc.getByTestId('host-screen')).toHaveAttribute('data-clean', '1');
  await pc.getByTestId('host-tools').click();
  await expect(pc.getByTestId('host-screen')).toHaveAttribute('data-clean', '0');
  await expect(pc.getByTestId('open-menu')).toBeVisible();

  // the table display: public view only
  const dctx = await browser.newContext({ viewport: { width: 1280, height: 720 } });
  const display = await dctx.newPage();
  const dnet = recordNetwork(display);
  await display.goto(`/table/${pid}`);
  await expect(display.getByTestId('table-board')).toBeVisible();

  // phones: whose turn, own controls only
  await expect(p1.page.getByTestId('phone-hero')).toHaveAttribute('data-hero', 'h1');
  await expect(p2.page.getByTestId('phone-hero')).toHaveAttribute('data-hero', 'h2');
  await expect(p1.page.getByTestId('phone-turn')).toContainText(/Ваш ход|Your turn/);
  await expect(p2.page.getByTestId('phone-turn')).toContainText('Ария');
  await expect(p2.page.getByTestId('end-turn')).toHaveCount(0);        // not offered on someone else's turn
  await expect(p2.page.getByTestId('phone-turn-sub')).toBeVisible();      // …and the bar says what can be done meanwhile
  await shot(p1.page, 'group-03-phone1-turn');
  await shot(p2.page, 'group-04-phone2-waiting');
  // D2 phone widths: the personal interface fits without horizontal scrolling; end turn and the sections stay reachable
  const vp = p2.page.viewportSize()!;
  for (const w of [320, 360, 390, 430]) {
    await p2.page.setViewportSize({ width: w, height: 760 });
    await expect(p2.page.getByTestId('pp-hero-btn')).toBeInViewport();   // D2: the personal sections stay one tap away
    await expect(p2.page.getByTestId('phone-turn')).toBeInViewport();
    expect(await p2.page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
    expect(await p2.page.evaluate(() => document.documentElement.scrollHeight <= window.innerHeight + 1)).toBe(true);   // a HUD, not a page
    await shot(p2.page, `group-04-phone2-${w}`);
  }
  await p2.page.setViewportSize(vp);

  // phone 1 taps a legal destination; the display highlights the cell the hero actually ended on
  const t1 = await tokenOf(p1.page), t2 = await tokenOf(p2.page);
  const v1 = await viewOf(request, pid, t1);
  const legal = (v1.view.legal_moves as [number, number][]).find(([x, y]) => x + y >= 1 && x <= 3 && y <= 3)!;
  expect(legal).toBeTruthy();
  await tapCell(p1.page.getByTestId('board'), legal[0], legal[1]);
  await p1.page.getByTestId('act-move').tap();
  await expect.poll(async () => (await viewOf(request, pid, t1)).view.heroes.find((h) => h.id === 'h1')!.pos).toMatchObject({ x: legal[0], y: legal[1] });
  await expect(display.getByTestId('table-highlight')).toHaveAttribute('data-x', String(legal[0]));
  await expect(display.getByTestId('table-highlight')).toHaveAttribute('data-y', String(legal[1]));
  await shot(display, 'group-05-display-highlight');

  // phone 2 cannot act for hero 1 (server refuses), and has no private data of hero 1
  const forged = await request.post(`/api/v2/play/${pid}/commands`, { headers: { Authorization: `Bearer ${t2}` },
    data: { command_id: `forge${Date.now()}`, type: 'end_turn', expected_revision: (await viewOf(request, pid, t2)).revision, payload: { hero: 'h1' } } });
  expect(forged.status()).toBe(403);
  const inv1 = ((await viewOf(request, pid, t1)).view.me as { inventory: string[] }).inventory;
  const inv2 = ((await viewOf(request, pid, t2)).view.me as { inventory: string[] }).inventory;
  await openSection(p2.page, 'items', true);
  await expect(p2.page.getByTestId('inventory')).toBeVisible();
  for (const it of inv1.filter((i) => !inv2.includes(i))) await expect(p2.page.getByTestId(`item-${it}`)).toHaveCount(0);
  await expect(p2.page.locator('[data-testid="hero-sheet-h1"]')).toHaveCount(0);
  const seen2 = viewsIn(p2.net.payloads);
  expect(seen2.length).toBeGreaterThan(0);
  for (const v of seen2) {
    expect(v.viewer ?? 'h2').toBe('h2');
    expect(v).not.toHaveProperty('state');
    expect(v).not.toHaveProperty('mine');
    expect(JSON.stringify(v)).not.toContain('"inventory":' + JSON.stringify(inv1));
  }
  for (const v of viewsIn(dnet.payloads)) {
    expect(v).not.toHaveProperty('viewer');
    expect(v).not.toHaveProperty('me');
    expect(v).not.toHaveProperty('state');
    expect(v).not.toHaveProperty('legal_moves');
  }
  await shot(p2.page, 'group-06-phone2-own-items');

  // reconnect: a reload keeps the seat and the hero
  await p1.page.reload();
  await expect(p1.page.getByTestId('phone-hero')).toHaveAttribute('data-hero', 'h1');
  await expect(p1.page.getByTestId('phone-turn')).toContainText(/Ваш ход|Your turn/);

  // end turn on phone 1 → phone 2 gets the turn (live push)
  await p1.page.getByTestId('end-turn').tap();
  await expect(p2.page.getByTestId('phone-turn')).toContainText(/Ваш ход|Your turn/);
  // 0.3.2 D2: phone 2 is still on its «Things» screen — the section says the turn came, the map has «end turn»
  await expect(p2.page.getByTestId('pp-turn-waiting')).toBeVisible();
  await p2.page.getByTestId('pp-turn-waiting').tap();
  await expect(p2.page.getByTestId('end-turn')).toBeEnabled();
  await shot(p2.page, 'group-07-phone2-turn');

  // save and finish on the PC → main menu → continue the same playthrough
  const saved = await viewOf(request, pid);
  await pc.keyboard.press('Escape');
  await pc.getByTestId('session-save').click();
  await expect(pc).toHaveURL(/\/$/);
  await pc.getByTestId('continue').click();
  await expect(pc.getByTestId('continue-phones')).toContainText(/сейчас|now/);   // D1-06: the phones keep their heroes
  await pc.getByTestId('continue-phones').click();
  await expect(pc.getByTestId('host-screen')).toBeVisible();
  const resumed = await viewOf(request, pid);
  expect(resumed.view.heroes).toEqual(saved.view.heroes);
  expect((resumed.view.turn as { active: string }).active).toBe('h2');
  await shot(pc, 'group-08-pc-continued');

  await Promise.all([p1.ctx.close(), p2.ctx.close(), dctx.close()]);
});
