import { expect, test, type Page } from '@playwright/test';
import { publishCampaign, viewOf } from './helpers';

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
  // The regression below follows the original fair, pinned to version 1, now absent from new games.
  expect(cat.some((c) => c.campaign_id === 'witches')).toBe(false);
  const lb = await (await request.post(`${P}/lobbies`, { data: { campaign_id: 'witches', version: 1, mode: 'solo',
    settings: { hero_count: 1, dice_mode: 'digital', death_mode: 'permadeath', display: false, figures: 'virtual' } } })).json();
  const pid = lb.playthrough_id as string;
  expect(lb.campaign.voice.voiced).toBeGreaterThan(0);
  expect((await request.post(`${P}/${pid}/seats/h1/claim`)).status()).toBe(200);
  expect((await request.put(`${P}/${pid}/seats/h1/hero`, { data: { template_id: 'hero_template.warrior.veteran', name: 'Остап' } })).status()).toBe(200);
  expect((await request.post(`${P}/${pid}/seats/h1/ready`, { data: { ready: true } })).status()).toBe(200);
  expect((await request.post(`${P}/${pid}/start`)).status()).toBe(200);
  return pid;
}

test('§12 the catalog and the lobby offer the voice-over of «Ведьмы»', async ({ page, request }) => {
  const cat = await (await request.get('/api/v2/catalog')).json() as { campaign_id: string; name: string; voice?: { voiced: number; points: number } }[];
  const w = cat.find((c) => c.campaign_id === 'witches_spoon')!;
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

/** U20: at every new play the line before it has already been paused (one speech channel, never two voices). */
function oneVoiceAtATime(log: { src: string; ev: string }[]): boolean {
  let speaking: string | null = null;
  for (const e of log) {
    if (e.ev === 'play') {
      if (speaking && speaking !== e.src) return false;
      speaking = e.src;
    } else if (e.ev === 'pause' && speaking && e.src === speaking) speaking = null;
  }
  return true;
}

async function cmd(request: import('@playwright/test').APIRequestContext, pid: string, type: string, payload: Record<string, unknown>) {
  const { revision } = await viewOf(request, pid);
  return request.post(`${P}/${pid}/commands`, { data: { command_id: `v-${type}-${Date.now()}-${Math.random().toString(36).slice(2)}`, type, expected_revision: revision, payload } });
}

test('U10/U20 a solo game speaks the NPC line of a dialogue, one line at a time, and the next node replaces it', async ({ page, request }) => {
  test.setTimeout(120_000);
  await recordAudio(page);
  const pid = await soloWitches(request);
  await page.addInitScript(([key]) => localStorage.setItem(key, JSON.stringify({ voice: 'voice' })), [`tb.v2.table.${pid}`]);
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto(`/game?playthrough=${pid}`);
  type V = { pause: { awaiting: string[] } | null; heroes: { id: string; pos: { x: number; y: number } }[]; npcs: { id: string; pos: { x: number; y: number; scene?: string } }[];
    legal_moves_by_hero?: Record<string, [number, number][]>; legal_moves?: [number, number][]; turn: { active: string };
    world?: { dialogue?: { session: string; step: number | string; audio?: string; text?: string; options: { id: string; available?: boolean }[] } | null } };
  const v = async () => (await viewOf(request, pid)).view as V;
  // through the opening narrations, then next to the nearest NPC of the fair
  for (let i = 0; i < 8 && (await v()).pause; i++) await cmd(request, pid, 'ack', { hero: 'h1', accept: true });
  const v1 = await v();
  const me = v1.heroes[0];
  const far = (n: { pos: { x: number; y: number } }) => Math.max(Math.abs(n.pos.x - me.pos.x), Math.abs(n.pos.y - me.pos.y));
  const npc = [...v1.npcs].sort((a, b) => far(a) - far(b))[0];
  for (let i = 0; i < 40; i++) {
    const w = await v();
    if (w.pause) { await cmd(request, pid, 'ack', { hero: 'h1', accept: true }); continue; }
    const h = w.heroes[0];
    const d = (a: number, b: number) => Math.max(Math.abs(a - npc.pos.x), Math.abs(b - npc.pos.y));
    if (d(h.pos.x, h.pos.y) <= 1) break;
    const moves = (w.legal_moves_by_hero?.h1 ?? w.legal_moves ?? []).filter(([a, b]) => d(a, b) < d(h.pos.x, h.pos.y));
    if (w.turn.active === 'h1' && moves.length) {
      const best = moves.sort((p, q) => d(p[0], p[1]) - d(q[0], q[1]))[0];
      await cmd(request, pid, 'move', { hero: 'h1', x: best[0], y: best[1] });
    } else await cmd(request, pid, 'end_turn', { hero: 'h1' });
  }
  for (let i = 0; i < 6 && (await v()).pause; i++) await cmd(request, pid, 'ack', { hero: 'h1', accept: true });
  const started = await cmd(request, pid, 'dialogue_start', { hero: 'h1', npc: npc.id });
  expect((await started.json()).status, await started.text()).toBe('committed');
  const d0 = (await v()).world!.dialogue!;
  expect(d0.audio, 'every node of a shipped dialogue is voiced').toMatch(/^wt\.dlg\..+\.voice$/);
  await expect(page.getByTestId('dialogue')).toContainText(d0.text!.slice(0, 20));                  // the text stays on screen
  await expect.poll(async () => (await voiceLog(page)).filter((e) => e.ev === 'play').some((e) => e.src.includes(d0.audio!))).toBe(true);
  // an answer moves the talk on: the old line stops before the next one starts; never two at once
  const opt = d0.options.find((o) => o.available !== false)!;
  expect((await (await cmd(request, pid, 'dialogue_choose', { session: d0.session, step: Number(d0.step), option: opt.id })).json()).status).toBe('committed');
  await expect.poll(async () => (await voiceLog(page)).some((e) => e.ev === 'pause' && e.src.includes(d0.audio!))).toBe(true);
  const d1 = (await v()).world?.dialogue;
  if (d1?.audio) await expect.poll(async () => (await voiceLog(page)).filter((e) => e.ev === 'play').some((e) => e.src.includes(d1.audio!))).toBe(true);
  expect(oneVoiceAtATime(await voiceLog(page))).toBe(true);
  expect((await voiceLog(page)).filter((e) => e.ev === 'play' && e.src.includes(d0.audio!))).toHaveLength(1);   // spoken once
});

test('§8 «Эффекты»: a confirmed find sounds once after a gesture, at master × effects; muted plays nothing', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'sfx', { maxHeroes: 1 });
  const cat = await (await request.get('/api/v2/catalog')).json() as { campaign_id: string; version: number }[];
  const ver = cat.find((c) => c.campaign_id === camp.id)!.version;
  const game = async () => {
    const lb = await (await request.post(`${P}/lobbies`, { data: { campaign_id: camp.id, version: ver, mode: 'solo',
      settings: { hero_count: 1, dice_mode: 'digital', death_mode: 'permadeath', display: false, figures: 'virtual' } } })).json();
    const pid = lb.playthrough_id as string;
    await request.post(`${P}/${pid}/seats/h1/claim`);
    await request.put(`${P}/${pid}/seats/h1/hero`, { data: { template_id: 'hero_template.berserker.raging', name: 'Ирма' } });
    await request.post(`${P}/${pid}/seats/h1/ready`, { data: { ready: true } });
    expect((await request.post(`${P}/${pid}/start`)).status()).toBe(200);
    return pid;
  };
  const findPotion = async (pid: string) => {
    expect((await (await cmd(request, pid, 'move', { hero: 'h1', x: 1, y: 0 })).json()).status).toBe('committed');
    for (const action of ['open', 'search']) await cmd(request, pid, 'interact', { hero: 'h1', object: 'chest1', action });
    const r = await (await cmd(request, pid, 'take_item', { hero: 'h1', object: 'chest1' })).json();
    expect(r.status, JSON.stringify(r)).toBe('committed');
  };
  const sfx = () => page.evaluate(() => document.documentElement.dataset.lastSfx ?? '');

  const pid = await game();
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto(`/game?playthrough=${pid}`);
  await expect(page.getByTestId('board')).toBeVisible();
  expect(await sfx(), 'the history at load stays silent').toBe('');
  await page.getByTestId('board').click({ position: { x: 5, y: 5 } });           // a gesture unlocks the browser's audio
  await findPotion(pid);
  await expect.poll(sfx).toBe('item:played');

  // muted (Settings publishes the change live): the same kind of find makes no sound
  const pid2 = await game();
  await page.goto(`/game?playthrough=${pid2}`);
  await expect(page.getByTestId('board')).toBeVisible();
  await page.getByTestId('board').click({ position: { x: 5, y: 5 } });
  await page.evaluate(() => window.dispatchEvent(new CustomEvent('tb-audio-settings', { detail: { muted: true } })));
  await findPotion(pid2);
  await expect.poll(sfx).toBe('item:silent');

  // C-FTS-05: «Устройство вывода: окно проектора» — the table window plays the effect, the game window stays quiet
  const saved = await (await request.get('/api/settings')).json();
  expect((await request.put('/api/settings', { data: { ...saved, hardware: { ...saved.hardware, audio_output: 'projector_window' } } })).status()).toBe(200);
  try {
    const pid3 = await game();
    await page.goto(`/game?playthrough=${pid3}`);
    await expect(page.getByTestId('board')).toBeVisible();
    await page.getByTestId('board').click({ position: { x: 5, y: 5 } });
    const table = await page.context().newPage();
    await table.goto(`/table/${pid3}`);
    await expect(table.getByTestId('table-board')).toBeVisible();
    await table.getByTestId('table-board').click({ position: { x: 5, y: 5 } });
    await findPotion(pid3);
    await expect.poll(() => table.evaluate(() => document.documentElement.dataset.lastSfx ?? '')).toBe('item:played');
    await page.waitForTimeout(600);
    expect(await sfx(), 'the game window plays nothing').toBe('');
    await table.close();
  } finally {
    await request.put('/api/settings', { data: saved });
  }
});
