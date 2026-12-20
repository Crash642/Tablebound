import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { SHOTS } from './helpers';

/**
 * D0 «Northern Lights with the open book» (shared/DECISIONS.md, 20 Dec 2026). Runs after a0-empty-menu (the empty
 * state) and makes real saves of the built-in campaigns through the store (start command, save-and-finish):
 * - the light page: the picture of the scene the party stands in, name, short description, location, every hero with
 *   their class, date and time; a drawn cover when the picture does not load;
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
  await expect(pic).toHaveAttribute('data-kind', 'scene');                         // the entered scene's real picture
  await expect.poll(() => pic.locator('img').evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0);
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

test('D0 book: English; a picture that does not load falls back to the drawn cover; reduced motion stills the glow', async ({ page, request }) => {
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
  await page.route('**/api/v2/media/**', (r) => r.fulfill({ status: 404, body: '' }));
  await page.goto('/');
  await expect(page.getByTestId('last-save-picture')).toHaveAttribute('data-kind', 'drawn');
  await expect(page.getByTestId('last-save-picture').locator('svg')).toBeVisible();
  await page.unroute('**/api/v2/media/**');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  for (const sel of ['.tb-aurora.a1', '.tb-aurora.a2', '.tb-firelight']) {
    expect(await page.locator(sel).evaluate((e) => getComputedStyle(e).animationName), sel).toBe('none');
  }
});
