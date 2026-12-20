import { devices, expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { clickCell, publishCampaign, shot, viewOf } from './helpers';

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

/** The rejection code of a recorded "rejected" result (null when the command was applied). */
async function rejection(r: Awaited<ReturnType<typeof send>>): Promise<string | null> {
  expect(r.status(), await r.text()).toBe(200);
  const b = (await r.json()) as { status?: string; error?: { code?: string } };
  return b.status === 'rejected' ? (b.error?.code ?? 'rejected') : null;
}

const cheb = (a: { x: number; y: number }, b: { x: number; y: number }) => Math.max(Math.abs(a.x - b.x), Math.abs(a.y - b.y));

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
  // Exercise the legacy fair and its original NPCs through the pinned version.
  const legacy = campaignId === 'witches';
  expect(cat.some(c => c.campaign_id === (legacy ? 'witches_spoon' : campaignId))).toBeTruthy();
  const entry = legacy ? { version: 1 } : cat.find(c => c.campaign_id === campaignId);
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
    // C-FTS-09: the late second answer names the pause it answers (as a phone or a double click would), whatever
    // opened next; the server refuses it and nothing changes: same revision, same open pause (or none)
    const before = await viewOf(request, pid);
    const code = await rejection(await send(request, pid, 'ack', { hero: null, accept: true, pause: pauseId }));
    expect(['stale_pause', 'not_paused']).toContain(code);
    const after = await viewOf(request, pid);
    expect(after.revision).toBe(before.revision);
    expect((after.view as V).pause?.id ?? null).toBe((before.view as V).pause?.id ?? null);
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

    // C-FTS-11: the public table view is open from here on (exploration, the dialogue, the quest change); every
    // view frame it receives is checked at the end, not only the first load
    const display = await page.context().newPage();
    const frames: string[] = [];
    display.on('websocket', (s) => s.on('framereceived', (f) => frames.push(String(f.payload))));
    await display.setViewportSize({ width: 1920, height: 1080 });
    await display.goto(`/table/${pid}`);
    await expect(display.getByTestId('table-board')).toBeVisible();
    const gmSeen: V[] = [];       // the GM's views over the same stretch: what the public must never be told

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
    gmSeen.push(await view(request, pid));
    const d = (await view(request, pid)).world!.dialogue!;
    // the open dialogue as the table sees it: a private talk is only «busy», secret options never leave the GM
    await expect.poll(() => frames.some((f) => {
      const m = JSON.parse(f);
      return m.type === 'view' && !!(m.view?.world?.dialogue || m.view?.world?.dialogue_busy);
    })).toBe(true);
    await shot(display, `d3-${cid}-04b-public-dialogue`);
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
    // F01 (audit): a quest the only ending needs can never be failed into a story without an ending — no button,
    // the reason shown, and the server refuses the command itself with nothing changed
    type GmQ = { id: string; status?: string; secret?: boolean; gm_fail?: { allowed: boolean; reason: string | null } };
    const gq = (await view(request, pid)).quests as unknown as GmQ[];
    const active = gq.filter((x) => (x.status ?? 'active') === 'active' && !x.secret);
    const required = active.filter((x) => x.gm_fail?.allowed === false && x.gm_fail.reason === 'quest_required_for_ending');
    expect(required.length, 'the campaign\'s main quest is active and protected').toBeGreaterThan(0);
    await page.getByTestId('gm-left').getByRole('tab', { name: 'Сюжет' }).click();
    for (const r of required) {
      await expect(page.getByTestId(`quest-fail-${r.id}`)).toHaveCount(0);
      await expect(page.getByTestId(`quest-fail-blocked-${r.id}`)).toBeVisible();
      const rev = (await view(request, pid)).revision;
      expect(await rejection(await send(request, pid, 'gm_quest_fail', { quest: r.id }))).toBe('quest_required_for_ending');
      const after = await view(request, pid);
      expect(after.revision).toBe(rev);
      expect((after.quests as unknown as GmQ[]).find((x) => x.id === r.id)?.status ?? 'active').toBe('active');
    }
    // a quest the server allows to fail: asked once more naming it, then recorded once
    const q = active.find((x) => x.gm_fail?.allowed === true);
    if (q) {
      await page.getByTestId(`quest-fail-${q.id}`).click();
      const qName = (await page.getByTestId(`quest-${q.id}`).locator('strong').first().textContent())!.trim();
      await expect(page.getByTestId(`quest-fail-ask-${q.id}`)).toContainText(qName);
      await page.getByTestId(`quest-fail-confirm-${q.id}`).click();
      await expect.poll(async () => (await view(request, pid)).quests.find((x) => x.id === q.id)?.status).toBe('failed');
      await expect(page.getByTestId(`quest-fail-${q.id}`)).toHaveCount(0);
    }
    test.info().annotations.push({ type: 'gm-fail', description: `protected: ${required.map((r) => r.id).join(', ')}; failed: ${q?.id ?? 'none allowed at this point'}` });

    // the public table view: no GM state or tools, no hero's private block, no hidden characters/objects, no
    // secret quests, no secret dialogue options, no GM-only log lines — in every frame and on the screen
    gmSeen.push(await view(request, pid));
    await expect(display.getByTestId('gm-screen')).toHaveCount(0);
    const views = frames.map((f) => JSON.parse(f)).filter((m) => m.type === 'view');
    expect(views.length).toBeGreaterThan(1);
    type GmV = V & { enemies: { id: string; name: string; hidden?: boolean }[]; npcs: { id: string; name: string; hidden?: boolean }[];
      objects?: { id: string; name?: string; hidden?: boolean }[]; quests: { id: string; title?: string; secret?: boolean }[];
      world?: { dialogue?: { session: string; private?: boolean; options: { id: string; secret?: boolean; text?: string }[] } | null } };
    const hiddenIds = new Set<string>(), hiddenNames = new Set<string>(), secretQuests = new Set<string>(), secretOpts = new Set<string>();
    for (const g of gmSeen as GmV[]) {
      for (const c of [...g.enemies, ...g.npcs, ...(g.objects ?? [])]) if (c.hidden) { hiddenIds.add(c.id); if (c.name) hiddenNames.add(c.name); }
      for (const q of g.quests) if (q.secret) secretQuests.add(q.id);
      for (const o of g.world?.dialogue?.options ?? []) if (o.secret) secretOpts.add(`${g.world!.dialogue!.session}:${o.id}`);
    }
    for (const m of views) {
      for (const k of ['state', 'enemy_control_requested', 'me', 'remote', 'viewer', 'legal_moves', 'legal_moves_by_hero', 'actions_by_hero', 'my_pending']) {
        expect(m.view, `public view must not carry «${k}»`).not.toHaveProperty(k);
      }
      const v = m.view as GmV & { logs?: { audience?: string }[] };
      for (const c of [...(v.enemies ?? []), ...(v.npcs ?? []), ...(v.objects ?? [])]) {
        expect(hiddenIds.has(c.id), `hidden ${c.id} on the public view`).toBe(false);
        expect(c).not.toHaveProperty('hidden');
      }
      for (const q of v.quests ?? []) expect(secretQuests.has(q.id), `secret quest ${q.id} on the public view`).toBe(false);
      const dl = v.world?.dialogue;
      if (dl) {
        expect(dl.private).not.toBe(true);
        for (const o of dl.options) {
          expect(secretOpts.has(`${dl.session}:${o.id}`), `secret option ${o.id} on the public view`).toBe(false);
          expect(o).not.toHaveProperty('secret_for');
        }
      }
      for (const l of v.logs ?? []) expect(['gm', 'private']).not.toContain(l.audience ?? 'all');
    }
    const screen = await display.locator('body').innerText();
    for (const n of hiddenNames) expect(screen).not.toContain(n);
    await shot(display, `d3-${cid}-05-public`);
    await display.close();
  });
}

