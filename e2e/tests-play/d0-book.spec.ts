import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { analyseFrames, publishCampaign, SHOTS, startFrameSampler, stopFrameSampler } from './helpers';

/**
 * D0 «Northern Lights with the open book» (shared/DECISIONS.md, 20 Dec 2026). Runs after a0-empty-menu (the empty
 * state) and makes real saves of the built-in campaigns through the store (start command, save-and-finish):
 * - the light page: a framed plate with the illustration the server assigned (0.3.2: an explicit scene/campaign
 *   illustration, never a map background — the built-in stories have none, so the neutral northern frame), name,
 *   short description, location, every hero with their class, date and time; the neutral frame when it does not load;
 * - 0.3.2 owner's remark 2: no painted frame of «Загрузка…», of a dark page without «Продолжить», or of another
 *   picture between the ready menu and its steps — normal speed, held answers released in any order, an error;
 * - the dark page: continue / other saves / start / workshop / settings / exit, the first command focused, arrows move;
 * - the composition scales as one: at every window size and Windows scale no command or line leaves its page or the
 *   window, nothing scrolls sideways; a narrow window stacks the pages; RU and EN.
 */
const DIR = resolve(SHOTS, '..', 'd0d2');
mkdirSync(DIR, { recursive: true });
const snap = (page: Page, name: string) => page.screenshot({ path: `${DIR}/${name}.png` });

const TEMPLATES = ['hero_template.warrior.veteran', 'hero_template.mage.cryomancer', 'hero_template.healer.field_medic'];
const NAMES = ['Ирма', 'Святослав Длинноимённый', 'Лада'];

/** How many saves the store lists now: specs earlier in the same run (campaigns-ui) leave their own. */
async function saveCount(request: APIRequestContext): Promise<number> {
  const r = await (await request.get('/api/v2/saves')).json();
  return (Array.isArray(r) ? r : r.saves).length;
}

async function save(request: APIRequestContext, campaign: string, heroes: number): Promise<string> {
  const p = await (await request.post('/api/v2/playthroughs', { data: { campaign_id: campaign, version: 1, mode: 'solo', setup: {} } })).json();
  const st = await request.post(`/api/v2/playthroughs/${p.id}/commands`, { data: {
    command_id: `book${Date.now()}${heroes}${campaign.length}`, type: 'start', expected_revision: 0,
    payload: { heroes: TEMPLATES.slice(0, heroes).map((t, i) => ({ id: `h${i + 1}`, name: NAMES[i], template_id: t })) } } });
  expect((await st.json()).status, await st.text()).toBe('committed');
  expect((await request.post(`/api/v2/playthroughs/${p.id}/save-and-finish`, { data: {} })).status()).toBe(200);
  return p.id;
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
async function settings(request: APIRequestContext, patch: (s: Record<string, any>) => void) {
  const s = await (await request.get('/api/settings')).json();
  patch(s);
  expect((await request.put('/api/settings', { data: s })).status()).toBe(200);
}

/** The saves answer as if the server had assigned `image` to the newest save (the UI side of the cover contract). */
async function withCover(page: Page, image: string) {
  await page.route('**/api/v2/saves', async (route) => {
    const r = await route.fetch();
    const list = await r.json();
    const arr = Array.isArray(list) ? list : list.saves;
    arr.sort((a: { saved_at?: string }, b: { saved_at?: string }) => (b.saved_at ?? '').localeCompare(a.saved_at ?? ''));
    if (arr[0]) arr[0].image = image;
    await route.fulfill({ response: r, json: list });
  });
}
const ART = resolve(import.meta.dirname, '../../frontend/src/app/menu/menu-empty-cover.webp');

/** The plate's box, and what it may not touch: the page's edges, the title, the text lines. */
async function plate(page: Page) {
  return page.evaluate(() => {
    const r = (el: Element) => { const b = el.getBoundingClientRect(); return { x: b.x, y: b.y, w: b.width, h: b.height }; };
    const pic = document.querySelector('[data-testid=last-save-picture]')!, pg = document.querySelector('.tb-page-light')!;
    const cs = getComputedStyle(pic);
    const hits: string[] = [];
    const a = pic.getBoundingClientRect();
    for (const el of document.querySelectorAll('.tb-page-light .tb-page-title, .tb-page-light .tb-page-text, .tb-page-light .tb-page-line')) {
      const b = el.getBoundingClientRect();
      if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 0.5 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 0.5) hits.push(el.textContent?.slice(0, 20) ?? '');
    }
    const p = pg.getBoundingClientRect();
    return { box: r(pic), page: r(pg), inside: a.left >= p.left - 0.5 && a.right <= p.right + 0.5 && a.top >= p.top - 0.5 && a.bottom <= p.bottom + 0.5,
      overlaps: hits, mask: cs.maskImage === 'none' || cs.maskImage === '' ? 'none' : cs.maskImage, shadow: cs.boxShadow };
  });
}

