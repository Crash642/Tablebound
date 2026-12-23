import { expect, type Locator, type Page } from '@playwright/test';
import { mkdirSync, readFileSync } from 'node:fs';
import { inflateRawSync } from 'node:zlib';
import { UiPlayer, type Cmd, type View } from '../tests-play/campaign-player';

/** What an author and a player do again and again in the Workshop stories of 0.3.3, by clicks. */
const SHOTS = process.env.UI_EVIDENCE_DIR;
if (SHOTS) mkdirSync(SHOTS, { recursive: true });
export const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
};
/** The language of the interface (a setting of the computer); the page shows it after a reload. */
export async function language(page: Page, lang: 'en' | 'ru') {
  const now = await (await page.request.get('/api/settings')).json();
  expect((await page.request.put('/api/settings', { data: { ...now, language: lang } })).status()).toBe(200);
}

export const at = (page: Page, board: string, x: number, y: number) => page.locator(`[data-testid="${board}"] [data-x="${x}"][data-y="${y}"]`);
export const cell = (page: Page, board: string, x: number, y: number) => at(page, board, x, y).click();
/** Presses on the first cell and lets go on the last one. */
export async function drag(page: Page, board: string, a: [number, number], b: [number, number]) {
  await at(page, board, ...a).hover();
  await page.mouse.down();
  await at(page, board, ...b).hover();
  await page.mouse.up();
}
/** Chooses in a list the only option with this text. */
export async function choose(select: Locator, text: string) {
  const option = select.locator('option', { hasText: text });
  await expect(option).toHaveCount(1);
  await select.selectOption((await option.getAttribute('value'))!);
}
export const lastId = (page: Page) => decodeURIComponent(new URL(page.url()).pathname.split('/').pop()!);

type Steps = Partial<Record<'base' | 'meta' | 'props' | 'media' | 'links', () => Promise<void>>>;
/** «Новая сущность» from the type to «Сохранить»; returns the id of the new card. */
export async function create(page: Page, kind: string, type: string, name: string, steps: Steps = {}): Promise<string> {
  await page.goto(`/workshop/content/new?kind=${kind}`);
  await page.getByTestId(`type-${type}`).click();
  await page.getByTestId('step-next').click();
  await page.getByTestId('f-name').fill(name);
  for (let i = 0; i < 10 && !(await page.getByTestId('step-review').isVisible()); i++) {
    const count = await page.getByTestId('step-count').innerText();
    for (const s of ['base', 'meta', 'props', 'media', 'links'] as const) if (await page.getByTestId(`step-${s}`).isVisible()) await steps[s]?.();
    await page.getByTestId('step-next').click();
    await expect(page.getByTestId('step-count')).not.toHaveText(count);
  }
  await expect(page.getByTestId('review-ok')).toBeVisible();
  await page.getByTestId('save-new').click();
  await expect(page.getByTestId('edit-card')).toBeVisible();
  return lastId(page);
}

/** A map drawn by hand: `draw` paints on the board after the entry and the exit are put. */
export async function createMap(page: Page, name: string, entry: [number, number], exit: [number, number], draw: () => Promise<void> = async () => {}): Promise<string> {
  await page.goto('/workshop/maps/new');
  await page.getByTestId('map-tab-details').click();
  await page.getByTestId('map-name').fill(name);
  await page.getByTestId('map-tab-layout').click();
  await page.getByTestId('tool-entry').click();
  await cell(page, 'map-board', ...entry);
  await page.getByTestId('tool-exit').click();
  await cell(page, 'map-board', ...exit);
  await draw();
  await saveMap(page);
  return lastId(page);
}
export async function saveMap(page: Page) {
  await page.getByTestId('map-save').click();
  await expect(page.getByTestId('map-save')).toBeDisabled();
  await expect(page).not.toHaveURL(/maps\/new/);
}

/** The buttons are also disabled while a save is on its way: the header says when nothing is left to save. */
export async function save(page: Page, button = 'campaign-save') {
  await page.getByTestId(button).click();
  await expect(page.getByTestId('ws-save-status')).not.toContainText(/несохран|unsaved/i);
}

