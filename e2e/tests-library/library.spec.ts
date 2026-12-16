/**
 * Follow-up T2 / EV-04: a real library map (imported pack, pinned in a set-bound campaign) on the
 * existing /gm and /display screens in Chromium; fog and blackout on the projector canvas; the
 * blind adventure loads only the map on the table; LAN clients get no library files.
 * Evidence screenshots go to test-results (private, not committed).
 */
import { expect, test, type APIRequestContext, type Page } from '@playwright/test';

const FV = 'demo.fantasy_village';
const SS = 'demo.scifi_station';

async function cmd(request: APIRequestContext, sid: string, type: string, payload: object, extra: object = {}) {
  const r = await request.post(`/api/sessions/${sid}/commands`, {
    data: { command_id: `e2e${Date.now()}${Math.random().toString(36).slice(2, 10)}`, type, payload, ...extra },
  });
  expect(r.status()).toBe(200);
  return r.json();
}

async function setCampaign(request: APIRequestContext): Promise<string> {
  const doc = {
    format: 'tb.tableset@1', title: 'Деревня', context: 'fantasy.kingdom.village',
    maps: [`${FV}:map.square`, `${FV}:map.cellar`], entities: [`${FV}:npc.elder`],
  };
  const s = await (await request.post('/api/tablesets', { data: { doc } })).json();
  expect((await request.post(`/api/tablesets/${s.id}/publish`)).status()).toBe(200);
  const r = await request.post(`/api/tablesets/${s.id}/start`, { data: { name: 'Партия e2e', version: 1 } });
  expect(r.status()).toBe(200);
  const { id } = await r.json();
  await request.post(`/api/campaigns/${id}/activate`);
  return id;
}

/** Mean luminance over a 9×5 grid of the projector canvas (0 = fully dark). */
async function canvasLum(page: Page): Promise<number> {
  return page.evaluate(() => {
    const c = document.querySelector('[data-testid=projection-canvas]') as HTMLCanvasElement;
    const gl = c.getContext('webgl2')!;
    const out = new Uint8Array(4);
    let sum = 0, n = 0;
    for (let i = 1; i <= 9; i++) for (let j = 1; j <= 5; j++) {
      gl.readPixels(Math.floor((c.width * i) / 10), Math.floor((c.height * j) / 6), 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, out);
      sum += out[0] + out[1] + out[2]; n++;
    }
    return sum / n;
  });
}

function blobRequests(page: Page, into: Set<string>) {
  page.on('request', (r) => {
    const m = /\/api\/library\/blob\/([0-9a-f]{64})/.exec(r.url());
    if (m) into.add(m[1]);
  });
}

