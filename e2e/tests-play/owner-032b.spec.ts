import { expect, test, type APIRequestContext, type Browser, type Page } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { analyseFrames as analyse, SHOTS, startFrameSampler as startSampler, stopFrameSampler as stopSampler } from './helpers';

/**
 * Evidence of the owner's five 0.3.2 remarks (screens 01-cover … 05-heroes), the same file before and after the fix:
 * it MEASURES and records (screenshots, per-frame trace, video, JSON) instead of asserting, so the run on the old
 * build documents the defects and the run on the new one documents the result. The hard regressions live in
 * d0-book.spec.ts and d0-d2.spec.ts. OWNER_EVIDENCE_DIR picks the output folder (before/after).
 */
const OUT = process.env.OWNER_EVIDENCE_DIR ?? resolve(SHOTS, '..', 'owner-032b');
mkdirSync(OUT, { recursive: true });
const report: Record<string, unknown> = {};
const put = (k: string, v: unknown) => { report[k] = v; writeFileSync(`${OUT}/measurements.json`, JSON.stringify(report, null, 2)); };

const TEMPLATES = ['hero_template.warrior.veteran', 'hero_template.mage.cryomancer', 'hero_template.healer.field_medic'];
const NAMES = ['Ирма', 'Святослав Длинноимённый', 'Лада'];

async function save(request: APIRequestContext, campaign: string, heroes: number): Promise<string> {
  const p = await (await request.post('/api/v2/playthroughs', { data: { campaign_id: campaign, version: 1, mode: 'solo', setup: {} } })).json();
  const st = await request.post(`/api/v2/playthroughs/${p.id}/commands`, { data: {
    command_id: `own${Date.now()}${heroes}${campaign.length}`, type: 'start', expected_revision: 0,
    payload: { heroes: TEMPLATES.slice(0, heroes).map((t, i) => ({ id: `h${i + 1}`, name: NAMES[i], template_id: t })) } } });
  expect((await st.json()).status, await st.text()).toBe('committed');
  expect((await request.post(`/api/v2/playthroughs/${p.id}/save-and-finish`, { data: {} })).status()).toBe(200);
  return p.id;
}

type Box = { x: number; y: number; w: number; h: number };
const area = (a: Box, b: Box) => Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)) * Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));

async function settle(page: Page) {
  await page.evaluate(async () => {
    await document.fonts.ready;
    await Promise.all([...document.images].map((i) => (i.complete ? null : new Promise((r) => { i.onload = i.onerror = r; }))));
  });
  await page.waitForTimeout(250);
}

test.describe.configure({ mode: 'serial' });

test('setup: two saves of the built-in stories (Ведьмы with three heroes, then Царство теней with one)', async ({ request }) => {
  await save(request, 'witches', 3);
  await save(request, 'shadow_kingdom', 1);
});

test('01 cover: what the light page frames, and where', async ({ browser }) => {
  const out: Record<string, unknown> = {};
  for (const [w, h] of [[1366, 768], [1920, 1080], [1280, 720]] as const) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h } });
    const page = await ctx.newPage();
    const media: string[] = [];
    page.on('request', (r) => { if (r.url().includes('/api/v2/media/')) media.push(new URL(r.url()).pathname); });
    await page.goto('/');
    await expect(page.getByTestId('last-save')).toBeVisible();
    await settle(page);
    out[`${w}x${h}`] = await page.evaluate(() => {
      const r = (el: Element | null) => { if (!el) return null; const b = el.getBoundingClientRect(); return { x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height) }; };
      const pic = document.querySelector<HTMLElement>('[data-testid=last-save-picture]');
      const img = pic?.querySelector('img');
      return { kind: pic?.dataset.kind ?? null, src: img?.currentSrc ?? null, natural: img ? [img.naturalWidth, img.naturalHeight] : null,
        picture: r(pic), page: r(document.querySelector('.tb-page-light')), title: r(document.querySelector('.tb-page-light .tb-page-title')),
        mask: pic ? getComputedStyle(pic).maskImage || getComputedStyle(pic).webkitMaskImage : null };
    });
    (out[`${w}x${h}`] as Record<string, unknown>).media_requests = media;
    await page.screenshot({ path: `${OUT}/01-cover-${w}x${h}.png` });
    await page.locator('.tb-page-light').screenshot({ path: `${OUT}/01-cover-page-${w}x${h}.png` });
    await ctx.close();
  }
  put('01_cover', out);
});

