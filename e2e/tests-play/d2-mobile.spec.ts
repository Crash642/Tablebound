import { devices, expect, test, type APIRequestContext, type Browser, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { openSection, publishCampaign, shot, tapCell, viewOf, pickHero } from './helpers';

/**
 * 0.3.2 D2 «один экран на одну задачу» (shared/DECISIONS «Мобильный интерфейс»), on an emulated phone (Playwright
 * device emulation — NOT a real phone): the map is the main screen and keeps its camera under the personal sections
 * and the event screen; one «Hero» button opens the sections; combat shows portrait cards of the visible enemies with
 * the server's verdicts; the experimental target hold only selects; «Перейти в …» is its own command next to «end turn».
 */
const VIDEO = process.env.D2_VIDEO_DIR;

async function phoneGame(browser: Browser, pc: Page, request: APIRequestContext, tag: string, opts: Parameters<typeof publishCampaign>[2]) {
  const camp = await publishCampaign(request, tag, { maxHeroes: 1, ...opts });
  await pc.goto(`/game?campaign=${encodeURIComponent(camp.id)}&version=1&mode=no_gm`);
  await pc.getByTestId('lobby-count').fill('1');
  await pc.getByTestId('devices-phones').check();
  await pc.getByTestId('lobby-next').click();
  await expect(pc.getByTestId('lobby-step2')).toBeVisible();
  const pid = new URL(pc.url()).searchParams.get('playthrough')!;
  await pc.getByTestId('lobby-invite').click();
  const code = (await pc.getByTestId('lobby-code').textContent())!.trim();
  if (VIDEO) mkdirSync(VIDEO, { recursive: true });
  const ctx = await browser.newContext({ ...devices['iPhone 12'], ...(VIDEO ? { recordVideo: { dir: VIDEO, size: { width: 390, height: 844 } } } : {}) });
  const p = await ctx.newPage();
  await p.goto('/phone');
  await p.getByTestId('phone-code').fill(code);
  await p.getByTestId('phone-pair-submit').click();
  await p.getByTestId('phone-claim-h1').click();
  await pickHero(p, 'phone-hero', 'hero_template.berserker.raging');
  await p.getByTestId('phone-hero-name').fill('Ария');
  await p.getByTestId('phone-hero-ready').click();
  await pc.getByTestId('lobby-start').click();
  await expect(p.getByTestId('phone-hero')).toBeVisible();
  const token = (JSON.parse((await p.evaluate(() => localStorage.getItem('tb.v2.device')))!) as { token: string }).token;
  return { p, pid, token, ctx };
}

const cam = (p: Page) => p.getByTestId('board').evaluate((b) => [b.getAttribute('data-z'), b.getAttribute('data-ox'), b.getAttribute('data-oy')].join('|'));

/** Fold the action sheet, frame the whole location, tap the cell (the sheet opens again by itself). */
async function pick(p: Page, x: number, y: number) {
  const handle = p.getByTestId('pp-sheet-handle');
  if (await handle.getAttribute('aria-expanded') === 'true') await handle.click();
  const fit = p.getByTestId('board-fit');
  for (let i = 0; i < 2 && await fit.getAttribute('data-whole') !== '1'; i++) await fit.click();
  await tapCell(p.getByTestId('board'), x, y);
}

/** Step through the ordered result cards (own roll → enemy answers) until none is left. */
async function drainResults(p: Page) {
  for (let i = 0; i < 8; i++) {
    const next = p.getByTestId('roll-next').first();
    if (!(await next.isVisible().catch(() => false))) { await p.waitForTimeout(400); if (!(await next.isVisible().catch(() => false))) return; }
    await next.click();
  }
}

test('combat: portrait cards of both visible enemies, target change, server reasons, hold experiment (2 → 1 aware)', async ({ page: pc, browser, request }) => {
  const { p, pid, token, ctx } = await phoneGame(browser, pc, request, 'd2fight', { twoEnemies: true });
  const ack = p.getByTestId('pause-ack');
  if (await ack.isVisible().catch(() => false)) await ack.click();
  const cards = p.getByTestId('combat-cards');
  await expect(cards).toBeVisible();
  await expect(cards).toHaveAttribute('data-count', '2');
  const v = await viewOf(request, pid, token);
  expect(v.view.combat).toBe(true);
  const [A, B] = (v.view.enemies as { id: string; alive: boolean }[]).filter((e) => e.alive).map((e) => e.id);
  for (const id of [A, B]) {
    await expect(p.getByTestId(`combat-card-${id}`)).toBeVisible();
    // the verdict is the server's: an attack now, an approach, or the reason it is closed — never empty
    await expect(p.getByTestId(`combat-reason-${id}`)).not.toBeEmpty();
  }
  await shot(p, 'd2-combat-01-two-cards-390x844');
  // a card selects the enemy's cell: the attack and every other allowed action are the ordinary cell actions
  await p.getByTestId(`combat-card-${A}`).tap();
  await expect(p.getByTestId(`combat-card-${A}`)).toHaveAttribute('data-selected', '1');
  await expect(p.getByTestId(`enemy-${A}`)).toBeVisible();
  await expect(p.getByTestId(`act-attack-${A}`)).toBeVisible();
  await p.getByTestId(`combat-card-${B}`).tap();
  await expect(p.getByTestId(`combat-card-${B}`)).toHaveAttribute('data-selected', '1');
  await expect(p.getByTestId(`combat-card-${A}`)).toHaveAttribute('data-selected', '0');
  await expect(p.getByTestId(`enemy-${B}`)).toBeVisible();
  await expect(p.getByTestId(`enemy-${A}`)).toHaveCount(0);
  await shot(p, `d2-combat-02-target-${B}`);
  // back to the map: tapping the selected card again clears the target; the map stays the screen
  await p.getByTestId(`combat-card-${B}`).tap();
  await expect(p.getByTestId(`combat-card-${B}`)).toHaveAttribute('data-selected', '0');
  await expect(p.getByTestId('board')).toBeInViewport();

  // the hold experiment is off by default and reversible; it survives a reload (local to this device)
  const hold = p.getByTestId('combat-hold');
  await expect(hold).not.toBeChecked();
  await hold.check();
  expect(await p.evaluate(() => localStorage.getItem('tb.exp.hold_target'))).toBe('1');
  await p.reload();
  await expect(p.getByTestId('combat-hold')).toBeChecked();

  // attack thug2 (one tap: approach → attack); nothing attacks by itself afterwards
  await p.getByTestId(`combat-card-${B}`).tap();
  const attack = p.getByTestId(`act-attack-${B}`);
  await expect(attack).toBeVisible();
  await attack.click();
  await drainResults(p);
  const ended = await p.getByTestId('end-turn').isEnabled().catch(() => false);
  if (ended) await p.getByTestId('end-turn').click();
  await drainResults(p);
  await expect(p.getByTestId('phone-turn')).toHaveAttribute('data-state', /mine|outcome/, { timeout: 20_000 });
  if (await p.getByTestId('phone-turn').getAttribute('data-state') === 'mine') {
    const count = Number(await cards.getAttribute('data-count'));
    const note = p.getByTestId('combat-hold-note');
    if (count === 2) {
      // the remembered target is kept (and said so) — or dropped with words if it went out of reach; never swapped
      await expect(note).toHaveAttribute('data-note', /held|lost/);
      if (await note.getAttribute('data-note') === 'held') await expect(p.getByTestId(`combat-card-${B}`)).toHaveAttribute('data-selected', '1');
    } else if (count === 1) {
      await expect(note).toHaveAttribute('data-note', /single|lost/);
    }
    await shot(p, 'd2-combat-03-hold-next-turn');
    // no automatic attack happened: the selected enemy's attack still waits for a tap
    const logs = (await viewOf(request, pid, token)).view.turn as { acted?: boolean };
    expect(logs.acted ?? false).toBe(false);
  }
  for (const [w, h] of [[360, 640], [844, 390], [390, 844]] as const) {
    await p.setViewportSize({ width: w, height: h });
    await p.waitForTimeout(300);
    const scrollW = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(scrollW, `${w}×${h}: no sideways scroll`).toBeLessThanOrEqual(1);
    await shot(p, `d2-combat-04-${w}x${h}`);
  }
  await ctx.close();
});

test('the map keeps its camera under the sections and the event screen; «Hero» opens the sections; an event is its own screen', async ({ page: pc, browser, request }) => {
  const { p, ctx } = await phoneGame(browser, pc, request, 'd2screens', { narrative: true });
  const ack = p.getByTestId('pause-ack');
  if (await ack.isVisible().catch(() => false)) await ack.click();
  await expect(p.getByTestId('end-turn')).toBeEnabled();
  // zoom in: the camera of the personal map
  await p.getByRole('button', { name: /Приблизить|Zoom in/ }).click();
  await p.waitForTimeout(250);
  const before = await cam(p);
  await shot(p, 'd2-screens-01-map');
  // one «Hero» button → the sections, each one screen; the bottom switches between them
  await openSection(p, 'hero');
  await expect(p.getByTestId('board')).not.toBeVisible();
  for (const k of ['items', 'team', 'quests', 'journal'] as const) {
    await p.getByTestId(`ptab-${k}`).tap();
    await expect(p.getByTestId(`pp-screen-${k}`)).toBeVisible();
  }
  await shot(p, 'd2-screens-02-journal');
  await p.getByTestId('pnav-map').tap();
  await expect(p.getByTestId('board')).toBeVisible();
  expect(await cam(p), 'the camera is where the player left it').toBe(before);

  // walking onto the narration cell opens the event screen over the (still mounted) map
  await pick(p, 0, 2);
  await p.getByTestId('act-move').click();
  const ev = p.getByTestId('pp-event-screen');
  await expect(ev).toBeVisible();
  await expect(p.getByTestId('narrative-text')).toBeVisible();
  await expect(p.getByTestId('pause-ack')).toBeInViewport();
  await shot(p, 'd2-screens-03-event');
  const z = (await cam(p)).split('|')[0];
  // «to the map» looks at the map without losing the choice; the way back is one tap
  await p.getByTestId('pp-event-map').tap();
  await expect(p.getByTestId('board')).toBeVisible();
  await expect(p.getByTestId('pp-event-back')).toBeVisible();
  await shot(p, 'd2-screens-04-peek');
  await p.getByTestId('pp-event-back').tap();
  await expect(ev).toBeVisible();
  // a rotation while the event waits keeps the event and its answer
  await p.setViewportSize({ width: 844, height: 390 });
  await expect(ev).toBeVisible();
  await expect(p.getByTestId('pause-ack')).toBeInViewport();
  await shot(p, 'd2-screens-05-event-landscape');
  await p.setViewportSize({ width: 390, height: 844 });
  // a reconnect while the event waits keeps it too
  await p.reload();
  await expect(p.getByTestId('pp-event-screen')).toBeVisible();
  await p.getByTestId('pause-ack').click();
  await expect(p.getByTestId('pp-event-screen')).toHaveCount(0);
  await expect(p.getByTestId('board')).toBeVisible();
  void z;
  await ctx.close();
});

test('«Перейти в …» is its own command next to «end turn» at the exit, and stays after a declined proposal', async ({ page: pc, browser, request }) => {
  const { p, pid, token, ctx } = await phoneGame(browser, pc, request, 'd2travel', {});
  const ack = p.getByTestId('pause-ack');
  if (await ack.isVisible().catch(() => false)) await ack.click();
  const exit = { x: 7, y: 5 };
  for (let turn = 0; turn < 6; turn++) {
    type V = { me: { pos: { x: number; y: number } }; legal_moves?: [number, number][] };
    let v = (await viewOf(request, pid, token)).view as V;
    // the new turn's moves arrive with the turn: wait for them (never pick the hero's own cell)
    for (let i = 0; i < 20 && !(v.legal_moves ?? []).length && !(v.me.pos.x === exit.x && v.me.pos.y === exit.y); i++) { await p.waitForTimeout(250); v = (await viewOf(request, pid, token)).view as V; }
    if (v.me.pos.x === exit.x && v.me.pos.y === exit.y) break;
    await expect(p.getByTestId('pp-travel-t1')).toHaveCount(0);      // away from the exit: no «go» command
    const moves = v.legal_moves ?? [];
    const best = moves.reduce((a, m) => (Math.abs(m[0] - exit.x) + Math.abs(m[1] - exit.y) < Math.abs(a[0] - exit.x) + Math.abs(a[1] - exit.y) ? m : a), [v.me.pos.x, v.me.pos.y] as [number, number]);
    await pick(p, best[0], best[1]);
    await shot(p, `d2-travel-00-turn${turn}-pick-${best.join('-')}`);
    await p.getByTestId('act-move').click();
    await expect.poll(async () => ((await viewOf(request, pid, token)).view as { me: { pos: { x: number } } }).me.pos.x).toBe(best[0]);
    if (best[0] === exit.x && best[1] === exit.y) break;
    await p.getByTestId('end-turn').click();
    await expect(p.getByTestId('phone-turn')).toHaveAttribute('data-state', 'mine', { timeout: 15_000 });
  }
  const go = p.getByTestId('pp-travel-t1');
  await expect(go).toBeVisible();
  await expect(go).toBeEnabled();
  await expect(go).toContainText(/Перейти|Go/);   // an unexplored scene keeps its name to itself
  await expect(p.getByTestId('end-turn')).toBeVisible();               // two different commands
  await shot(p, 'd2-travel-01-at-exit');
  await go.click();
  const decline = p.getByTestId('pause-decline');
  if (await decline.isVisible({ timeout: 3000 }).catch(() => false)) {
    await decline.click();
    await expect(p.getByTestId('pp-travel-t1')).toBeVisible();          // still there, no hero to choose again
    await p.getByTestId('pp-travel-t1').click();
    await p.getByTestId('pause-ack').click();
  }
  await expect.poll(async () => ((await viewOf(request, pid, token)).view as { scene?: { id: string } }).scene?.id, { timeout: 15_000 }).toBe('s2');
  await shot(p, 'd2-travel-02-arrived');
  await ctx.close();
});