/** Every command's text stays inside its button, every button and line inside its page and the window. */
async function layoutProblems(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const bad: string[] = [];
    const stacked = getComputedStyle(document.querySelector('.tb-book-art')!).display === 'none';
    const inside = (r: DOMRect, o: DOMRect) => r.left >= o.left - 1 && r.right <= o.right + 1 && r.top >= o.top - 1 && r.bottom <= o.bottom + 1;
    for (const span of document.querySelectorAll<HTMLElement>('.tb-book-cmd > span')) {
      const btn = span.parentElement!.getBoundingClientRect(), pg = span.closest('.tb-page')!.getBoundingClientRect();
      if (!inside(span.getBoundingClientRect(), btn)) bad.push(`text leaves its button: ${span.textContent}`);
      if (!inside(btn, pg)) bad.push(`button leaves the page: ${span.textContent}`);
      if (btn.right > innerWidth || (!stacked && btn.bottom > innerHeight)) bad.push(`button off screen: ${span.textContent}`);
    }
    for (const el of document.querySelectorAll<HTMLElement>('.tb-page-title, .tb-page-line, .tb-page-text, .tb-page-picture')) {
      if (el.scrollWidth > el.clientWidth + 1) bad.push(`scrolls sideways: ${el.textContent?.slice(0, 24)}`);
      if (!inside(el.getBoundingClientRect(), el.closest('.tb-page')!.getBoundingClientRect())) bad.push(`leaves the page: ${(el.textContent || el.className).slice(0, 24)}`);
    }
    if (document.documentElement.scrollWidth > innerWidth) bad.push('the page scrolls sideways');
    return bad;
  });
}

test('D0 book: one save — picture, name, description, location, hero and class, date; continue focused', async ({ page, request }) => {
  await save(request, 'shadow_kingdom', 1);
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto('/');
  const card = page.getByTestId('last-save');
  await expect(card).toContainText('Царство теней');
  await expect(page.getByTestId('last-save-premise')).not.toBeEmpty();            // the SHORT DESCRIPTION
  await expect(page.getByTestId('last-save-where')).toContainText('Улица Золотых шпилей');
  await expect(page.getByTestId('last-save-heroes')).toHaveText('Ирма · Воин');
  await expect(page.getByTestId('last-save-when')).toHaveText(/\d{1,2} декабря \d{4}, \d{2}:\d{2}/);
  const pic = page.getByTestId('last-save-picture');
  // 0.3.2: the built-in story assigns no illustration — the neutral northern frame, never the street map's background
  await expect(pic).toHaveAttribute('data-kind', 'neutral');
  await expect.poll(() => pic.locator('img').evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0);
  expect(await pic.locator('img').getAttribute('src')).toContain('menu-cover-north');
  await expect(page.getByTestId('continue')).toBeFocused();
  const n1 = await saveCount(request);                                             // only one save: nothing else to open
  if (n1 < 2) await expect(page.getByTestId('other-saves')).toBeDisabled();
  else await expect(page.getByTestId('other-saves')).toBeEnabled();
  // nothing of the save is painted into the background: the words are live text
  await expect(page.locator('.tb-book-art')).toHaveAttribute('alt', '');
  await snap(page, 'd0-book-one-save-1280x720');
});

