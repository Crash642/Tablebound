import { expect, test, type APIRequestContext, type BrowserContext, type Page, type PlaywrightWorkerArgs } from '@playwright/test';
import { resolve } from 'node:path';

/**
 * 0.3.3: the main menu answers — one owner of its sound (frontend/src/app/menu/menuSound.ts) and its living light. The
 * rules themselves are unit tests (frontend/tests/menu-sound.test.ts); here is what the real browser does with them:
 * greeting once per launch, one bed of fire and air, no doubled answers, settings before the first sound, a refused
 * autoplay, a real start, leaving, and light that lies exactly on the picture and never takes a click.
 * Sound is observed (every audio context and every buffer that starts), nothing is listened to.
 * Playwright's own `evaluate` (every expect on the page) counts as a gesture of the user, so the two tests of a browser
 * that refuses sound look at the page only after the real press, in the log the page itself has kept.
 */

interface Spy { cues: string[]; loops: number; contexts: string[]; live: number; log: [number, string, string][] }
async function spy(target: Page | BrowserContext) {
  await target.addInitScript(() => {
    const w = window as unknown as { __cues: string[]; __loops: number; __live: number; __ctx: AudioContext[]; __log: [number, string, string][] };
    w.__cues = []; w.__loops = 0; w.__live = 0; w.__ctx = []; w.__log = [];
    window.addEventListener('pointerdown', () => w.__log.push([performance.now(), 'press', '']), true);
    // when the browser has really drawn the picture of the book (not when it was loaded)
    new PerformanceObserver((l) => { for (const e of l.getEntries()) w.__log.push([(e as PerformanceEntry & { renderTime: number }).renderTime, 'picture', '']); }).observe({ type: 'element', buffered: true });
    const Orig = window.AudioContext;
    window.AudioContext = class extends Orig { constructor(o?: AudioContextOptions) { super(o); w.__ctx.push(this); } };
    const start = AudioBufferSourceNode.prototype.start;
    AudioBufferSourceNode.prototype.start = function (this: AudioBufferSourceNode, ...a: [number?, number?, number?]) {
      if (this.loop) w.__loops++;
      w.__live++;
      this.addEventListener('ended', () => { w.__live--; });
      return start.apply(this, a);
    };
    new MutationObserver((l) => { for (const m of l) {
      const value = (m.target as HTMLElement).getAttribute(m.attributeName!);
      if (value === null) continue;
      w.__log.push([performance.now(), m.attributeName!, value]);
      if (m.attributeName === 'data-menu-cue') w.__cues.push(value);
    } }).observe(document, { subtree: true, attributes: true, attributeFilter: ['data-menu-cue', 'data-menu-sound', 'data-intro'] });
  });
}
const heard = (page: Page): Promise<Spy> => page.evaluate(() => {
  const w = window as unknown as { __cues: string[]; __loops: number; __live: number; __ctx: AudioContext[]; __log: [number, string, string][] };
  return { cues: w.__cues, loops: w.__loops, contexts: w.__ctx.map((c) => c.state), live: w.__live, log: w.__log };
});
const sound = (page: Page) => page.getByTestId('main-menu');

// eslint-disable-next-line @typescript-eslint/no-explicit-any
async function settings(request: APIRequestContext, patch: (s: Record<string, any>) => void) {
  const s = await (await request.get('/api/settings')).json();
  patch(s);
  expect((await request.put('/api/settings', { data: s })).status()).toBe(200);
}
const audio = (request: APIRequestContext, a: Record<string, unknown>) => settings(request, (s) => { s.audio = { ...s.audio, ...a }; });
const DEFAULT = { master: 0.8, music: 0.6, ambience: 0.6, sfx: 0.8, muted: false };

/** One menu in a browser that allows sound at once, or refuses it until a gesture (as desktop Chrome and WebView2 do). */
async function visit(playwright: PlaywrightWorkerArgs['playwright'], baseURL: string | undefined, sound: 'allowed' | 'refused', body: (page: Page) => Promise<void>) {
  const browser = await playwright.chromium.launch({ args: [`--autoplay-policy=${sound === 'allowed' ? 'no-user-gesture-required' : 'document-user-activation-required'}`] });
  try {
    const page = await browser.newPage({ baseURL, viewport: { width: 1440, height: 900 } });
    await spy(page);
    await body(page);
  } finally { await browser.close(); }
}

