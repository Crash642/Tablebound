import { expect, test, type Page } from '@playwright/test';
import { viewOf } from './helpers';

/**
 * Night task §12 — the narration voice-over of a shipped campaign, on the real server: the catalog and the lobby
 * say how many narrations are voiced and offer «озвучка» only then; in a game without a GM the computer plays the
 * file of exactly the open narrative point (served as audio/ogg by id), stops it when the pause is answered,
 * and plays nothing with «только текст» or a muted voice. The text stays on screen in every case.
 * `HTMLMediaElement.play/pause` are recorded (headless browsers differ in autoplay); the bytes are fetched for real.
 */

const P = '/api/v2/play';

async function recordAudio(page: Page) {
  await page.addInitScript(() => {
    const log: { src: string; ev: string }[] = [];
    (window as unknown as { __voice: typeof log }).__voice = log;
    HTMLMediaElement.prototype.play = function play(this: HTMLMediaElement) {
      log.push({ src: this.currentSrc || this.src, ev: 'play' });
      return Promise.resolve();
    };
    const pause = HTMLMediaElement.prototype.pause;
    HTMLMediaElement.prototype.pause = function p(this: HTMLMediaElement) {
      log.push({ src: this.src, ev: 'pause' });
      return pause.call(this);
    };
  });
}

const voiceLog = (page: Page) => page.evaluate(() => (window as unknown as { __voice: { src: string; ev: string }[] }).__voice);

async function soloWitches(request: import('@playwright/test').APIRequestContext) {
  const cat = await (await request.get('/api/v2/catalog')).json() as { campaign_id: string; version: number; voice?: { voiced: number; points: number } }[];
  const entry = cat.find((c) => c.campaign_id === 'witches')!;
  const lb = await (await request.post(`${P}/lobbies`, { data: { campaign_id: 'witches', version: entry.version, mode: 'solo',
    settings: { hero_count: 1, dice_mode: 'digital', death_mode: 'permadeath', display: false, figures: 'virtual' } } })).json();
  const pid = lb.playthrough_id as string;
  expect(lb.campaign.voice).toEqual(entry.voice);
  expect((await request.post(`${P}/${pid}/seats/h1/claim`)).status()).toBe(200);
  expect((await request.put(`${P}/${pid}/seats/h1/hero`, { data: { template_id: 'hero_template.warrior.veteran', name: 'Остап' } })).status()).toBe(200);
  expect((await request.post(`${P}/${pid}/seats/h1/ready`, { data: { ready: true } })).status()).toBe(200);
  expect((await request.post(`${P}/${pid}/start`)).status()).toBe(200);
  return pid;
}

test('§12 the catalog and the lobby offer the voice-over of «Ведьмы»', async ({ page, request }) => {
  const cat = await (await request.get('/api/v2/catalog')).json() as { campaign_id: string; name: string; voice?: { voiced: number; points: number } }[];
  const w = cat.find((c) => c.campaign_id === 'witches')!;
  expect(w.voice!.voiced).toBeGreaterThan(0);
  expect(w.voice!.voiced).toBeLessThanOrEqual(w.voice!.points);
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto('/');
  await page.getByTestId('menu-start').click();
  await page.getByTestId('mode-campaign').click();   // 0.3.0: a campaign first, then with/without a GM
  await page.getByTestId('mode-no_gm').click();
  await page.getByTestId('catalog-list').locator('li', { hasText: w.name }).getByTestId('catalog-choose').click();
  await expect(page.getByTestId('detail-voice')).toContainText(`${w.voice!.voiced} из ${w.voice!.points}`);
  await page.getByTestId('detail-prepare').click();
  await expect(page.getByTestId('lobby-voice-on')).toBeEnabled();
  await expect(page.getByTestId('lobby-voice-on')).toBeChecked();         // voiced campaign: on by default
  await expect(page.getByTestId('lobby-voice-note')).toContainText('текст показывается всегда');
  await page.getByTestId('lobby-voice-text').check();                    // the player may still choose text
  await expect(page.getByTestId('lobby-voice-text')).toBeChecked();
});