test('D0 book: three heroes and several saves; arrows move between commands; other saves opens the D1 modal', async ({ page, request }) => {
  await save(request, 'witches', 3);
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/');
  await expect(page.getByTestId('last-save')).toContainText('Ведьмы');
  await expect(page.getByTestId('last-save-heroes').locator('li')).toHaveText(['Ирма · Воин', 'Святослав Длинноимённый · Маг', 'Лада · Целитель']);
  await expect(page.getByTestId('continue')).toBeFocused();
  await page.keyboard.press('ArrowDown');
  await expect(page.getByTestId('other-saves')).toBeFocused();
  await page.keyboard.press('ArrowDown');
  await expect(page.getByTestId('menu-start')).toBeFocused();
  await page.keyboard.press('End');
  await expect(page.getByTestId('menu-exit')).toBeFocused();
  await page.keyboard.press('ArrowDown');
  await expect(page.getByTestId('continue')).toBeFocused();                        // wraps around
  await page.getByTestId('other-saves').click();
  await expect(page.getByTestId('saves-modal')).toBeVisible();
  await expect(page.locator('.tb-book-stage')).toHaveAttribute('inert', '');       // the book behind the modal is inert
  await expect(page.locator('.save-list li')).toHaveCount(await saveCount(request));
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('saves-modal')).toHaveCount(0);
});

test('D0 book: the composition scales as one at every window size and Windows scale; narrow windows stack', async ({ browser }) => {
  const sizes: [number, number, number][] = [[1280, 720, 1], [1366, 768, 1], [1920, 1080, 1], [1440, 900, 1], [1024, 768, 1],
    [1280, 720, 1.25], [1280, 720, 1.5], [1536, 864, 1.25], [844, 390, 1], [390, 844, 1], [360, 640, 1]];
  for (const [width, height, deviceScaleFactor] of sizes) {
    const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor });
    const page = await ctx.newPage();
    await page.goto('/');
    await expect(page.getByTestId('last-save')).toBeVisible();
    for (const id of ['continue', 'other-saves', 'menu-start', 'menu-workshop', 'menu-settings', 'menu-exit']) await expect(page.getByTestId(id)).toBeAttached();
    expect(await layoutProblems(page), `${width}×${height}@${deviceScaleFactor}`).toEqual([]);
    const stacked = await page.locator('.tb-book-art').evaluate((e) => getComputedStyle(e).display === 'none');
    expect(stacked, `${width}×${height}: stacked only when the picture's proportions do not fit`).toBe(width / height <= 1.25 || width <= 760 || height <= 380);
    await snap(page, `d0-book-${width}x${height}@${deviceScaleFactor}`);
    await ctx.close();
  }
});

test('D0 book: English; an assigned picture that does not load falls back to the neutral frame; reduced motion stills the glow', async ({ page, request }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await settings(request, (s) => { s.language = 'en'; });
  try {
    await page.goto('/');
    await expect(page.getByTestId('continue')).toHaveText('Continue game');
    await expect(page.getByTestId('last-save-when')).toHaveText(/\d{1,2} December \d{4}, \d{2}:\d{2}/);
    expect(await layoutProblems(page)).toEqual([]);
    await snap(page, 'd0-book-en-1280x720');
  } finally {
    await settings(request, (s) => { s.language = 'ru'; });
  }
  // an assigned illustration that fails to load: the neutral frame in the same place
  await withCover(page, 'art.e2e.missing');
  await page.route('**/api/v2/media/art.e2e.missing', (r) => r.fulfill({ status: 404, body: '' }));
  await page.goto('/');
  await expect(page.getByTestId('last-save-picture')).toHaveAttribute('data-kind', 'neutral');
  await expect.poll(() => page.getByTestId('last-save-picture').locator('img').evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0);
  await page.unrouteAll();
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  for (const sel of ['.tb-aurora.a1', '.tb-aurora.a2', '.tb-firelight']) {
    expect(await page.locator(sel).evaluate((e) => getComputedStyle(e).animationName), sel).toBe('none');
  }
});