test('library map: set campaign on /gm and /display, fog and blackout on the projector', async ({ browser }) => {
  const gmCtx = await browser.newContext({ viewport: { width: 1500, height: 900 } });
  const dispCtx = await browser.newContext({ viewport: { width: 1280, height: 720 } });
  const sid = await setCampaign(gmCtx.request);
  const st = await (await gmCtx.request.get(`/api/sessions/${sid}/state`)).json();
  const scene = Object.values(st.scenes)[0] as { id: string; map_url: string; library_ref: string };
  expect(scene.library_ref).toBe(`${FV}:map.square`);
  expect(scene.map_url).toMatch(/^\/api\/library\/blob\/[0-9a-f]{64}$/); // opaque: no pack/asset name

  // the file itself: served on the main listener as an image
  const blob = await gmCtx.request.get(scene.map_url);
  expect(blob.status()).toBe(200);
  expect(blob.headers()['content-type']).toMatch(/^image\//);

  const gm = await gmCtx.newPage();
  const display = await dispCtx.newPage();
  const seen = new Set<string>();
  blobRequests(gm, seen);
  blobRequests(display, seen);
  const errors: string[] = [];
  for (const p of [gm, display]) p.on('pageerror', (e) => errors.push(String(e)));
  await gm.goto('/gm');
  await expect(gm.getByTestId('revision')).toBeVisible();
  await display.goto('/display');
  await expect(display.getByTestId('projection-canvas')).toBeVisible();

  await cmd(gmCtx.request, sid, 'scene.publish', { scene_id: scene.id });
  await cmd(gmCtx.request, sid, 'blackout.set', { on: false });
  // fog starts hidden: the published map is on the table but nothing is visible yet
  await display.waitForTimeout(800);
  expect(await canvasLum(display)).toBe(0);
  // GM reveals the whole map: the real library image appears on the projector
  await cmd(gmCtx.request, sid, 'fog.reset', { scene_id: scene.id, revealed: true });
  await expect.poll(() => canvasLum(display), { timeout: 10_000 }).toBeGreaterThan(40);
  await display.screenshot({ path: 'test-results/library-display-revealed.png' });
  await gm.screenshot({ path: 'test-results/library-gm.png' });
  // blackout wins over everything
  await cmd(gmCtx.request, sid, 'blackout.set', { on: true });
  await expect.poll(() => canvasLum(display), { timeout: 10_000 }).toBe(0);
  await display.screenshot({ path: 'test-results/library-display-blackout.png' });

  // another world's map cannot be put on this table (HTTP 200, semantic rejection, same revision)
  const before = (await (await gmCtx.request.get(`/api/sessions/${sid}/state`)).json()).revision;
  const r = await cmd(gmCtx.request, sid, 'scene.create', { name: 'Док', library_ref: `${SS}:map.dock` });
  expect(r.status).toBe('rejected');
  expect(r.error.code).toBe('not_in_set');
  expect(r.revision).toBe(before);

  expect([...seen]).toEqual([scene.map_url.split('/').pop()]); // only the pinned map was fetched
  expect(errors).toEqual([]);
  await gmCtx.close();
  await dispCtx.close();
});

test('blind adventure: /play, /gm and /display load only the map on the table', async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 860 } });
  const gen = await ctx.request.post('/api/generator/blind', {
    data: { doc: { context: 'fantasy.kingdom.village', seed: 11 } },
  });
  expect(gen.status()).toBe(200);
  const { campaign_id: sid, ...rest } = await gen.json();
  expect(Object.keys(rest).sort()).toEqual(['draft_id', 'public']);
  await ctx.request.post(`/api/campaigns/${sid}/activate`);
  await cmd(ctx.request, sid, 'blackout.set', { on: false });
  const gmView = await (await ctx.request.get(`/api/sessions/${sid}/state`)).json();
  expect(Object.keys(gmView.scenes)).toEqual([gmView.published_scene_id]);
  const tableSha = (gmView.scenes[gmView.published_scene_id].map_url as string).split('/').pop();

  const seen = new Set<string>();
  const wire: string[] = [];
  const pages: Page[] = [];
  for (const url of ['/play', '/gm', '/display']) {
    const p = await ctx.newPage();
    blobRequests(p, seen);
    p.on('websocket', (ws) => ws.on('framereceived', (f) => wire.push(String(f.payload))));
    await p.goto(url);
    pages.push(p);
  }
  const [play, , display] = pages;
  await expect(play.getByTestId('node-title')).toBeVisible();
  await expect(display.getByTestId('projection-canvas')).toBeVisible();
  // a direct GM command naming the next map is refused like an unknown scene (T1)
  const r = await cmd(ctx.request, sid, 'scene.publish', { scene_id: 'm2' });
  expect(r.status).toBe('rejected');
  expect(r.error.code).toBe('unknown_scene');
  await play.waitForTimeout(800);
  await play.screenshot({ path: 'test-results/blind-play.png' });
  await display.screenshot({ path: 'test-results/blind-display.png' });

  expect([...seen]).toEqual([tableSha]);
  const all = wire.join('\n');
  expect(all).not.toContain('"m2"');
  expect(all).not.toContain('"m3"');
  await ctx.close();
});

test('LAN listener never serves library files or the author surfaces', async ({ playwright, request }) => {
  expect((await request.post('/api/lan', { data: { enabled: true } })).status()).toBe(200); // loopback-bound in tests
  const lan = await playwright.request.newContext({ baseURL: 'http://127.0.0.1:8021' });
  const sha = '0'.repeat(64);
  expect((await lan.get(`/api/library/blob/${sha}`)).status()).toBeGreaterThanOrEqual(401);
  for (const path of ['/api/library/packs', '/api/authoring/scenarios', '/api/tablesets']) {
    expect((await lan.get(path)).status()).toBeGreaterThanOrEqual(401);
  }
  await lan.dispose();
  await request.post('/api/lan', { data: { enabled: false } });
});