test('D3 combat context: Auto/Manual switch; in its own turn the GM moves and attacks with the enemy by the buttons; refused outside it', async ({ page, request }) => {
  test.setTimeout(150_000);
  const camp = await publishCampaign(request, 'd3c', { enemy: true, maxHeroes: 1 });
  const lb = await (await request.post('/api/v2/play/lobbies', { data: { campaign_id: camp.id, version: 1, mode: 'gm' } })).json();
  const pid = lb.playthrough_id as string;
  const token = await seatHero(request, pid, lb.templates, 'Гедда');
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto(`/game?playthrough=${pid}`);
  const ws = page.getByTestId('gm-screen');
  const board = page.getByTestId('board');
  await expect(ws).toHaveAttribute('data-context', 'combat');
  await expect(page.getByTestId('gm-turns').locator('li')).toHaveCount(2);
  await page.getByTestId('gm-enemy-manual').click();
  await expect.poll(async () => {
    const v = (await viewOf(request, pid)).view;
    return v.enemy_control === 'manual' || v.enemy_control_requested === 'manual';
  }).toBe(true);

  type Pos = { x: number; y: number };
  type CV = V & { enemy_control?: string; enemies: { id: string; pos: Pos; alive: boolean; hp: number }[]; heroes: { id: string; pos: Pos; hp: number; alive: boolean }[];
    objects?: (Pos & { blocks?: boolean })[]; turn: { side: string; active: string | null }; pending?: { hero?: string } | null; outcome?: unknown };
  const taken = (v: CV, c: Pos) => [...v.heroes, ...v.enemies].some((x) => x.alive && x.pos.x === c.x && x.pos.y === c.y)
    || (v.objects ?? []).some((o) => o.x === c.x && o.y === c.y);
  const commandResult = () => page.waitForResponse((r) => r.url().endsWith('/commands') && r.request().method() === 'POST');

  let refusedOutside = false, moved = false, attacked = false, ended = false;
  for (let i = 0; i < 30 && !(refusedOutside && ended); i++) {
    const v = await view(request, pid) as CV;
    expect(v.outcome ?? null).toBeNull();
    if (v.pause) { await send(request, pid, 'ack', { hero: null, accept: true }); continue; }
    if (v.pending) { await send(request, pid, 'roll', { hero: v.pending.hero ?? 'h1' }, token); continue; }
    const h = v.heroes[0], e = v.enemies[0];
    if (v.turn.side === 'heroes') {
      if (v.enemy_control === 'manual' && !refusedOutside) {
        // an enemy order outside the enemy's turn is refused and changes nothing
        const before = (await viewOf(request, pid)).revision;
        expect(await rejection(await send(request, pid, 'enemy_act', { enemy: e.id, action: 'end' }))).toBe('not_your_turn');
        expect((await viewOf(request, pid)).revision).toBe(before);
        await expect(page.getByTestId('gm-enemy-turn')).toHaveCount(0);
        refusedOutside = true;
      }
      // the hero closes in but stops two cells away, so the enemy has to step before it can strike
      const lm = (v.legal_moves_by_hero?.h1 ?? []).map(([x, y]) => ({ x, y }));
      const best = lm.filter((c) => cheb(c, e.pos) >= 2).sort((p, q) => cheb(p, e.pos) - cheb(q, e.pos))[0];
      if (best && cheb(best, e.pos) < cheb(h.pos, e.pos) && cheb(h.pos, e.pos) > 2) {
        expect((await send(request, pid, 'move', { hero: 'h1', x: best.x, y: best.y }, token)).status()).toBe(200);
      }
      expect((await send(request, pid, 'end_turn', { hero: 'h1' }, token)).status()).toBe(200);
      continue;
    }
    if (v.enemy_control !== 'manual') { await page.waitForTimeout(300); continue; }   // the automatic turn plays out
    // the enemy's own turn under manual control, entered by the GM's buttons on the workspace
    await expect(page.getByTestId('gm-enemy-turn')).toBeVisible();
    await shots(page, 'd3-combat-manual');
    let at = e.pos;
    if (cheb(at, h.pos) > 1) {
      const steps = [-1, 0, 1].flatMap((dx) => [-1, 0, 1].map((dy) => ({ x: at.x + dx, y: at.y + dy })))
        .filter((c) => (c.x !== at.x || c.y !== at.y) && c.x >= 0 && c.y >= 0 && c.x < 8 && c.y < 6 && !taken(v, c))
        .sort((p, q) => cheb(p, h.pos) - cheb(q, h.pos));
      const step = steps[0];
      await clickCell(board, step.x, step.y);
      await expect(page.getByTestId('gm-enemy-move')).toBeEnabled();
      const res = commandResult();
      await page.getByTestId('gm-enemy-move').click();
      const body = await (await res).json() as { status: string; log?: { kind: string }[] };
      expect(body.status, JSON.stringify(body)).toBe('committed');
      expect((body.log ?? []).some((l) => l.kind === 'enemy_moved')).toBe(true);
      await expect.poll(async () => ((await view(request, pid)) as CV).enemies[0].pos).toMatchObject(step);
      at = step;
      moved = true;
    }
    if (cheb(at, h.pos) <= 1) {
      await clickCell(board, h.pos.x, h.pos.y);
      await expect(page.getByTestId('gm-enemy-attack')).toBeEnabled();
      const res = commandResult();
      await page.getByTestId('gm-enemy-attack').click();
      const body = await (await res).json() as { status: string; log?: { kind: string; data?: { attacker?: string; target?: string } }[] };
      expect(body.status, JSON.stringify(body)).toBe('committed');
      expect((body.log ?? []).some((l) => l.kind === 'attack' && l.data?.attacker === e.id && l.data?.target === h.id), JSON.stringify(body.log)).toBe(true);
      attacked = true;
    }
    // the turn ends by the button (unless the attack already closed it); still out of reach: the next enemy turn
    // steps again
    const still = await view(request, pid) as CV;
    if (still.turn.side === 'enemies' && !still.pending && !still.pause && await page.getByTestId('gm-enemy-end').isVisible()) {
      const res = commandResult();
      await page.getByTestId('gm-enemy-end').click();
      expect(((await (await res).json()) as { status: string }).status).toBe('committed');
    }
    ended = attacked;
    await expect.poll(async () => ((await view(request, pid)) as CV).turn.side).toBe('heroes');
  }
  expect({ refusedOutside, moved, attacked, ended }).toEqual({ refusedOutside: true, moved: true, attacked: true, ended: true });
  await expect.poll(async () => ((await view(request, pid)) as CV).turn.side).toBe('heroes');
  await shots(page, 'd3-combat');
});