test('§12 a solo game plays the open narration, stops it on the answer; text only plays nothing', async ({ page, request }) => {
  await recordAudio(page);
  const pid = await soloWitches(request);
  const v0 = (await viewOf(request, pid)).view as { pause: { kind: string; id: string; audio?: string; text?: string; awaiting: string[] } | null };
  expect(v0.pause?.kind, 'the fair opens with a narration').toBe('narrative');
  const aid = v0.pause!.audio!;
  expect(aid).toMatch(/^wt\..+\.voice$/);
  const media = await request.get(`/api/v2/media/${aid}`);
  expect(media.status()).toBe(200);
  expect(media.headers()['content-type']).toBe('audio/ogg');
  expect((await media.body()).subarray(0, 4).toString()).toBe('OggS');

  await page.addInitScript(([key]) => localStorage.setItem(key, JSON.stringify({ voice: 'voice' })), [`tb.v2.table.${pid}`]);
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto(`/game?playthrough=${pid}`);
  await expect(page.getByText(v0.pause!.text!.slice(0, 30)).first()).toBeVisible();      // the text is shown too
  await expect.poll(async () => (await voiceLog(page)).filter((e) => e.ev === 'play').map((e) => e.src)).toEqual([expect.stringContaining(`/api/v2/media/${aid}`)]);

  // the answer closes the pause: the line fades out and nothing else starts for the same point
  const { revision } = await viewOf(request, pid);
  const r = await request.post(`${P}/${pid}/commands`, { data: { command_id: `voice-ack-${Date.now()}`, type: 'ack', expected_revision: revision, payload: { hero: v0.pause!.awaiting[0] ?? 'h1', accept: true } } });
  expect(r.status()).toBe(200);
  expect((await r.json()).status, 'the answer is applied').toBe('committed');
  await expect.poll(async () => (await voiceLog(page)).some((e) => e.ev === 'pause' && e.src.includes(aid))).toBe(true);
  const after = (await viewOf(request, pid)).view as { pause: { audio?: string } | null };
  const plays = (await voiceLog(page)).filter((e) => e.ev === 'play');
  // a next narration may open right away (the queue); it is a different file, never the same one again
  expect(plays.filter((e) => e.src.includes(aid))).toHaveLength(1);
  if (!after.pause?.audio) expect(plays).toHaveLength(1);

  // «только текст»: the same open narration, nothing is played
  const pid2 = await soloWitches(request);
  await page.addInitScript(([key]) => localStorage.setItem(key, JSON.stringify({ voice: 'text' })), [`tb.v2.table.${pid2}`]);
  await page.goto(`/game?playthrough=${pid2}`);
  await expect(page.getByText(v0.pause!.text!.slice(0, 30)).first()).toBeVisible();
  await page.waitForTimeout(800);
  expect((await voiceLog(page)).filter((e) => e.ev === 'play')).toHaveLength(0);
});

test('§12 a muted voice stays silent even when the view comes before the sound settings', async ({ page, request }) => {
  // audit C-FTS-06: the computer's settings answer late and say «muted»; the open narration must not start at the
  // default volume in the meantime. The real settings file is not touched: the answer is rewritten in the browser.
  await recordAudio(page);
  await page.route('**/api/settings', async (route) => {
    const real = await route.fetch();
    const body = await real.json() as { audio?: Record<string, unknown> };
    await new Promise((r) => setTimeout(r, 1500));
    await route.fulfill({ response: real, json: { ...body, audio: { ...(body.audio ?? {}), muted: true } } });
  });
  const pid = await soloWitches(request);
  const v0 = (await viewOf(request, pid)).view as { pause: { kind: string; text?: string } | null };
  expect(v0.pause?.kind).toBe('narrative');
  await page.addInitScript(([key]) => localStorage.setItem(key, JSON.stringify({ voice: 'voice' })), [`tb.v2.table.${pid}`]);
  await page.setViewportSize({ width: 1280, height: 720 });
  const settingsSeen = page.waitForResponse('**/api/settings');
  await page.goto(`/game?playthrough=${pid}`);
  await expect(page.getByText(v0.pause!.text!.slice(0, 30)).first()).toBeVisible();   // the text is there
  await settingsSeen;
  await page.waitForTimeout(500);
  expect((await voiceLog(page)).filter((e) => e.ev === 'play')).toHaveLength(0);
});
