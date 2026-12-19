import { devices, expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { publishCampaign, shot, viewOf } from './helpers';

/**
 * Night task §7 — D3 GM workspace acceptance on the real server and engine: the shipped campaigns «Ведьмы» and
 * «Царство теней» are started in GM mode with the heroes on this computer; the workspace shows the event context
 * (the opening narration waits for the GM), exploration and a dialogue with a prepared NPC; a pending request
 * stays across tab changes and folding; a second answer to the same pause/dialogue step is refused by the server;
 * the public table view carries no GM data. Combat is shown on a small published campaign with a bandit (the
 * first fight of the shipped campaigns is several scenes away). Screenshots: 1280×720 and 1920×1080, normal and
 * folded.
 */

type V = Record<string, unknown> & {
  heroes: { id: string; pos: { x: number; y: number } }[];
  npcs: { id: string; name: string; pos: { x: number; y: number } }[];
  pause: { id: string; kind: string; awaiting: string[] } | null;
  turn: { active: string | null };
  legal_moves_by_hero?: Record<string, [number, number][]>;
  world?: { dialogue?: { session: string; step: string | number; options: { id: string; available?: boolean }[] } | null };
};

let seq = 0;
/** A command as the GM computer (no token) or as the hero's paired phone (token). */
async function send(request: APIRequestContext, pid: string, type: string, payload: Record<string, unknown>, token?: string) {
  const { revision } = await viewOf(request, pid);
  return request.post(`/api/v2/play/${pid}/commands`, {
    ...(token ? { headers: { Authorization: `Bearer ${token}` } } : {}),
    data: { command_id: `d3c${Date.now()}x${seq++}`, type, expected_revision: revision, payload },
  });
}

/** The server refused the command: an HTTP error, or a recorded "rejected" result (nothing applied). */
async function refused(r: Awaited<ReturnType<typeof send>>): Promise<boolean> {
  if (r.status() >= 400) return true;
  return ((await r.json()) as { status?: string }).status === 'rejected';
}

/** One hero on a paired phone (group modes choose heroes on phones), the GM on this computer. */
async function seatHero(request: APIRequestContext, pid: string, templates: { id: string }[], name: string): Promise<string> {
  expect((await request.put(`/api/v2/play/${pid}/lobby/settings`, { data: { hero_count: 1, dice_mode: 'digital', death_mode: 'permadeath', display: true, figures: 'virtual' } })).status()).toBe(200);
  const inv = await (await request.post(`/api/v2/play/${pid}/invitations`, { data: { role: 'hero' } })).json();
  const paired = await (await request.post('/api/v2/play/pair', { data: { code: inv.code, name: 'Телефон героя' } })).json();
  const auth = { headers: { Authorization: `Bearer ${paired.token}` } };
  expect((await request.post(`/api/v2/play/${pid}/seats/h1/claim`, auth)).status()).toBe(200);
  const tpl = templates.find((x) => x.id === 'hero_template.warrior.veteran') ?? templates[0];
  expect((await request.put(`/api/v2/play/${pid}/seats/h1/hero`, { ...auth, data: { template_id: tpl.id, name } })).status()).toBe(200);
  expect((await request.post(`/api/v2/play/${pid}/seats/h1/ready`, { ...auth, data: { ready: true } })).status()).toBe(200);
  const st = await request.post(`/api/v2/play/${pid}/start`);
  expect(st.status(), await st.text()).toBe(200);
  return paired.token as string;
}

async function view(request: APIRequestContext, pid: string): Promise<V> {
  return (await viewOf(request, pid)).view as V;
}

/** A GM lobby of a shipped campaign with one hero played from this computer. */
async function gmGame(request: APIRequestContext, campaignId: string): Promise<{ pid: string; token: string }> {
  const cat = await (await request.get('/api/v2/catalog')).json() as { campaign_id: string; version: number }[];
  const entry = cat.find((c) => c.campaign_id === campaignId);
  expect(entry, `${campaignId} is offered for a new game`).toBeTruthy();
  const lb = await (await request.post('/api/v2/play/lobbies', { data: { campaign_id: campaignId, version: entry!.version, mode: 'gm' } })).json();
  const pid = lb.playthrough_id as string;
  return { pid, token: await seatHero(request, pid, lb.templates, 'Ждана') };
}

/** Walk hero h1 next to a cell through ordinary move/end_turn commands (the GM enters them for the table). */
async function walkNear(request: APIRequestContext, pid: string, token: string, x: number, y: number) {
  for (let i = 0; i < 40; i++) {
    const v = (await viewOf(request, pid, token)).view as V & { legal_moves?: [number, number][] };
    if (v.pause) {
      expect((await send(request, pid, 'ack', { hero: null, accept: true })).status()).toBe(200);
      continue;
    }
    const me = v.heroes.find((h) => h.id === 'h1')!;
    const d = (a: number, b: number) => Math.max(Math.abs(a - x), Math.abs(b - y));
    if (d(me.pos.x, me.pos.y) <= 1) return;
    const moves = (v.legal_moves ?? v.legal_moves_by_hero?.h1 ?? []).filter(([a, b]) => d(a, b) < d(me.pos.x, me.pos.y));
    if (v.turn.active === 'h1' && moves.length) {
      const best = moves.sort((p, q) => d(p[0], p[1]) - d(q[0], q[1]))[0];
      expect((await send(request, pid, 'move', { hero: 'h1', x: best[0], y: best[1] }, token)).status()).toBe(200);
    } else {
      expect((await send(request, pid, 'end_turn', { hero: 'h1' }, token)).status()).toBe(200);
    }
  }
  const v = (await viewOf(request, pid, token)).view as V & { legal_moves?: [number, number][] };
  throw new Error(`the hero did not reach (${x},${y}): at ${JSON.stringify(v.heroes[0]?.pos)}, turn ${v.turn.active}, moves ${JSON.stringify(v.legal_moves)}`);
}

async function shots(page: Page, name: string) {
  for (const [w, h] of [[1280, 720], [1920, 1080]] as const) {
    await page.setViewportSize({ width: w, height: h });
    await page.waitForTimeout(200);
    await shot(page, `${name}-${w}`);
  }
  await page.setViewportSize({ width: 1280, height: 720 });
}

for (const [cid, title] of [['witches', 'Ведьмы'], ['shadow_kingdom', 'Царство теней']] as const) {
  test(`D3 on «${title}»: event → exploration → dialogue, requests survive, one answer only, clean public view`, async ({ page, request, browser }) => {
    test.setTimeout(180_000);
    const { pid, token } = await gmGame(request, cid);
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.goto(`/game?playthrough=${pid}`);
    const ws = page.getByTestId('gm-screen');
    await expect(ws).toBeVisible();

    // the opening narration waits for the GM: event context, one request
    const v0 = await view(request, pid);
    expect(v0.pause?.kind).toBe('narrative');
    await expect(ws).toHaveAttribute('data-context', 'event');
    await expect(page.getByTestId('gm-request-count')).toHaveText('1');
    await shots(page, `d3-${cid}-01-event`);

    // the request survives tab changes and folding of both panels
    await page.getByTestId('gm-right').getByRole('tab', { name: 'События' }).click();
    await page.getByTestId('gm-left').getByRole('tab', { name: 'Группа' }).click();
    await page.getByTestId('gm-fold-left').click();
    await page.getByTestId('gm-fold-right').click();
    await expect(page.getByTestId('gm-request-count')).toHaveText('1');
    await shots(page, `d3-${cid}-02-folded`);
    await page.getByTestId('gm-fold-left').click();
    await page.getByTestId('gm-fold-right').click();
    if (!(await page.getByTestId('gm-tray-requests').isVisible())) await page.getByTestId('gm-requests').click();
    await expect(page.getByTestId('gm-queue')).toBeVisible();

    // the GM answers once from the workspace; the same answer sent again is refused (no second effect)
    const pauseId = v0.pause!.id;
    const ack = page.getByTestId('pause-ack').first();
    await expect(ack).toBeVisible();
    await ack.click();
    await expect.poll(async () => (await view(request, pid)).pause?.id ?? null).not.toBe(pauseId);
    if (!(await view(request, pid)).pause) {
      expect(await refused(await send(request, pid, 'ack', { hero: null, accept: true }))).toBe(true);
    }
    for (let i = 0; i < 6 && (await view(request, pid)).pause; i++) await send(request, pid, 'ack', { hero: null, accept: true });
    await expect(ws).toHaveAttribute('data-context', 'explore');
    await expect(page.getByTestId('gm-request-count')).toHaveText('0');
    await shots(page, `d3-${cid}-03-explore`);

    // «Ведение сцены» (C-FTS-03/04): the scene's prepared triggers in words, a spent one cannot fire again; no raw ids
    const vk = await view(request, pid);
    const trigs = vk.remote?.triggers ?? [];
    await page.getByTestId('gm-right').getByRole('tab', { name: 'Сцена' }).click();
    const kit = page.getByTestId('gm-scene-kit');
    await expect(kit).toBeVisible();
    for (const tr of trigs) {
      await expect(page.getByTestId(`gm-trigger-card-${tr.id}`)).toBeVisible();
      if (tr.used && tr.once !== false) await expect(page.getByTestId(`gm-trigger-${tr.id}`)).toBeDisabled();
      expect(await kit.innerText()).not.toContain(tr.id);
    }
    for (const n of vk.npcs.filter((c) => c.pos.scene === vk.scene?.id)) await expect(page.getByTestId(`gm-npc-card-${n.id}`)).toBeVisible();
    // «Имена» on the GM map (default on), the list «В этой сцене» shows an entity on the map and opens its card
    await expect(page.getByTestId('gm-names')).toHaveAttribute('aria-pressed', 'true');
    await page.getByTestId('gm-names').click();
    await expect(page.getByTestId('gm-names')).toHaveAttribute('aria-pressed', 'false');
    await page.getByTestId('gm-names').click();
    await page.getByTestId('gm-left').getByRole('tab', { name: 'Сюжет' }).click();
    const row = page.getByTestId('gm-scene-list').locator('button').first();
    await expect(row).toBeVisible();
    await row.click();
    await expect(page.getByTestId('gm-selected')).toBeVisible();
    await shots(page, `d3-${cid}-03b-scene-kit`);
    // C-FTS-04: the GM remote phone shows the same readable trigger cards and only the upcoming events — no raw ids
    const inv = await (await request.post(`/api/v2/play/${pid}/invitations`, { data: { role: 'gm_remote' } })).json();
    const rctx = await browser.newContext({ ...devices['Pixel 5'] });
    const remote = await rctx.newPage();
    await remote.goto('/phone');
    await remote.getByTestId('phone-code').fill(inv.code);
    await remote.getByTestId('phone-pair-submit').click();
    const box = remote.getByTestId('remote-events');
    await expect(box).toBeVisible();
    for (const tr of trigs) await expect(remote.getByTestId(`remote-trigger-card-${tr.id}`)).toBeVisible();
    const shown = await box.innerText();
    for (const tr of trigs) expect(shown).not.toContain(tr.id);
    expect(shown).not.toMatch(/\b(scene_enter|area|object)\b/);                 // no raw enum values either
    const rv = (await (await request.get(`/api/v2/play/${pid}/view`)).json()).view as { remote?: { events: { id: string }[] } };
    for (const e of rv.remote?.events ?? []) expect(shown).not.toContain(e.id);
    await shot(remote, `d3-${cid}-03c-remote`);
    await rctx.close();
    await page.getByTestId('gm-right').getByRole('tab', { name: 'Действия' }).click();

    // a dialogue with the nearest prepared NPC: the GM enters the spoken choice, the engine applies it once
    const v1 = await view(request, pid);
    const me = v1.heroes.find((h) => h.id === 'h1')!;
    const far = (n: { pos: { x: number; y: number } }) => Math.max(Math.abs(n.pos.x - me.pos.x), Math.abs(n.pos.y - me.pos.y));
    const npc = [...v1.npcs].sort((a, b) => far(a) - far(b))[0];
    await walkNear(request, pid, token, npc.pos.x, npc.pos.y);
    for (let i = 0; i < 4 && (await view(request, pid)).turn.active !== 'h1'; i++) {
      const v = await view(request, pid);
      if (v.pause) await send(request, pid, 'ack', { hero: null, accept: true });
      else await send(request, pid, 'end_turn', { hero: v.turn.active }, token);
    }
    const started = await send(request, pid, 'dialogue_start', { hero: 'h1', npc: npc.id }, token);
    expect(started.status(), await started.text()).toBe(200);
    await expect(ws).toHaveAttribute('data-context', 'dialogue');
    await expect(page.getByTestId('dialogue')).toBeVisible();
    await shots(page, `d3-${cid}-04-dialogue`);
    const d = (await view(request, pid)).world!.dialogue!;
    const opt = d.options.find((o) => o.available !== false)!;
    await page.getByTestId(`dlg-${opt.id}`).click();
    await expect.poll(async () => {
      const w = (await view(request, pid)).world?.dialogue;
      return w ? `${w.session}:${w.step}` : 'closed';
    }).not.toBe(`${d.session}:${d.step}`);
    // the phone (or a second click) answering the same step late is refused by the server
    const late = await send(request, pid, 'dialogue_choose', { session: d.session, step: Number(d.step), option: opt.id }, token);
    expect(await refused(late)).toBe(true);

    // the GM fails an active quest from the desktop: the server records it once
    for (let i = 0; i < 4 && (await view(request, pid)).world?.dialogue; i++) {
      const w = (await view(request, pid)).world!.dialogue!;
      await send(request, pid, 'dialogue_choose', { session: w.session, step: Number(w.step), option: w.options.find((o) => o.available !== false)!.id }, token);
    }
    for (let i = 0; i < 6 && (await view(request, pid)).pause; i++) await send(request, pid, 'ack', { hero: null, accept: true });
    const q = (await view(request, pid)).quests.find((x) => (x.status ?? 'active') === 'active' && !x.secret);
    if (q) {
      await page.getByTestId('gm-left').getByRole('tab', { name: 'Сюжет' }).click();
      await page.getByTestId(`quest-fail-${q.id}`).click();
      await expect.poll(async () => (await view(request, pid)).quests.find((x) => x.id === q.id)?.status).toBe('failed');
      await expect(page.getByTestId(`quest-fail-${q.id}`)).toHaveCount(0);
    }

    // the public table view: no GM state, no requests, no private hero data
    const display = await page.context().newPage();
    const frames: string[] = [];
    display.on('websocket', (s) => s.on('framereceived', (f) => frames.push(String(f.payload))));
    await display.setViewportSize({ width: 1920, height: 1080 });
    await display.goto(`/table/${pid}`);
    await expect(display.getByTestId('table-board')).toBeVisible();
    await expect(display.getByTestId('gm-screen')).toHaveCount(0);
    const views = frames.map((f) => JSON.parse(f)).filter((m) => m.type === 'view');
    expect(views.length).toBeGreaterThan(0);
    for (const m of views) {
      expect(m.view).not.toHaveProperty('state');
      expect(m.view).not.toHaveProperty('enemy_control_requested');
      expect(m.view).not.toHaveProperty('me');
    }
    await shot(display, `d3-${cid}-05-public`);
    await display.close();
  });
}

test('D3 combat context: one enemy-side switch, a manual order outside the enemy turn is refused, the order strip', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'd3c', { enemy: true, maxHeroes: 1 });
  const lb = await (await request.post('/api/v2/play/lobbies', { data: { campaign_id: camp.id, version: 1, mode: 'gm' } })).json();
  const pid = lb.playthrough_id as string;
  await seatHero(request, pid, lb.templates, 'Гедда');
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto(`/game?playthrough=${pid}`);
  const ws = page.getByTestId('gm-screen');
  await expect(ws).toHaveAttribute('data-context', 'combat');
  await expect(page.getByTestId('gm-turns').locator('li')).toHaveCount(2);
  await page.getByTestId('gm-enemy-manual').click();
  await expect.poll(async () => {
    const v = (await viewOf(request, pid)).view;
    return v.enemy_control === 'manual' || v.enemy_control_requested === 'manual';
  }).toBe(true);
  const v = (await viewOf(request, pid)).view as { enemies: { id: string }[]; turn: { side: string } };
  if (v.turn.side === 'heroes') {
    expect(await refused(await send(request, pid, 'enemy_act', { enemy: v.enemies[0].id, action: 'end' }))).toBe(true);
  }
  await shots(page, 'd3-combat');
});