/** A saved solo game; `live`: joined again without saving, so «Continue» leads straight into it. */
async function save(request: APIRequestContext, live = false): Promise<string> {
  const p = await (await request.post('/api/v2/playthroughs', { data: { campaign_id: 'shadow_kingdom', version: 1, mode: 'solo', setup: {} } })).json();
  const st = await request.post(`/api/v2/playthroughs/${p.id}/commands`, { data: { command_id: `ms${Date.now()}`, type: 'start', expected_revision: 0,
    payload: { heroes: [{ id: 'h1', name: 'Ирма', template_id: 'hero_template.warrior.veteran' }] } } });
  expect((await st.json()).status, await st.text()).toBe('committed');
  expect((await request.post(`/api/v2/playthroughs/${p.id}/save-and-finish`, { data: {} })).status()).toBe(200);
  if (live) expect((await request.post(`/api/v2/play/${p.id}/resume`, { data: {} })).status()).toBe(200);
  return p.id;
}

test.beforeEach(async ({ request, page }) => {
  await audio(request, DEFAULT);
  await page.setViewportSize({ width: 1440, height: 900 });
});
test.afterEach(async ({ request }) => { await audio(request, DEFAULT); });

/** Where a command stands, asked of another browser: the refused one may not be looked at before the press. */
async function middle(page: Page, id: string): Promise<[number, number]> {
  await page.goto('/');
  const b = (await page.getByTestId(id).boundingBox())!;
  return [b.x + b.width / 2, b.y + b.height / 2];
}

test('the browser refuses sound: prepared silently; the first gesture greets once, its press is not a second knock', async ({ page: other, playwright, baseURL }) => {
  const at = await middle(other, 'menu-settings');
  await visit(playwright, baseURL, 'refused', async (page) => {
    await page.goto('/');
    await page.waitForTimeout(1800);
    await page.mouse.click(...at);
    await expect(page.locator('.tb-modal')).toBeVisible();
    await expect.poll(async () => (await heard(page)).loops).toBe(2);                  // the fire and the air, once each
    const { log, cues, contexts } = await heard(page), press = log.find((e) => e[1] === 'press')![0];
    const before = log.filter((e) => e[0] < press).map((e) => `${e[1]}=${e[2]}`);
    expect(before).toContain('data-menu-sound=waiting');
    expect(before, 'the light does not wait for the sound').toContain('data-intro=on');
    expect(before.filter((e) => e.startsWith('data-menu-cue') || e === 'data-menu-sound=on')).toEqual([]);
    expect([cues, contexts]).toEqual([['intro'], ['running']]);
    await page.keyboard.press('Escape');
    await expect(page.locator('.tb-modal')).toHaveCount(0);
    await page.reload();                                                               // a reload is not a launch
    await page.mouse.click(30, 300);
    await expect(sound(page)).toHaveAttribute('data-menu-sound', 'on');
    await expect.poll(async () => (await heard(page)).loops).toBe(2);
    expect((await heard(page)).cues).not.toContain('intro');
  });
});

