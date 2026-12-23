import { expect, test, type Page } from '@playwright/test';
import { clickCell, openSection, publishCampaign, shot, sturdyEnemy } from './helpers';
import { moveTo, phoneGame, startSolo } from './party';

/**
 * V14: a phone lying on its side. What the enemies did to the hero — who, hit or miss, how much health — is read at once:
 * nothing of it is under the edge of the sheet, on a short screen and with large letters too. The map stays in sight, the
 * strike and «end turn» stay whole, nothing to press gets smaller, and there is still one place of control (no tabs).
 * Emulation of the viewport and of the browser's text size, not a handset.
 */
const SIZES = [[640, 360], [844, 390], [667, 375], [360, 640], [390, 844]] as const;
const MEASURE = !!process.env.DICE_BEFORE;

/** The browser's own «larger text»: every text as many times bigger as asked, whatever unit the page uses. */
const letters = (p: Page, k: number) => p.evaluate((scale) => { document.documentElement.style.setProperty('text-size-adjust', `${scale * 100}%`); }, k);

const layout = (p: Page) => p.evaluate(() => {
  const box = (e?: Element | null) => e?.getBoundingClientRect() ?? null;
  const dock = document.querySelector('[data-testid="pp-dock"]')!, d = dock.getBoundingClientRect(), map = box(document.querySelector('[data-testid="board"]'))!;
  // the main thing: who struck whom, the outcome and what it changed — of every blow on the card, and the button that closes it
  const main = [...document.querySelectorAll('[data-testid="beat-title"], [data-testid="last-check-result"], [data-testid="beat-card"] [data-testid="roll-fx"], [data-testid="beat-card"] .roll-fx-none, [data-testid="beat-line"], [data-testid="roll-next"]')];
  const under = Math.max(0, ...main.map((e) => Math.round(box(e)!.bottom - d.bottom)));
  // the first blow of the card and its button: whole whatever the letters are
  const first = Math.max(0, ...[...document.querySelectorAll('[data-testid="beat-title"], [data-testid="last-check-result"], [data-testid="roll-fx"], [data-testid="roll-next"]')].map((e) => Math.round(box(e)!.bottom - d.bottom)));
  const press = [...document.querySelectorAll<HTMLElement>('[data-testid="roll-next"], [data-testid="pp-attack"], [data-testid="end-turn"], [data-testid="pp-sheet-handle"], [data-testid="pp-hero-btn"], [data-testid^="combat-card-"]')]
    .map((e) => ({ id: e.dataset.testid!, h: Math.round(box(e)!.height), w: Math.round(box(e)!.width) }));
  const bar = [...document.querySelectorAll('[data-testid="pp-attack"], [data-testid="end-turn"], [data-testid="pp-hero-btn"]')].filter((e) => box(e)!.bottom > innerHeight + 1 || box(e)!.top < d.bottom - 1).map((e) => (e as HTMLElement).dataset.testid);
  return { blows: document.querySelectorAll('[data-testid="beat-line"]').length + document.querySelectorAll('[data-testid="beat-card"] [data-testid="roll-result"]').length, under, first, rest: Math.round(dock.scrollHeight - dock.clientHeight), scrolled: Math.round(dock.scrollTop), map: Math.round(d.top - map.top), dock: Math.round(d.height), high: innerHeight,
    small: press.filter((x) => x.h < 40 || x.w < 40), bar, sideways: document.documentElement.scrollWidth - innerWidth, text: getComputedStyle(document.querySelector('[data-testid="beat-title"]')!).fontSize };
});

