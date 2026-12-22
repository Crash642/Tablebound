import { devices, expect, test, type APIRequestContext, type Browser, type Page } from '@playwright/test';
import { openSection, publishCampaign, shot, tapCell, viewOf, pickHero } from './helpers';

/**
 * The phone screen is a game HUD, not a long page. One emulated phone (Playwright device emulation — NOT a real
 * iPhone) plays a no-GM game hosted by this PC:
 *  - at every phone size, portrait and landscape, with the browser toolbar / keyboard taking height, the map, the
 *    action dock, the turn bar with «end turn» and an even tab bar are inside the visible height and the page itself
 *    never scrolls;
 *  - a tap is taken where the finger came down even if the layout changes before it is lifted;
 *  - the player SEES an own roll (dice, total, verdict) and then the enemy's roll against them from the same answer —
 *    queued in order, each shown once, not replayed after a reload.
 */

async function phoneGame(browser: Browser, pc: Page, request: APIRequestContext, tag: string, enemy = false) {
  const camp = await publishCampaign(request, tag, { enemy, maxHeroes: 1 });
  await pc.goto(`/game?campaign=${encodeURIComponent(camp.id)}&version=1&mode=no_gm`);
  await pc.getByTestId('lobby-count').fill('1');
  await pc.getByTestId('devices-phones').check();
  await pc.getByTestId('lobby-next').click();
  await expect(pc.getByTestId('lobby-step2')).toBeVisible();
  const pid = new URL(pc.url()).searchParams.get('playthrough')!;
  await pc.getByTestId('lobby-invite').click();
  await expect(pc.getByTestId('lobby-code')).toBeVisible();
  const code = (await pc.getByTestId('lobby-code').textContent())!.trim();
  const ctx = await browser.newContext({ ...devices['iPhone 12'] });
  const p = await ctx.newPage();
  await p.goto('/phone');
  await p.getByTestId('phone-code').fill(code);
  await p.getByTestId('phone-pair-submit').click();
  await expect(p.getByTestId('phone-lobby')).toBeVisible();
  await p.getByTestId('phone-claim-h1').click();
  await pickHero(p, 'phone-hero', 'hero_template.berserker.raging');   // move 4, melee: the approach + attack below needs it
  await p.getByTestId('phone-hero-name').fill('Ария');
  await p.getByTestId('phone-hero-ready').click();
  await expect(p.getByTestId('phone-ready')).toBeVisible();
  await pc.getByTestId('lobby-start').click();
  await expect(p.getByTestId('phone-hero')).toBeVisible();
  const ack = p.getByTestId('pause-ack');
  if (await ack.isVisible().catch(() => false)) await ack.click();
  await expect(p.getByTestId('end-turn')).toBeEnabled();
  const token = (JSON.parse((await p.evaluate(() => localStorage.getItem('tb.v2.device')))!) as { token: string }).token;
  return { p, pid, token, ctx };
}

type Box = { top: number; bottom: number; left: number; right: number; width: number; height: number };

/** Everything the turn needs is inside the visible height; the page does not scroll in either direction. */
async function hudFits(p: Page, label: string) {
  const g = await p.evaluate(() => {
    const box = (s: string) => {
      const e = document.querySelector(s);
      if (!e) return null;
      const r = e.getBoundingClientRect();
      return { top: r.top, bottom: r.bottom, left: r.left, right: r.right, width: r.width, height: r.height };
    };
    const tabs = [...document.querySelectorAll('.pp-nav button')].map((b) => {
      const r = b.getBoundingClientRect();
      const icon = b.querySelector('svg')?.getBoundingClientRect();
      return { w: r.width, h: r.height, iconOff: icon ? Math.abs((icon.left + icon.width / 2) - (r.left + r.width / 2)) : 0 };
    });
    return {
      vw: window.innerWidth, vh: window.innerHeight,
      scrollH: document.documentElement.scrollHeight, scrollW: document.documentElement.scrollWidth,
      map: box('[data-testid="board"]'), dock: box('[data-testid="pp-dock"]'), nav: box('.pp-nav'),
      end: box('[data-testid="end-turn"]'), state: box('[data-testid="phone-turn"]'), tabs, handle: box('.pp-sheet-handle'),
    };
  });
  expect(g.scrollH, `${label}: the page itself does not scroll`).toBeLessThanOrEqual(g.vh + 1);
  expect(g.scrollW, `${label}: no horizontal scroll`).toBeLessThanOrEqual(g.vw + 1);
  for (const k of ['map', 'dock', 'nav', 'end', 'state'] as const) {
    const b = g[k] as Box | null;
    expect(b, `${label}: ${k} rendered`).not.toBeNull();
    expect(b!.top, `${label}: ${k} top inside`).toBeGreaterThanOrEqual(-1);
    expect(b!.bottom, `${label}: ${k} bottom inside`).toBeLessThanOrEqual(g.vh + 1);
  }
  const map = g.map as Box, dock = g.dock as Box, end = g.end as Box, nav = g.nav as Box;
  expect(map.height, `${label}: the map keeps a usable size`).toBeGreaterThanOrEqual(110);
  if (dock.left >= map.right - 1) expect(dock.left, `${label}: dock beside the map`).toBeGreaterThanOrEqual(map.right - 1);
  else {
    // 0.3.0 rework U05/§3.2: in portrait the dock is a sheet OVER the lower part of the personal map (no page scroll
    // between the map and its actions); the map above the folded sheet stays the main working area
    expect(g.handle, `${label}: the sheet has a handle to fold/unfold it`).not.toBeNull();
    expect(dock.top - map.top, `${label}: the map above the sheet stays usable`).toBeGreaterThanOrEqual(Math.max(110, map.height * 0.45));
  }
  // D2 (V5): «end turn» is the panel's wide bottom button — one finger-high row, never a slab eating the map
  expect(end.height, `${label}: end turn is a bar control, not a slab`).toBeLessThanOrEqual(60);
  expect(end.height, `${label}: end turn is finger-sized`).toBeGreaterThanOrEqual(40);
  const w0 = g.tabs[0].w;
  for (const tb of g.tabs) {
    expect(Math.abs(tb.w - w0), `${label}: equal tab columns`).toBeLessThan(1.5);
    expect(tb.iconOff, `${label}: icon centred`).toBeLessThan(1.5);
    expect(tb.h, `${label}: tab finger-sized`).toBeGreaterThanOrEqual(40);
  }
  expect(Math.abs(w0 * g.tabs.length - nav.width), `${label}: tabs fill the bar`).toBeLessThan(2);
}