test('sound allowed: one greeting with the light; steps, a refresh of the saves and settings opened twice double nothing', async ({ playwright, baseURL }) => {
  await visit(playwright, baseURL, 'allowed', async (page) => {
    await page.goto('/');
    await expect.poll(async () => (await heard(page)).cues).toEqual(['intro']);
    await expect(sound(page)).toHaveAttribute('data-intro', 'on');                     // the light and the phrase together
    const { log } = await heard(page), at = (k: string, v: string) => log.find((e) => e[1] === k && e[2] === v)![0];
    expect(at('data-intro', 'on'), 'the greeting waits until the book is on the screen').toBeGreaterThanOrEqual(at('picture', ''));
    expect(Math.abs(at('data-intro', 'on') - at('data-menu-cue', 'intro')), 'ms between the light and the phrase').toBeLessThan(60);
    await expect(sound(page)).not.toHaveAttribute('data-intro', /.*/, { timeout: 4000 });
    for (let i = 0; i < 2; i++) {
      await page.getByTestId('menu-settings').click();
      await expect(page.locator('.tb-modal')).toBeVisible();
      await page.waitForTimeout(400);
      await page.keyboard.press('Escape');
      await expect(page.locator('.tb-modal')).toHaveCount(0);
      await page.waitForTimeout(400);
    }
    expect((await heard(page)).cues).toEqual(['intro', 'press', 'open', 'close', 'press', 'open', 'close']);
    await page.getByTestId('menu-start').click();                                      // the steps ask for the saves again
    await page.getByTestId('mode-campaign').click();
    await expect(page.getByTestId('mode-no_gm')).toBeVisible();
    await page.waitForTimeout(400);
    await page.keyboard.press('Escape');
    await page.waitForTimeout(600);
    expect(await heard(page)).toMatchObject({ loops: 2, contexts: ['running'], live: 2 });
  });
});

test('a window opened before the greeting: it never comes late', async ({ playwright, baseURL }) => {
  await visit(playwright, baseURL, 'allowed', async (page) => {
    await page.route('**/*.webp', async (r) => { await new Promise((g) => { setTimeout(g, 500); }); await r.continue(); });   // the picture is slow
    await page.goto('/', { waitUntil: 'commit' });
    await page.getByTestId('menu-settings').click();
    await expect(page.locator('.tb-modal')).toBeVisible();
    await expect.poll(async () => (await heard(page)).live).toBeGreaterThanOrEqual(2);
    await page.keyboard.press('Escape');
    await page.waitForTimeout(1500);
    expect((await heard(page)).cues).not.toContain('intro');
    await expect(sound(page)).not.toHaveAttribute('data-intro', /.*/);
  });
});

test('settings before the first sound: muted means no audio context and no sound file; the ambience has its own slider', async ({ page, request }) => {
  await audio(request, { ...DEFAULT, muted: true });
  await spy(page);
  const files: string[] = [];
  page.on('request', (r) => { if (r.url().endsWith('.ogg') && !r.url().includes('/audio/')) files.push(r.url()); });
  await page.goto('/');
  await expect(sound(page)).toHaveAttribute('data-menu-sound', 'silent');
  await page.getByTestId('menu-settings').click();
  await page.waitForTimeout(300);
  expect([(await heard(page)).contexts, files]).toEqual([[], []]);
  await page.getByTestId('settings-tab-sound').click();
  await page.getByTestId('audio-muted').uncheck();                                     // the bed, without a late greeting
  await expect(sound(page)).toHaveAttribute('data-menu-sound', 'on');
  await expect.poll(async () => (await heard(page)).live).toBe(2);
  expect((await heard(page)).cues).not.toContain('intro');
  expect(files.every((u) => new URL(u).origin === new URL(page.url()).origin)).toBe(true);
  await page.getByTestId('vol-ambience').fill('0');                                    // the fire off, the answers stay
  await expect.poll(async () => (await heard(page)).live).toBe(0);
  await page.getByTestId('vol-ambience').fill('60');
  await expect.poll(async () => (await heard(page)).live).toBe(2);
});