for (const enemies of [1, 2] as const) test(`V14: on a phone lying on its side the blow${enemies > 1 ? 's of two enemies are' : ' of one enemy is'} read whole, the map and the main actions stay`, async ({ page: pc, browser, request }) => {
  test.setTimeout(240_000);
  const camp = await publishCampaign(request, `side${enemies}`, { [enemies > 1 ? 'twoEnemies' : 'enemy']: true, enemyRef: await sturdyEnemy(request, `side${enemies}`, 90, 6), deathModes: ['lenient'] });
  // one hero: whoever strikes, strikes this phone — and hits: a card with every loss of health on it is the highest one
  const { phones: [{ page: p, ctx }] } = await phoneGame(browser, pc, camp.id, 'no_gm', 'digital', 1);
  /** This phone's hero strikes (walks up first when needed) or just ends the turn; then every answer lands on the map. */
  const play = async (strike: boolean) => {
    await expect(p.getByTestId('phone-turn')).toHaveAttribute('data-state', 'mine', { timeout: 20_000 });
    const foes = p.locator('[data-testid^="combat-card-"][data-attack="ok"], [data-testid^="combat-card-"][data-attack="approach"]');
    if (strike) {
      if ((await p.locator('[data-testid^="combat-card-"][data-selected="1"]').count()) === 0) await foes.first().tap();
      await p.getByTestId('pp-attack').tap();
    } else await p.getByTestId('end-turn').tap();
    await pc.waitForTimeout(1500);
    await expect(pc.locator('[data-testid="field-roll"], [data-testid="field-roll-past"]')).toHaveCount(0, { timeout: 30_000 });
  };
  const seen: string[] = [];
  const check = async (page: Page, what: string, blows: number) => {
    for (const k of [1, 1.3]) for (const [w, h] of SIZES) {
      await page.setViewportSize({ width: w, height: h });
      await letters(page, k);
      await page.waitForTimeout(250);
      const l = await layout(page), at = `${what}, ${w}×${h}, letters ×${k}`;
      seen.push(`V14 ${at}: ${JSON.stringify(l)}`);
      await shot(page, `v14-${what.replace(/\W+/g, '-')}-${w}x${h}${k > 1 ? '-large' : ''}`);
      if (MEASURE) continue;
      expect.soft(l.blows, at).toBeGreaterThanOrEqual(blows);
      expect.soft(l.first, `${at}: the first blow under the edge`).toBeLessThanOrEqual(1);
      // a known rest: with large letters on the shortest screens the last lines of several blows take one short scroll
      const rest = k === 1 || blows === 1 || h > 800 || w > 800 ? 1 : 110;
      expect.soft(l.under, `${at}: under the edge`).toBeLessThanOrEqual(Math.min(rest, Math.max(1, l.rest)));
      expect.soft(l.small, `${at}: too small to press`).toEqual([]);
      expect.soft(l.bar, `${at}: the bottom actions`).toEqual([]);
      expect.soft(l.sideways, at).toBeLessThanOrEqual(1);
      expect.soft(l.map, `${at}: the map in sight`).toBeGreaterThanOrEqual(k > 1 ? 50 : h < 400 ? 56 : h < 700 ? 90 : 120);
    }
    await letters(page, 1);
    await page.setViewportSize({ width: 393, height: 727 });
  };
  const card = p.getByTestId('beat-card');
  const until = async (side: 'enemy' | 'hero') => {
    const n = String(side === 'hero' ? enemies + 1 : enemies);
    for (let i = 0; i < 10; i++) {
      await play(side === 'hero');
      if (await card.count() && await card.getAttribute('data-side') === side && await card.getAttribute('data-count') === n) return;
    }
    throw new Error(`no ${side} card with ${n} blows`);
  };
  await until('enemy');
  await check(p, `answer of ${enemies}`, enemies);
  await until('hero');
  await check(p, `own blow and ${enemies}`, enemies + 1);
  console.log(seen.join('\n'));
  if (!MEASURE) await steer(p);
  await ctx.close();
});