/** A campaign of one map: the scene with the passage from its exit to the ending; one warrior plays. */
export async function createCampaign(page: Page, name: string, map: string): Promise<string> {
  await page.goto('/workshop/campaigns');
  await page.getByTestId('campaign-create').click();
  await page.getByTestId('campaign-name').fill(name);
  await page.getByTestId('campaign-premise').fill('Короткая история.');
  await page.getByTestId('campaign-create-save').click();
  await expect(page.getByTestId('campaign-workspace')).toBeVisible();
  for (let i = 0; i < 2; i++) {
    await page.getByTestId('ws-tab-scenes').click();
    await page.getByTestId('add-map').click();
    await page.getByTestId('add-map-row').filter({ hasText: map }).getByTestId('add-map-pick').click();
    await expect(page.getByTestId('scene-item')).toHaveCount(i + 1);
  }
  await page.getByTestId('scene-name').fill('Дорога домой');
  await page.getByTestId('scene-role').selectOption('terminal');
  await page.getByTestId('scene-outcome').selectOption('victory');
  await page.getByTestId('scene-select').first().click();
  await page.getByTestId('add-transition').click();
  await page.getByTestId('to-scene').selectOption({ label: 'Дорога домой' });
  await page.getByTestId('ws-tab-params').click();
  await page.getByTestId('party-classes').locator('select').selectOption('class.class.warrior');
  await page.getByTestId('max-heroes').fill('1');
  await save(page);
  return lastId(page);
}

/** Puts a card of the library on a free cell of the scene that is open. */
export async function place(page: Page, name: string, x: number, y: number) {
  await page.getByTestId('tool-place').click();
  await expect(page.getByTestId('pick-object')).toBeVisible();
  if (!(await page.getByTestId('placement-picker').isVisible())) await page.getByTestId('pick-object').click();   // it opens by itself only the first time
  await page.getByTestId('picker-search').fill(name);
  await page.getByTestId('pick-row').filter({ hasText: name }).getByTestId('pick-choose').click();
  await expect(page.getByTestId('selected-object')).toContainText(name);
  await cell(page, 'scene-board', x, y);
  await expect(page.getByTestId('object-list')).toContainText(name);
}

export async function publish(page: Page) {
  await page.getByTestId('ws-tab-check').click();
  await page.getByTestId('validate').click();
  await expect(page.getByTestId('error-count')).toHaveText(/^0 /, { timeout: 25_000 });
  await page.getByTestId('publish').click();
  await page.getByTestId('publish-confirm-ok').click();
  await expect(page.getByTestId('published')).toBeVisible();
}

/** The player of one hero on this computer: commands by the page's own buttons. */
export function table(page: Page, pid: string, tag: string) {
  const player = new UiPlayer(page, page.request, pid, { board: 'field', tag });
  /** A command; when the turn has nothing left for it, the turn is ended and the command is given again. */
  const run = async (cmd: Cmd): Promise<View> => {
    let why = '';
    for (let i = 0; i < 4; i++) {
      const r = await player.perform(cmd, await player.settle());
      if (r.ok) return player.settle();
      why = `${cmd.type}: ${r.code} ${player.uiMisses.join('; ')}`;
      if (cmd.type !== 'end_turn') await player.perform({ type: 'end_turn', hero: 'h1' }, await player.settle());
    }
    throw new Error(why);
  };
  const go = async (x: number, y: number): Promise<View> => {
    for (let i = 0; i < 12; i++) {
      const v = await player.settle();
      const p = v.heroes[0].pos;
      const far = (cx: number, cy: number) => Math.abs(cx - x) + Math.abs(cy - y);
      if (p.x === x && p.y === y) return v;
      const cells = (v as unknown as { legal_moves?: [number, number][] }).legal_moves ?? [];
      const best = [...cells].sort((a, b) => far(...a) - far(...b))[0];
      if (best && far(...best) < far(p.x!, p.y!)) await run({ type: 'move', hero: 'h1', x: best[0], y: best[1] });
      else await run({ type: 'end_turn', hero: 'h1' });
    }
    throw new Error(`the hero did not reach ${x},${y}`);
  };
  return { run, go, view: () => player.settle() };
}

/** The JSON members of a package, by their path. */
export function members(zip: Buffer): Record<string, Record<string, unknown>> {
  const out: Record<string, Record<string, unknown>> = {};
  for (let i = zip.indexOf('PK\x01\x02', 0, 'latin1'); i >= 0; i = zip.indexOf('PK\x01\x02', i + 46, 'latin1')) {
    const name = zip.toString('utf8', i + 46, i + 46 + zip.readUInt16LE(i + 28));
    if (!name.endsWith('.json')) continue;
    const at0 = zip.readUInt32LE(i + 42), from = at0 + 30 + zip.readUInt16LE(at0 + 26) + zip.readUInt16LE(at0 + 28);
    const raw = zip.subarray(from, from + zip.readUInt32LE(i + 20));
    out[name] = JSON.parse((zip.readUInt16LE(i + 10) === 8 ? inflateRawSync(raw) : raw).toString('utf8')) as Record<string, unknown>;
  }
  return out;
}
/** «Экспорт» of the open campaign, by its button. */
export async function exported(page: Page): Promise<Buffer> {
  await page.getByTestId('ws-tab-check').click();
  const [file] = await Promise.all([page.waitForEvent('download'), page.getByTestId('campaign-export').click()]);
  return readFileSync(await file.path());
}
export const asFile = (buffer: Buffer, name = 'package.zip') => ({ name, mimeType: 'application/zip', buffer });