test('twenty quick opens, a pointer over every command, the keyboard alone: no trill, no rattle, focus where it was', async ({ page }) => {
  await spy(page);
  await page.goto('/');
  await page.mouse.click(30, 300);
  await expect(sound(page)).toHaveAttribute('data-menu-sound', 'on');
  await page.waitForTimeout(1200);
  const n0 = (await heard(page)).cues.length;
  const box = (id: string) => page.getByTestId(id).boundingBox().then((b) => b!);
  const top = await box('menu-start'), end = await box('menu-exit');
  await page.mouse.move(top.x + top.width / 2, top.y + 4);
  await page.mouse.move(end.x + end.width / 2, end.y + end.height - 4, { steps: 12 });
  await page.waitForTimeout(250);
  expect((await heard(page)).cues.slice(n0).length, 'a run over the menu').toBeLessThanOrEqual(1);
  const n2 = (await heard(page)).cues.length;
  for (let i = 0; i <= 80; i++) {                                                      // the same way back, slowly
    await page.mouse.move(end.x + end.width / 2, end.y + end.height - 4 + (top.y + 4 - end.y - end.height + 4) * i / 80);
    await page.waitForTimeout(12);
  }
  await page.waitForTimeout(250);
  expect((await heard(page)).cues.slice(n2), 'a slow way over the menu: it answers where the pointer comes to rest').toEqual(['focus']);
  await page.mouse.move(30, 300);
  await page.waitForTimeout(300);
  const n1 = (await heard(page)).cues.length, t0 = Date.now();
  await page.getByTestId('menu-settings').focus();
  for (let i = 0; i < 20; i++) {
    await page.keyboard.press('Enter');
    await expect(page.locator('.tb-modal')).toHaveCount(1);
    await page.keyboard.press('Escape');
    await expect(page.locator('.tb-modal')).toHaveCount(0);
    await expect(page.getByTestId('menu-settings')).toBeFocused();
  }
  const seconds = (Date.now() - t0) / 1000;
  await page.waitForTimeout(600);
  const h = await heard(page), quick = h.cues.slice(n1);
  expect(quick.filter((c) => c === 'open' || c === 'close').length).toBeLessThanOrEqual(Math.ceil(seconds / 0.28) + 1);
  expect(quick.filter((c) => c === 'press').length).toBeLessThanOrEqual(20);
  expect(h, 'nothing left behind').toMatchObject({ loops: 2, contexts: ['running'], live: 2 });
  await expect(page.locator('.tb-leaving')).toHaveCount(0);
});

test('a real start: the phrase of the start alone, the bed gone, everything released; a start that fails has no second fanfare', async ({ page: other, playwright, baseURL, request }) => {
  await save(request, true);
  const at = await middle(other, 'continue');
  await expect(other.getByTestId('continue')).toHaveAttribute('data-menu-launch', '');
  await visit(playwright, baseURL, 'refused', async (page) => {
    // the game does not open
    await page.route('**/api/v2/play/*/view', (r) => r.fulfill({ status: 500, json: { error: { code: 'boom', message: 'boom' } } }));
    await page.goto('/');
    await page.waitForTimeout(1500);
    await page.mouse.click(...at);                                                     // the very first gesture of the launch
    await expect(page.getByTestId('game-error')).toBeVisible();
    await expect(sound(page)).not.toHaveAttribute('data-launch', '');
    await expect.poll(async () => (await heard(page)).live).toBe(2);                   // the bed is back
    expect((await heard(page)).cues.filter((c) => c === 'intro' || c === 'start')).toEqual(['start']);
    await page.getByTestId('modal-close').click();
    await expect(page.locator('.tb-modal')).toHaveCount(0);
    await page.unrouteAll({ behavior: 'wait' });
    await page.waitForTimeout(400);
    // the game opens
    await page.getByTestId('continue').click();
    await expect(page.getByTestId('solo-screen')).toBeVisible();
    await expect(page.getByTestId('main-menu')).toHaveCount(0);
    await expect.poll(async () => (await heard(page)).contexts.every((s) => s === 'closed'), { timeout: 4000 }).toBe(true);
    expect((await heard(page)).cues.filter((c) => c === 'start')).toHaveLength(2);
    await expect(page.locator('.tb-mark, .tb-curtain')).toHaveCount(0);
  });
});