test('0.3.2 cover: two stories without cover art and a user story without art get the neutral frame; a loading map scheme is never framed; an assigned illustration shows, a failing one falls back', async ({ page, request }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const media: string[] = [];
  page.on('request', (r) => { if (r.url().includes('/api/v2/media/')) media.push(new URL(r.url()).pathname); });
  const shown: Record<string, unknown> = {};
  for (const [campaign, heroes] of [['shadow_kingdom', 1], ['witches', 3]] as const) {
    await save(request, campaign, heroes);
    await page.goto('/');
    await expect(page.getByTestId('last-save-picture')).toHaveAttribute('data-kind', 'neutral');
    shown[campaign] = await plate(page);
  }
  // the street and fair map backgrounds load fine (HTTP 200) — and still never reach the plate
  for (const id of ['sk.map.street.bg', 'sp.map.fair.n33.bg']) expect((await request.get(`/api/v2/media/${id}`)).status()).toBe(200);
  expect(media.filter((m) => /\.map\./.test(m)), 'no map background requested by the menu').toEqual([]);
  // a story of the user's own, without an illustration
  const own = await publishCampaign(request, 'coverless');
  const p = await (await request.post('/api/v2/playthroughs', { data: { campaign_id: own.id, version: 1, mode: 'solo', setup: {} } })).json();
  const st = await request.post(`/api/v2/playthroughs/${p.id}/commands`, { data: { command_id: `cv${Date.now()}`, type: 'start', expected_revision: 0,
    payload: { heroes: [{ id: 'h1', name: 'Ирма', template_id: 'hero_template.guardian.bulwark' }] } } });
  expect((await st.json()).status, await st.text()).toBe('committed');
  expect((await request.post(`/api/v2/playthroughs/${p.id}/save-and-finish`, { data: {} })).status()).toBe(200);
  await page.goto('/');
  await expect(page.getByTestId('last-save')).toContainText(own.name);
  await expect(page.getByTestId('last-save-picture')).toHaveAttribute('data-kind', 'neutral');
  shown.own = await plate(page);
  // an assigned illustration (the server's choice, here answered for the UI) shows in the very same place
  await withCover(page, 'art.e2e.cover');
  await page.route('**/api/v2/media/art.e2e.cover', (r) => r.fulfill({ path: ART, contentType: 'image/webp' }));
  await page.goto('/');
  await expect(page.getByTestId('last-save-picture')).toHaveAttribute('data-kind', 'illustration');
  await expect.poll(() => page.getByTestId('last-save-picture').locator('img').evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0);
  shown.illustration = await plate(page);
  await snap(page, 'd0-book-cover-illustration-1366x768');
  await page.unrouteAll();
  // the plate: inside the light page, over no text, no edge mask, no dark halo; the same box for every kind and save
  const boxes = Object.entries(shown) as [string, Awaited<ReturnType<typeof plate>>][];
  for (const [k, v] of boxes) {
    expect(v.inside, `${k}: inside the page`).toBe(true);
    expect(v.overlaps, `${k}: over no text`).toEqual([]);
    expect(v.mask, `${k}: no edge mask`).toBe('none');
    expect(v.shadow, `${k}: no dark halo`).not.toMatch(/rgba?\(0, 0, 0/);
  }
  const [w0, h0] = [boxes[0][1].box.w, boxes[0][1].box.h];
  for (const [k, v] of boxes) expect([Math.round(v.box.w), Math.round(v.box.h)], `${k}: the same plate`).toEqual([Math.round(w0), Math.round(h0)]);
  await snap(page, 'd0-book-cover-neutral-1366x768');
});

test('0.3.2 no reset frame: steps open and close over the same book — normal speed, held answers in any order, an error, a real change', async ({ page, request }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/');
  await expect(page.getByTestId('continue')).toBeVisible();
  await expect(page.getByTestId('main-menu')).toHaveAttribute('data-menu-state', 'ready');
  const steps = async () => {
    await page.getByTestId('menu-start').click();
    await expect(page.getByTestId('mode-campaign')).toBeVisible();
    await page.getByTestId('mode-campaign').click();
    await expect(page.getByTestId('mode-no_gm')).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(page.locator('.tb-modal')).toHaveCount(0);
    await page.getByTestId('menu-settings').click();
    await expect(page.locator('.tb-modal')).toBeVisible();
    await page.getByTestId('modal-close').click();
    await page.getByTestId('other-saves').click();
    await expect(page.getByTestId('saves-modal')).toBeVisible();
    await page.keyboard.press('Escape');
    await page.mouse.click(30, 300);                                       // the background
    await page.locator('.tb-page-light').click();                         // the light page
    await page.getByTestId('menu-start').click();
    await page.getByTestId('mode-campaign').click();
    await page.getByTestId('mode-no_gm').click();
    await expect(page.getByTestId('catalog-list')).toBeVisible();
    await page.goBack();
    await page.goBack();
    await page.goBack();
    await expect(page.locator('.tb-modal')).toHaveCount(0);
  };
  // normal speed
  await startFrameSampler(page);
  await steps();
  let r = analyseFrames(await stopFrameSampler(page));
  expect(r.bad_frames, JSON.stringify({ base: r.base, bad: r.first_bad })).toBe(0);
  expect(r.remounts, 'the book is never remounted').toBe(0);
  // slow answers: every saves/catalog answer held, released later in reverse order
  const held: (() => void)[] = [];
  await page.route(/\/api\/v2\/(saves|catalog)$/, async (route) => { await new Promise<void>((g) => held.push(g)); await route.continue(); });
  await startFrameSampler(page);
  await page.getByTestId('menu-start').click();
  await page.getByTestId('mode-campaign').click();
  await page.getByTestId('mode-no_gm').click();
  await page.waitForTimeout(400);
  await page.keyboard.press('Escape');
  await page.waitForTimeout(300);
  for (const g of held.splice(0).reverse()) { g(); await page.waitForTimeout(80); }
  await page.waitForTimeout(400);
  r = analyseFrames(await stopFrameSampler(page));
  expect(r.bad_frames, JSON.stringify({ base: r.base, bad: r.first_bad })).toBe(0);
  await page.unrouteAll({ behavior: 'wait' });
  // an error on refresh: the last good book stays (an error is never «no saves»)
  await page.route(/\/api\/v2\/(saves|catalog)$/, (route) => route.fulfill({ status: 500, json: { code: 'boom', message: 'boom' } }));
  await startFrameSampler(page);
  await page.getByTestId('menu-start').click();
  await page.getByTestId('mode-campaign').click();
  await page.getByTestId('mode-no_gm').click();
  await page.keyboard.press('Escape');
  await page.waitForTimeout(500);
  r = analyseFrames(await stopFrameSampler(page));
  expect(r.bad_frames, JSON.stringify({ base: r.base, bad: r.first_bad })).toBe(0);
  await expect(page.getByTestId('continue')).toBeVisible();
  await expect(page.getByTestId('saves-empty')).toHaveCount(0);
  await page.unrouteAll({ behavior: 'wait' });
  // a real change: a new save appears while the player is in the Workshop; back in the menu the book changes ONCE,
  // from the old consistent state to the new one, with no frame of «Загрузка…» between
  const before = await page.getByTestId('last-save').locator('.tb-page-title').textContent();
  await page.getByTestId('menu-workshop').click();
  await expect(page.getByTestId('main-menu')).toHaveCount(0);
  const next = before?.includes('Ведьмы') ? 'shadow_kingdom' : 'witches';
  await save(request, next, 1);
  await startFrameSampler(page);
  await page.goBack();
  await expect(page.getByTestId('last-save')).toContainText(next === 'witches' ? 'Ведьмы' : 'Царство теней');
  const frames = (await stopFrameSampler(page)).filter((f) => f.menu);
  expect(frames.filter((f) => f.wait), 'no «Загрузка…» frame on return').toEqual([]);
  expect(frames.filter((f) => !f.cmds.startsWith('continue,other-saves')), 'continue and other saves never vanish').toEqual([]);
  const titles = frames.map((f) => f.title).filter((t, i, a) => i === 0 || t !== a[i - 1]);
  expect(titles.length, `one change: ${titles.join(' → ')}`).toBeLessThanOrEqual(2);
});

test('0.3.2 first start: one stable loading page, then the book; a failed first load says so instead of «no saves»', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.route('**/api/v2/saves', (route) => route.fulfill({ status: 500, json: { code: 'boom', message: 'boom' } }));
  await page.goto('/');
  await expect(page.getByTestId('saves-unreadable')).toBeVisible();
  await expect(page.getByTestId('saves-empty')).toHaveCount(0);
  await expect(page.getByTestId('continue')).toHaveCount(0);
  await page.unrouteAll({ behavior: 'wait' });
});
