import { expect, type APIRequestContext, type Locator, type Page } from '@playwright/test';
// PNG decoder bundled with Playwright (no extra dependency): reads back what the browser composited on screen
import { PNG } from 'playwright-core/lib/utilsBundle';
import { mkdirSync } from 'node:fs';
import { resolve } from 'node:path';

/** Evidence screenshots of the play suite (ignored): test-results/evidence/play_ui/ at the repo root. */
export const SHOTS = process.env.PLAY_EVIDENCE_DIR ?? resolve(process.cwd(), '..', 'test-results', 'evidence', 'play_ui');
mkdirSync(SHOTS, { recursive: true });

export async function shot(page: Page, name: string) {
  await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: false });
}

export const CHEST = 'world_object.container.chest';
export const CRATE = 'world_object.container.crate_nailed';
export const POTION = 'consumable.healing_potion.minor';
export const ENEMY = 'enemy.bandit.thug';

/**
 * A small original test campaign published through the real store API (no mocks):
 * a 8×6 hall, a chest with a minor healing potion next to the start, a nailed crate (forcing it is a
 * meaningful check), optionally a bandit further away for the GM tests.
 */
export async function publishCampaign(request: APIRequestContext, tag: string, opts: { enemy?: boolean; twoEnemies?: boolean; enemyRef?: string; maxHeroes?: number; deathModes?: string[]; narrative?: boolean; opening?: string; ending?: boolean; ambience?: string[] } = {}): Promise<{ id: string; name: string }> {
  const stamp = `${tag}${Date.now() % 1000000}`;
  const mapId = `play.map.${stamp}`, cid = `play.camp.${stamp}`, name = `Зал испытаний ${stamp}`;
  const map = await request.post('/api/v2/maps', { data: { map: {
    id: mapId, name: `Зал ${stamp}`, grid: { cols: 8, rows: 6, cell_px: 64 },
    blocked: ['........', '........', '........', '........', '........', '........'],
    points: [{ id: 'entry1', kind: 'entry', cell: { x: 0, y: 0 } }, { id: 'entry2', kind: 'entry', cell: { x: 0, y: 1 } }, { id: 'exit1', kind: 'exit', cell: { x: 7, y: 5 } }],
  } } });
  expect(map.status(), await map.text()).toBe(201);
  const placements: Record<string, unknown>[] = [
    { id: 'chest1', ref: CHEST, cell: { x: 2, y: 0 }, contents: [POTION], pinned: true },
    { id: 'crate1', ref: CRATE, cell: { x: 1, y: 1 }, contents: [], pinned: true },
  ];
  if (opts.enemy || opts.twoEnemies) placements.push({ id: 'thug1', ref: opts.enemyRef ?? ENEMY, cell: { x: 4, y: 1 }, pinned: true });
  if (opts.twoEnemies) placements.push({ id: 'thug2', ref: opts.enemyRef ?? ENEMY, cell: { x: 4, y: 0 }, pinned: true });
  const camp = await request.post('/api/v2/campaigns', { data: { campaign: {
    id: cid, name, premise: 'Публичная завязка испытательного зала.',
    party: { min_heroes: 1, max_heroes: opts.maxHeroes ?? 2, allowed_classes: ['class.class.berserker', 'class.class.guardian', 'class.class.envoy'],
      class_limits: { 'class.class.guardian': 1 },
      ...(opts.deathModes ? { death_modes: opts.deathModes } : {}),
      hero_templates: ['hero_template.berserker.raging', 'hero_template.guardian.bulwark', 'hero_template.envoy.skald'] },
    scenes: [{ id: 's1', map_id: mapId, map_version: 1, name: 'Зал', role: 'start', placements,
      ...(opts.ambience ? { ambience: opts.ambience } : {}),
      // D2-08: two author narrations (big events) on cells near the start
      ...(opts.narrative || opts.opening ? { narrative: [
        ...(opts.opening ? [{ id: 'open', text_id: 'open.text' }] : []),
        ...(opts.narrative ? [{ id: 'n1', area: [{ x: 0, y: 2, w: 1, h: 1 }], text_id: 'n1.text' },
          { id: 'n2', area: [{ x: 2, y: 3, w: 1, h: 1 }], text_id: 'n2.text' }] : [])] } : {}) },
      { id: 's2', map_id: mapId, map_version: 1, name: 'Выход', role: 'terminal', outcome: 'victory',
        // the ending's own narration, shown on entering the final scene
        ...(opts.ending ? { narrative: [{ id: 'end', text_id: 'end.text' }] } : {}) }],
    transitions: [{ id: 't1', from_scene: 's1', from_point: 'exit1', to_scene: 's2', to_point: 'entry1' }],
    start_scene: 's1', start_point: 'entry1',
    ...(opts.narrative || opts.opening || opts.ending ? { texts: {
      ...(opts.opening ? { 'open.text': opts.opening } : {}),
      ...(opts.narrative ? { 'n1.text': 'Под ногами скрипят старые доски.', 'n2.text': 'Из темноты тянет холодом.' } : {}),
      ...(opts.ending ? { 'end.text': 'Двери зала закрываются за вами. Испытание пройдено.' } : {}) } } : {}),
  } } });
  expect(camp.status(), await camp.text()).toBe(201);
  const pub = await request.post(`/api/v2/campaigns/${cid}/publish`);
  expect(pub.status(), await pub.text()).toBe(201);
  return { id: cid, name };
}