test('hidden, a second window, the Workshop: silent or released; back again there is the bed and no greeting', async ({ context, page }) => {
  await spy(context);
  await page.goto('/');
  await page.mouse.click(30, 300);
  await expect(sound(page)).toHaveAttribute('data-menu-sound', 'on');
  const second = await context.newPage();                                              // one sounding menu per browser
  await second.goto('/');
  await second.mouse.click(30, 300);
  await second.waitForTimeout(700);
  await expect(sound(second)).toHaveAttribute('data-menu-sound', 'silent');
  expect((await heard(second)).live).toBe(0);
  // emulated: the page is told that it is hidden (headless Chromium never hides a page by itself)
  const hide = (hidden: boolean) => page.evaluate((h) => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => (h ? 'hidden' : 'visible') });
    document.dispatchEvent(new Event('visibilitychange'));
  }, hidden);
  await hide(true);
  await expect(sound(page)).toHaveAttribute('data-menu-sound', 'silent');
  await expect.poll(async () => (await heard(page)).contexts).toEqual(['suspended']);
  await expect(sound(second)).toHaveAttribute('data-menu-sound', 'on');                // the other window's turn
  await second.close();
  await hide(false);
  await expect(sound(page)).toHaveAttribute('data-menu-sound', 'on');
  await page.getByTestId('menu-workshop').click();
  await expect(page.getByTestId('main-menu')).toHaveCount(0);
  await expect.poll(async () => (await heard(page)).contexts).toEqual(['closed']);
  await page.goBack();
  await expect(sound(page)).toHaveAttribute('data-menu-sound', 'on');
  await expect.poll(async () => (await heard(page)).live).toBe(2);
  expect((await heard(page)).cues.filter((c) => c === 'intro')).toHaveLength(1);
});

test('a settings window opened from a game is not the menu: it never sounds', async ({ page }) => {
  await spy(page);
  await page.goto('/settings?tab=projector');
  await page.locator('.tb-modal').click({ position: { x: 5, y: 5 } });
  await page.waitForTimeout(400);
  expect(await heard(page)).toMatchObject({ cues: [], contexts: [], live: 0 });
});

test('the light lies on the picture at every size, takes no click, rests under a window and in reduced motion', async ({ page, request }) => {
  await save(request);
  for (const [width, height] of [[1280, 720], [1366, 820], [1440, 900], [1920, 1080], [1024, 768], [1000, 900], [390, 844]] as const) {
    await page.setViewportSize({ width, height });
    await page.goto('/');
    await expect(page.getByTestId('continue')).toBeVisible();
    await expect(page.locator('.tb-glow')).toBeAttached();                             // the light comes after the picture
    const off = await page.evaluate(() => {
      const glow = document.querySelector('.tb-glow')!.getBoundingClientRect(), art = document.querySelector('.tb-book-art')!;
      let pic: { x: number; y: number; width: number; height: number } = art.getBoundingClientRect();
      if (getComputedStyle(art).display === 'none') {                                  // stacked: `cover`, position 0% 40%
        const b = document.querySelector('.tb-book-backdrop')!.getBoundingClientRect(), k = Math.max(b.width / 1671, b.height / 941);
        pic = { x: b.x, y: b.y + (b.height - 941 * k) * 0.4, width: 1671 * k, height: 941 * k };
      }
      return Math.max(Math.abs(glow.x - pic.x), Math.abs(glow.y - pic.y), Math.abs(glow.width - pic.width), Math.abs(glow.height - pic.height));
    });
    expect(off, `${width}×${height}: px between the light and the picture`).toBeLessThan(1);
    const blocked = await page.evaluate(() => [...document.querySelectorAll<HTMLElement>('.tb-menu-nav [data-testid]')].filter((el) => {
      const r = el.getBoundingClientRect();
      if (r.bottom > innerHeight) return false;
      return [0.03, 0.25, 0.5, 0.97].some((k) => document.elementFromPoint(r.x + r.width * k, r.y + r.height / 2)?.closest('[data-testid]') !== el);
    }).map((el) => el.dataset.testid));
    expect(blocked, `${width}×${height}: commands under something`).toEqual([]);
  }
  // no size and no place changes with the pointer, the focus or the press
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/');
  await expect(page.getByTestId('continue')).toBeFocused();
  await expect(page.locator('.tb-glow')).toBeAttached();
  const boxes = () => page.evaluate(() => [...document.querySelectorAll('.tb-menu-nav [data-testid], .tb-menu-nav [data-testid] > span')].map((e) => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height].map((v) => Math.round(v * 10) / 10).join(' '); }));
  const rest = await boxes();
  await page.getByTestId('menu-settings').hover();
  await page.waitForTimeout(250);
  expect(await boxes()).toEqual(rest);
  await page.mouse.down();
  expect(await boxes()).toEqual(rest);
  await page.mouse.up();
  await expect(page.locator('.tb-modal')).toBeVisible();
  const states = () => page.evaluate(() => [...document.querySelectorAll('.tb-aurora, .tb-firelight, .tb-flames, .tb-spark')].map((e) => getComputedStyle(e).animationPlayState));
  expect(new Set(await states())).toEqual(new Set(['paused']));
  await page.keyboard.press('Escape');
  await expect.poll(states).not.toContain('paused');
  // reduced motion: nothing moves, the frame of the focus and every hint stay
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  await expect(page.getByTestId('continue')).toBeFocused();
  const still = await page.evaluate(() => ({ moving: document.getAnimations().filter((a) => a.playState === 'running').length, intro: document.querySelector('.tb-menu')!.hasAttribute('data-intro'),
    outline: getComputedStyle(document.querySelector('[data-testid=continue]')!).outlineStyle }));
  expect(still).toEqual({ moving: 0, intro: false, outline: 'solid' });
});