async function flashRun(browser: Browser, name: string, hold: boolean) {
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 }, recordVideo: { dir: `${OUT}/video-tmp`, size: { width: 1366, height: 768 } } });
  const page = await ctx.newPage();
  await page.goto('/');
  await expect(page.getByTestId('continue')).toBeVisible();
  await settle(page);
  // the responses of saves and catalog are held while a step is open, then released in different orders
  let gates: (() => void)[] = [];
  if (hold) {
    for (const pattern of ['**/api/v2/saves', '**/api/v2/catalog']) {
      await page.route(pattern, async (route) => {
        await new Promise<void>((r) => gates.push(r));
        await route.continue();
      });
    }
  }
  await startSampler(page);
  const release = async (reverse = false) => { const g = reverse ? [...gates].reverse() : gates; gates = []; for (const f of g) { f(); await page.waitForTimeout(120); } };
  // Начать игру → mode modal → Esc
  await page.getByTestId('menu-start').click();
  await expect(page.getByTestId('mode-campaign')).toBeVisible();
  await page.waitForTimeout(400);
  await release();
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('mode-campaign')).toHaveCount(0);
  await page.waitForTimeout(400);
  await release(true);
  // Настройки → close cross
  await page.getByTestId('menu-settings').click();
  await expect(page.locator('.tb-modal')).toBeVisible();
  await page.waitForTimeout(300);
  await page.getByTestId('modal-close').click();
  await page.waitForTimeout(400);
  await release();
  // Другие сохранения → Esc
  await page.getByTestId('other-saves').click();
  await expect(page.getByTestId('saves-modal')).toBeVisible();
  await page.waitForTimeout(300);
  await page.keyboard.press('Escape');
  await page.waitForTimeout(400);
  await release(true);
  // clicks on the background and on the light page, browser back after a step
  await page.mouse.click(40, 380);
  await page.locator('.tb-page-light').click();
  await page.getByTestId('menu-start').click();
  await page.getByTestId('mode-campaign').click();
  await expect(page.getByTestId('mode-no_gm')).toBeVisible();
  await page.goBack();
  await page.goBack();
  await page.waitForTimeout(600);
  await release();
  await page.waitForTimeout(300);
  const frames = await stopSampler(page);
  const result = analyse(frames);
  await page.screenshot({ path: `${OUT}/02-flash-${name}-end.png` });
  const video = page.video();
  await ctx.close();
  if (video) await video.saveAs(`${OUT}/02-transitions-${name}.webm`);
  writeFileSync(`${OUT}/02-frames-${name}.json`, JSON.stringify(frames));
  return result;
}

test('02 flash: every painted frame between ready menu and the steps, normal speed and held responses', async ({ browser }) => {
  put('02_flash_normal', await flashRun(browser, 'normal', false));
  put('02_flash_held', await flashRun(browser, 'held', true));
});