/** A bandit who stands a long fight and does not end it: every exchange of blows has the enemies' answers. */
export async function sturdyEnemy(request: APIRequestContext, tag: string, hp = 90, strength = 1): Promise<string> {
  const n = String(Date.now() % 1000), id = `play.enemy.${tag}${Date.now() % 1000000}`;
  const made = await request.post('/api/v2/library/definitions', { data: { definition: { id, kind: 'enemy', name: `Лесной разбойник ${n}`, family: 'bandit', role: 'minion', subtype: 'bandit',
    behaviour: { profile: 'aggressive', weights: { attack: 0.9, advance: 0.1 } },
    body: { hp, stats: { strength, dexterity: 1, endurance: 1, intellect: 0, luck: 0, perception: 2 }, abilities: [], attacks: [{ name: 'Удар дубинкой', stat: 'strength', damage: 1, range: 1, accuracy: strength > 1 ? 4 : 3, on_hit: [] }] } } } });
  expect(made.status(), await made.text()).toBe(201);
  return id;
}

/** Click the centre of grid cell (x, y) of a play board (positions from the board's own data-* attributes). */
/** The board is fitted to its box on the first ResizeObserver tick (~1 frame after mount): wait for that before reading
 *  data-z/ox/oy, or the click is computed for the 300×200 placeholder and lands on a neighbouring cell. */
async function boardFitted(board: Locator) {
  await expect(board).toHaveAttribute('data-z', /\d/);
  const geo = () => board.evaluate((b) => {
    const c = b.querySelector('canvas[role="application"]')!;
    const r = c.getBoundingClientRect();
    const fitted = Math.abs(c.width / devicePixelRatio - r.width) < 1.5 && Math.abs(c.height / devicePixelRatio - r.height) < 1.5;
    return fitted ? [b.getAttribute('data-z'), b.getAttribute('data-ox'), b.getAttribute('data-oy'), r.width, r.height].join('|') : '';
  });
  let last = '';
  await expect.poll(async () => { const now = await geo(); const same = now !== '' && now === last; last = now; return same; },
    { intervals: [150] }).toBe(true);   // the same fitted geometry twice, 150 ms apart
}

export async function clickCell(board: Locator, x: number, y: number) {
  await boardFitted(board);
  const z = Number(await board.getAttribute('data-z'));
  const ox = Number(await board.getAttribute('data-ox'));
  const oy = Number(await board.getAttribute('data-oy'));
  await board.locator('canvas[role="application"]').click({ position: { x: ox + (x + 0.5) * 48 * z, y: oy + (y + 0.5) * 48 * z } });
}

export async function tapCell(board: Locator, x: number, y: number) {
  await boardFitted(board);
  const z = Number(await board.getAttribute('data-z'));
  const ox = Number(await board.getAttribute('data-ox'));
  const oy = Number(await board.getAttribute('data-oy'));
  await board.locator('canvas[role="application"]').tap({ position: { x: ox + (x + 0.5) * 48 * z, y: oy + (y + 0.5) * 48 * z } });
}

/** The one save of every playthrough, as the book reads them. */
export async function savesOf(request: APIRequestContext): Promise<{ playthrough_id: string }[]> {
  const r = await request.get('/api/v2/saves');
  expect(r.status(), await r.text()).toBe(200);
  const body = await r.json() as { saves?: { playthrough_id: string }[] } | { playthrough_id: string }[];
  return Array.isArray(body) ? body : body.saves!;
}

/** The live view of a principal through the play API (computer = loopback, phone = bearer token). */
export async function viewOf(request: APIRequestContext, pid: string, token?: string) {
  const r = await request.get(`/api/v2/play/${pid}/view`, token ? { headers: { Authorization: `Bearer ${token}` } } : {});
  expect(r.status(), await r.text()).toBe(200);
  return (await r.json()) as { revision: number; status: string; view: Record<string, unknown> & { heroes: { id: string; pos: { x: number; y: number } }[] } };
}

/**
 * The colour a player sees at canvas point (cx, cy) in cells of a board: read from a screenshot of the canvas element,
 * not from getImageData. WebKit on Windows returns different values from getImageData of a scaled 2D canvas than it
 * paints (night task §6: the two WebKit canvas checks measured the read-back, not the picture), so the screenshot is
 * the equivalent proof in every engine.
 */