test('the saves window: a campaign with a picture of its own keeps the small frame, its words and its button in sight', async ({ page, request }) => {
  await save(request);
  await page.route('**/api/v2/saves', async (r) => {
    const answer = await r.fetch(), list = await answer.json();
    for (const s of Array.isArray(list) ? list : list.saves) s.image = 'art.e2e.cover';
    await r.fulfill({ response: answer, json: list });
  });
  await page.route('**/api/v2/media/art.e2e.cover', (r) => r.fulfill({ path: resolve(import.meta.dirname, '../../frontend/src/app/menu/menu-empty-cover.webp'), contentType: 'image/webp' }));
  for (const [width, height] of [[1440, 900], [1024, 768], [390, 844]] as const) {
    await page.setViewportSize({ width, height });
    await page.goto('/?saves=all');
    const row = page.getByTestId('save-list').locator('li').first(), picture = row.locator('img');
    await expect.poll(() => picture.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0);
    const [card, pic, words, go] = [(await row.boundingBox())!, (await picture.boundingBox())!, (await row.locator('.grow').boundingBox())!, (await row.getByTestId('save-continue').boundingBox())!];
    expect(pic.width, `${width}×${height}: the picture`).toBeLessThanOrEqual(121);
    expect(words.width, `${width}×${height}: the words`).toBeGreaterThan(120);
    expect(go.x + go.width, `${width}×${height}: the button`).toBeLessThanOrEqual(card.x + card.width);
  }
  await page.unrouteAll({ behavior: 'wait' });
});

test('slow and failing saves: the four commands are there in every frame and never move', async ({ page, request, context, baseURL }) => {
  await save(request);
  await context.addCookies([{ name: 'tb_menu_saves', value: '1', url: baseURL! }]);     // the menu had saves the last time
  await page.addInitScript(() => {
    const w = window as unknown as { __f: Record<string, number | null>[] }, ids = ['menu-start', 'menu-workshop', 'menu-settings', 'menu-exit'];
    w.__f = [];
    const tick = () => {
      if (document.querySelector('[data-testid=main-menu]')) w.__f.push(Object.fromEntries(ids.map((id) => [id, document.querySelector(`[data-testid="${id}"]`)?.getBoundingClientRect().y ?? null])));
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
  for (const answer of ['slow', 'error'] as const) {
    await page.route('**/api/v2/saves', async (r) => {
      if (answer === 'error') return r.fulfill({ status: 500, json: { code: 'boom', message: 'boom' } });
      await new Promise((g) => { setTimeout(g, 1200); });
      return r.continue();
    });
    await page.goto('/');
    await expect(sound(page)).toHaveAttribute('data-menu-state', answer === 'slow' ? 'ready' : 'error');
    await page.waitForTimeout(300);
    const f = await page.evaluate(() => (window as unknown as { __f: Record<string, number | null>[] }).__f), last = f[f.length - 1];
    expect(f.length).toBeGreaterThan(10);
    expect(f.filter((x) => Object.values(x).some((y) => y === null)).length, `${answer}: frames without a command`).toBe(0);
    expect(f.filter((x) => Object.keys(x).some((k) => Math.abs(x[k]! - last[k]!) > 1)).length, `${answer}: frames with a moved command`).toBe(0);
    await page.unrouteAll({ behavior: 'wait' });
  }
});