test('02b flash: the reset frame itself under a held save list (the screenshot the owner saw)', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/');
  await expect(page.getByTestId('continue')).toBeVisible();
  let gate: (() => void) | null = null;
  await page.route('**/api/v2/saves', async (route) => { await new Promise<void>((r) => { gate = r; }); await route.continue(); });
  await page.getByTestId('menu-start').click();
  await expect(page.getByTestId('mode-campaign')).toBeVisible();
  await page.keyboard.press('Escape');
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${OUT}/02-flash-held-frame.png` });
  put('02b_held_frame', { wait_visible: await page.locator('.tb-page-wait').isVisible(), continue_count: await page.getByTestId('continue').count() });
  (gate as (() => void) | null)?.();
});

test('03 theme: the windows over the book (mode, catalog, settings, saves)', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/');
  await page.getByTestId('menu-start').click();
  await expect(page.getByTestId('mode-campaign')).toBeVisible();
  await settle(page);
  const colours = () => page.evaluate(() => {
    const m = document.querySelector('.tb-modal')!, s = getComputedStyle(m), title = getComputedStyle(document.querySelector('.tb-modal-title')!);
    return { background: s.backgroundImage !== 'none' ? s.backgroundImage : s.backgroundColor, border: s.borderColor, title: title.color, title_font: title.fontFamily };
  });
  put('03_theme_mode', await colours());
  await page.screenshot({ path: `${OUT}/03-theme-mode.png` });
  await page.getByTestId('mode-campaign').click();
  await page.getByTestId('mode-no_gm').click();
  await expect(page.getByTestId('catalog-list')).toBeVisible();
  await settle(page);
  await page.screenshot({ path: `${OUT}/03-theme-catalog.png` });
  await page.goto('/settings');
  await expect(page.locator('.tb-modal')).toBeVisible();
  await settle(page);
  await page.screenshot({ path: `${OUT}/03-theme-settings.png` });
  await page.goto('/?saves=all');
  await expect(page.getByTestId('saves-modal')).toBeVisible();
  await settle(page);
  await page.screenshot({ path: `${OUT}/03-theme-saves.png` });
});

async function openDetail(page: Page, name: string) {
  await page.goto('/start?mode=no_gm');
  await expect(page.getByTestId('catalog-list')).toBeVisible();
  await page.getByTestId('catalog-search').fill(name);
  await page.getByTestId('catalog-list').locator('li', { hasText: name }).first().getByTestId('catalog-choose').click();
  await expect(page.getByTestId('campaign-detail')).toBeVisible();
  await settle(page);
}

test('04 campaign card: the picture against the title, text and facts', async ({ browser }) => {
  const out: Record<string, unknown> = {};
  for (const [w, h] of [[1280, 720], [1366, 768], [1920, 1080], [900, 700], [1141, 743]] as const) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h } });
    const page = await ctx.newPage();
    await openDetail(page, 'Ведьмы');
    const boxes = await page.evaluate(() => {
      const r = (el: Element | null) => { if (!el) return null; const b = el.getBoundingClientRect(); return { x: b.x, y: b.y, w: b.width, h: b.height }; };
      const d = document.querySelector('[data-testid=campaign-detail]')!;
      return { pic: r(d.querySelector('.tb-cover, img, svg')), h3: r(d.querySelector('h3')), premise: r(d.querySelector('.tb-premise')), facts: r(d.querySelector('.tb-facts')),
        hscroll: document.querySelector('.tb-modal-body')!.scrollWidth > document.querySelector('.tb-modal-body')!.clientWidth };
    });
    const ov = (k: 'h3' | 'premise' | 'facts') => (boxes.pic && boxes[k] ? Math.round(area(boxes.pic, boxes[k]!)) : null);
    out[`${w}x${h}`] = { overlap_title: ov('h3'), overlap_text: ov('premise'), overlap_facts: ov('facts'), hscroll: boxes.hscroll, pic: boxes.pic };
    await page.locator('.tb-modal').screenshot({ path: `${OUT}/04-campaign-${w}x${h}.png` });
    await ctx.close();
  }
  put('04_campaign', out);
});

test('05 heroes: badges against the names in the hero picker', async ({ browser }) => {
  const out: Record<string, unknown> = {};
  for (const [w, h] of [[1280, 720], [1366, 768], [1920, 1080], [1107, 830]] as const) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h } });
    const page = await ctx.newPage();
    await openDetail(page, 'Ведьмы');
    await page.getByTestId('detail-prepare').click();
    await expect(page.getByTestId('lobby-step1')).toBeVisible();
    await page.getByTestId('lobby-next').click();
    await expect(page.getByTestId('lobby-step2')).toBeVisible();
    await settle(page);
    out[`${w}x${h}`] = await page.evaluate(() => {
      const cards = [...document.querySelectorAll<HTMLElement>('[data-testid$="-card"].hero-card')];
      const hits: string[] = [];
      for (const c of cards) {
        const chip = c.querySelector('.fit-chip'), name = c.querySelector('.hero-card-head strong');
        if (!chip || !name) continue;
        const a = chip.getBoundingClientRect();
        // every rendered line box of the name, not just its outer rectangle
        const range = document.createRange(); range.selectNodeContents(name);
        for (const b of range.getClientRects()) {
          const ix = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)), iy = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
          if (ix * iy > 1) { hits.push(name.textContent ?? '?'); break; }
        }
      }
      return { cards: cards.length, badge_over_name: hits };
    });
    await page.locator('.tb-modal').screenshot({ path: `${OUT}/05-heroes-${w}x${h}.png` });
    await ctx.close();
  }
  put('05_heroes', out);
});