test('phone HUD: every size and orientation fits the visible height, toolbar/keyboard changes included', async ({ page: pc, browser, request }) => {
  const { p, ctx } = await phoneGame(browser, pc, request, 'hudfit');
  const sizes: [number, number, string][] = [
    [320, 568, 'SE'], [360, 640, 'small Android'], [390, 844, 'iPhone 12'], [393, 852, 'iPhone 15'], [430, 932, 'Pro Max'],
    [320, 440, 'SE + keyboard'], [390, 600, 'iPhone + toolbar'], [390, 664, 'iPhone Safari bars'],
    [844, 390, 'landscape'], [667, 375, 'landscape small'],
  ];
  for (const [w, h, name] of sizes) {
    await p.setViewportSize({ width: w, height: h });
    await expect.poll(async () => p.evaluate(() => Math.abs(document.querySelector('.pp-phone')!.getBoundingClientRect().height - window.innerHeight))).toBeLessThan(1);
    await hudFits(p, `${name} ${w}×${h}`);
    await shot(p, `hud-fit-${w}x${h}`);
  }
  // the toolbar shows and hides while playing: the HUD follows the visible height both ways
  await p.setViewportSize({ width: 390, height: 844 });
  await p.setViewportSize({ width: 390, height: 700 });
  await p.setViewportSize({ width: 390, height: 844 });
  await expect.poll(async () => (await p.getByTestId('end-turn').boundingBox())!.y + 44).toBeLessThan(845);
  await hudFits(p, 'toolbar back and forth');
  // U09: the phone fills its screen on an explicit tap where the browser allows it, and leaves it again
  const fs = p.getByTestId('phone-fullscreen');
  await expect(fs).toBeVisible();
  await fs.click();
  await expect.poll(() => p.evaluate(() => !!document.fullscreenElement)).toBe(true);
  await hudFits(p, 'full screen');
  await fs.click();
  await expect.poll(() => p.evaluate(() => !!document.fullscreenElement)).toBe(false);
  await ctx.close();
});

test('phone HUD: a tap picks the cell under the finger at touch-down even if the layout moves before release', async ({ page: pc, browser, request }) => {
  const { p, ctx } = await phoneGame(browser, pc, request, 'hudtap');
  const board = p.getByTestId('board');
  await tapCell(board, 1, 0);                        // waits for the fitted geometry
  await expect(p.getByTestId('cell-actions')).toBeVisible();
  await p.getByTestId('cell-close').click();
  const canvas = board.locator('canvas[role="application"]');
  const z = Number(await board.getAttribute('data-z')), ox = Number(await board.getAttribute('data-ox')), oy = Number(await board.getAttribute('data-oy'));
  const bb = (await canvas.boundingBox())!;
  await p.mouse.move(bb.x + ox + 2.5 * 48 * z, bb.y + oy + 1.5 * 48 * z);   // cell (2,1) → «3:2»
  await p.mouse.down();
  await p.setViewportSize({ width: 390, height: 560 });   // the toolbar / keyboard takes height mid-tap: the map re-fits
  await expect.poll(async () => (await board.getAttribute('data-z')) !== String(z) || (await board.getAttribute('data-oy')) !== String(oy)).toBe(true);
  await p.mouse.up();
  await expect(p.getByTestId('cell-actions')).toContainText(/3:2/);
  await ctx.close();
});