export async function shownPixel(board: Locator, cx: number, cy: number): Promise<number[]> {
  const [z, ox, oy] = await Promise.all(['data-z', 'data-ox', 'data-oy'].map(async (a) => Number(await board.getAttribute(a))));
  const canvas = board.locator('canvas[role="application"]');
  // the board's own picture: a narration card lying over the table is not part of what is measured
  const style = '[data-testid="table-event"], [data-testid="field-event"], [data-testid="board-fx"] { visibility: hidden !important; }';
  const png = PNG.sync.read(await canvas.screenshot({ animations: 'disabled', caret: 'hide', scale: 'css', style }));
  const x = Math.min(png.width - 1, Math.max(0, Math.round(ox + cx * 48 * z)));
  const y = Math.min(png.height - 1, Math.max(0, Math.round(oy + cy * 48 * z)));
  const i = (y * png.width + x) * 4;
  return [png.data[i], png.data[i + 1], png.data[i + 2]];
}

/** 0.3.0 rework U04: a hero is picked from cards (no dropdown), then named on the next step. `which` is a template id,
 * `{ index }` (the n-th ready-made hero in server order, the old <select> order) or 'custom'. */
export async function pickHero(scope: import('@playwright/test').Page, prefix: string, which: string | { index: number }): Promise<void> {
  if (typeof which === 'string') {
    await scope.getByTestId(`${prefix}-pick-${which}`).click();
  } else {
    const cards = scope.locator(`[data-testid^="${prefix}-pick-"][data-testid$="-card"]`);
    await cards.nth(which.index).locator('button.primary').click();
  }
  await scope.getByTestId(`${prefix}-name`).waitFor();
}

/** 0.3.2 D2 «one screen per task»: the personal sections open from the one «Hero» button of the bottom area; the
 * bottom then switches between them (each section is one screen over the still-mounted map). */
export async function openSection(page: Page, k: 'hero' | 'items' | 'team' | 'quests' | 'journal', tap = false) {
  const tab = page.getByTestId(`ptab-${k}`);
  if (!(await tab.isVisible())) { const b = page.getByTestId('pp-hero-btn'); if (tap) await b.tap(); else await b.click(); }
  if (tap) await tab.tap(); else await tab.click();
  await expect(page.getByTestId(`pp-screen-${k}`)).toBeVisible();
}

/**
 * 0.3.2 owner's remark 2: a requestAnimationFrame sampler started on the stable root BEFORE the first input — every
 * painted frame's menu state (book node identity, commands of the dark page, the light page's picture and title, a
 * «Загрузка…» page, a bare game loader, the open step). A final screenshot after waiting cannot see a reset frame.
 */
export async function startFrameSampler(page: Page) {
  await page.evaluate(() => {
    const w = window as unknown as { __tbFrames: unknown[]; __tbRun: boolean };
    w.__tbFrames = [];
    w.__tbRun = true;
    const ids = new WeakMap<Element, number>();
    let next = 1;
    const idOf = (el: Element | null) => { if (!el) return 0; if (!ids.has(el)) ids.set(el, next++); return ids.get(el)!; };
    const sample = () => {
      const menu = document.querySelector('[data-testid=main-menu]');
      const pic = document.querySelector<HTMLElement>('[data-testid=last-save-picture]');
      const img = pic?.querySelector('img');
      w.__tbFrames.push({
        t: Math.round(performance.now()), path: location.pathname + location.search, menu: idOf(menu),
        cmds: [...document.querySelectorAll<HTMLElement>('.tb-menu-nav [data-testid]')].map((e) => e.dataset.testid).join(','),
        wait: !!document.querySelector('.tb-page-wait'), gload: !!document.querySelector('.g-loading'),
        pic: pic ? `${pic.dataset.kind}:${img?.src ? new URL(img.src).pathname : 'drawn'}` : '',
        title: document.querySelector('.tb-page-light .tb-page-title')?.textContent ?? '',
        modal: document.querySelector('.tb-modal')?.getAttribute('data-testid') ?? '',
      });
      if (w.__tbRun) requestAnimationFrame(sample);
    };
    requestAnimationFrame(sample);
  });
}

export interface MenuFrame { t: number; path: string; menu: number; cmds: string; wait: boolean; gload: boolean; pic: string; title: string; modal: string }
export async function stopFrameSampler(page: Page): Promise<MenuFrame[]> {
  return page.evaluate(() => { const w = window as unknown as { __tbFrames: MenuFrame[]; __tbRun: boolean }; w.__tbRun = false; return w.__tbFrames; });
}

export function analyseFrames(frames: MenuFrame[]) {
  const base = frames[0];
  const bad = frames.filter((f) => f.wait || f.gload || f.cmds !== base.cmds || f.pic !== base.pic || f.title !== base.title || !f.menu);
  return { frames: frames.length, base: { cmds: base.cmds, pic: base.pic, title: base.title }, remounts: new Set(frames.map((f) => f.menu)).size - 1,
    bad_frames: bad.length, wait_frames: frames.filter((f) => f.wait).length, cmd_changes: frames.filter((f) => f.cmds !== base.cmds).length,
    pic_changes: frames.filter((f) => f.pic !== base.pic).length, first_bad: bad.slice(0, 4) };
}