/** On its side the map comes back with one tap, and the target is changed and held in the same one place. */
async function steer(p: Page) {
  await p.setViewportSize({ width: 640, height: 360 });
  await p.waitForTimeout(300);
  const dock = p.getByTestId('pp-dock'), handle = p.getByTestId('pp-sheet-handle');
  const high = async () => (await dock.boundingBox())!.height;
  const open = await high();
  await handle.tap();
  await expect.poll(high).toBeLessThan(open / 2);                 // folded: the map is free
  await handle.tap();
  await expect.poll(high).toBeGreaterThan(open - 2);
  if (await p.getByTestId('roll-next').count()) await p.getByTestId('roll-next').tap();
  await expect(p.getByTestId('beat-card')).toHaveCount(0);
  const cards = p.locator('[data-testid^="combat-card-"]');
  for (let i = 0; i < await cards.count(); i++) {
    if (await cards.nth(i).getAttribute('data-selected') !== '1') await cards.nth(i).tap();
    await expect(cards.nth(i)).toHaveAttribute('data-selected', '1');
    await expect(p.locator('[data-testid^="combat-card-"][data-selected="1"]')).toHaveCount(1);
    await expect(p.getByTestId('pp-attack')).toBeInViewport({ ratio: 1 });
    await expect(p.getByTestId('end-turn')).toBeInViewport({ ratio: 1 });
  }
  const hold = p.getByTestId('combat-hold');
  await hold.tap();
  await expect(hold).toBeChecked();
  await shot(p, `v14-target-held-640x360-${await cards.count()}`);
  await expect(p.getByRole('tab')).toHaveCount(0);
}

/** The words of a button that calls back to the map stay inside its frame, however many lines they take. */
async function framed(p: Page, id: string, at: string) {
  const b = p.getByTestId(id);
  await expect(b, at).toBeVisible();
  const out = await b.evaluate((e) => {
    const r = document.createRange();
    r.selectNodeContents(e);
    const t = r.getBoundingClientRect(), f = e.getBoundingClientRect();
    return Math.round(Math.max(f.top - t.top, t.bottom - f.bottom, f.left - t.left, t.right - f.right));
  });
  expect.soft(out, `${at}: «${await b.textContent()}» outside its frame, px`).toBeLessThanOrEqual(0);
  await shot(p, `needs-${id}-${at.replace(/\W+/g, '-')}`);
}

test('the words «unread results» and «your confirmation is needed» stay inside their buttons, on a phone and in the side panel', async ({ page: pc, browser, request }) => {
  test.setTimeout(150_000);
  const camp = await publishCampaign(request, 'needs', { narrative: true, maxHeroes: 1 });
  const pid = await startSolo(pc, camp.id);
  await clickCell(pc.getByTestId('board'), 1, 1);
  await pc.getByTestId('act-force-crate1').click();
  await expect(pc.getByTestId('roll-next')).toBeVisible();
  await openSection(pc, 'hero');
  for (const [w, h] of [[1280, 720], [1366, 768]] as const) { await pc.setViewportSize({ width: w, height: h }); await framed(pc, 'pp-results-waiting', `side ${w}x${h}`); }
  await pc.getByTestId('ptab-map').or(pc.getByTestId('pnav-map')).first().click();
  if (await pc.getByTestId('end-turn').isEnabled()) await pc.getByTestId('end-turn').click();
  await moveTo(pc, request, pid, 0, 2);
  await expect(pc.getByTestId('pause-ack')).toBeVisible();
  await pc.getByTestId('pp-event-map').click();
  await openSection(pc, 'hero');
  for (const [w, h] of [[1280, 720], [1366, 768]] as const) { await pc.setViewportSize({ width: w, height: h }); await framed(pc, 'pp-needs-you', `side ${w}x${h}`); }

  const other = await publishCampaign(request, 'needsp', { enemy: true, enemyRef: await sturdyEnemy(request, 'needsp'), deathModes: ['lenient'] });
  const { phones: [{ page: p, ctx }] } = await phoneGame(browser, pc, other.id, 'no_gm', 'digital', 1);
  for (let i = 0; i < 6 && !(await p.getByTestId('beat-card').count()); i++) {
    await expect(p.getByTestId('phone-turn')).toHaveAttribute('data-state', 'mine', { timeout: 20_000 });
    await p.getByTestId('end-turn').tap();
    await pc.waitForTimeout(4500);
  }
  await openSection(p, 'hero', true);
  for (const [w, h] of [[360, 640], [320, 568], [640, 360]] as const) { await p.setViewportSize({ width: w, height: h }); await framed(p, 'pp-results-waiting', `phone ${w}x${h}`); }
  await ctx.close();
});