test('U2: one card tells the own attack and the enemy\'s answer to it; one tap puts it away, a reload does not replay it', async ({ page: pc, browser, request }) => {
  const { p, pid, token, ctx } = await phoneGame(browser, pc, request, 'hudroll', true);
  const v = await viewOf(request, pid, token);
  const enemy = (v.view.enemies as { id: string; pos: { x: number; y: number } }[])[0];
  await tapCell(p.getByTestId('board'), enemy.pos.x, enemy.pos.y);
  // too far for now: «go there → attack» in one tap, and the button says the attack ends the turn
  const attack = p.getByTestId(`act-attack-${enemy.id}`);
  await expect(attack).toHaveAttribute('data-approach', /\d+,\d+/);
  await expect(attack).toContainText(/Подойти|Approach/);
  // U4: the same command stands in the bottom bar, without scrolling to it
  const strike = p.getByTestId('pp-attack');
  await expect(strike).toBeInViewport({ ratio: 1 });
  await expect(strike).toHaveAttribute('data-approach', (await attack.getAttribute('data-approach'))!);
  await strike.click();

  const card = p.getByTestId('beat-card');
  await expect(card).toBeVisible();
  await expect(card).toHaveAttribute('data-own', '1');
  await expect(card.getByTestId('roll-title')).toContainText(/Атак|Attack/);
  await expect(card.getByTestId('roll-dice')).toHaveAttribute('data-rolling', '0', { timeout: 4000 });
  await expect(card.getByTestId('last-check-result')).toBeVisible();
  expect(Number(await card.getByTestId('roll-total').textContent())).not.toBeNaN();
  await expect(p.getByTestId('board')).toBeInViewport();       // the map stays on screen under the card
  const ownSeq = Number(await card.getByTestId('roll-result').getAttribute('data-seq'));

  // the thug (adjacent now) answered in the same server reply: its attack stands in the same card, after the own dice
  const answer = card.getByTestId('beat-line').first();
  await expect(answer).toHaveAttribute('data-side', 'enemy');
  expect(Number(await answer.getAttribute('data-beat'))).toBeGreaterThan(ownSeq);
  // told from the player's side: the enemy's hit is bad news (red), its miss is good news
  const verdict = answer.getByTestId('beat-line-roll');
  await expect(verdict).toHaveText(/попал|hit|промах|miss/i);
  await expect(verdict).toHaveClass(/попал|\bhit/i.test((await verdict.textContent())!) ? /\berr\b/ : /\bok\b/);
  await shot(p, 'hud-roll-01-own-and-answer');
  await expect(card).toBeInViewport({ ratio: 1 });
  await card.getByTestId('roll-next').click();
  await expect(p.getByTestId('beat-card')).toHaveCount(0);       // one tap, no chain of older cards

  await p.reload();
  await expect(p.getByTestId('phone-hero')).toBeVisible();
  await expect(p.getByTestId('beat-card')).toHaveCount(0);       // the journal keeps old results, the HUD does not replay them
  await openSection(p, 'journal');
  await expect(p.getByTestId('log')).toContainText(/атак|attack/i);
  await ctx.close();
});

test('PC solo: map + the same personal panel at the side fit 1280×720, 1440×900 and 1920×1080 without page scroll', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'hudpc', { enemy: true });
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto(`/game?campaign=${encodeURIComponent(camp.id)}&version=1&mode=no_gm`);
  await page.getByTestId('devices-pc').check();
  await page.getByTestId('lobby-count').fill('1');
  await page.getByTestId('lobby-next').click();
  await pickHero(page, 'solo-h1', { index: 1 });
  await page.getByTestId('solo-h1-name').fill('Ирма');
  await page.getByTestId('solo-h1-ready').click();
  await page.getByTestId('lobby-start').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  const ack = page.getByTestId('pause-ack');
  if (await ack.isVisible().catch(() => false)) await ack.click();
  await expect(page.getByTestId('field-board')).toBeVisible();
  for (const [w, h] of [[1280, 720], [1440, 900], [1920, 1080]] as const) {
    await page.setViewportSize({ width: w, height: h });
    await expect.poll(async () => page.evaluate(() => document.documentElement.scrollHeight <= innerHeight + 1)).toBe(true);
    const g = await page.evaluate(() => {
      const b = (s: string) => document.querySelector(s)!.getBoundingClientRect();
      return { vw: innerWidth, vh: innerHeight, sw: document.documentElement.scrollWidth, panel: b('[data-testid="player-panel"]').toJSON(), end: b('[data-testid="end-turn"]').toJSON(),
        board: b('[data-testid="field-board"]').toJSON() };
    });
    expect(g.sw, `${w}×${h} no horizontal scroll`).toBeLessThanOrEqual(g.vw + 1);
    expect(g.end.bottom, `${w}×${h} end turn visible`).toBeLessThanOrEqual(g.vh + 1);
    expect(g.panel.bottom).toBeLessThanOrEqual(g.vh + 1);
    expect(g.panel.width, `${w}×${h} side panel is a column, not the screen`).toBeLessThan(g.vw * 0.4);
    expect(g.board.width, `${w}×${h} the map takes most of the width`).toBeGreaterThan(g.vw * 0.5);
    await shot(page, `hud-pc-${w}x${h}`);
  }
});
