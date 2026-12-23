import { spawn } from 'node:child_process';
import { copyFileSync, mkdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { PNG } from 'playwright-core/lib/utilsBundle';
import { expect, test, type Browser, type Locator, type Page } from '@playwright/test';
import { runDir } from '../run-dir';
import { UiPlayer, type View } from '../tests-play/campaign-player';
import { start } from './play';

/**
 * 0.3.3 E3 — an author's whole road through the interface, nothing prepared through the API:
 * an item with its own picture, a conversation with a check that ends in two different ways, an event, a hero, a map
 * with its own background, a character created from the scene, a quest with a reward, a passage to the ending →
 * the cards are edited and opened again → the bindings are still there → check, publication, a game on this computer →
 * the package by both ways (the workspace and «Экспорт данных»), with and without the confirmed right to the pictures →
 * import on ANOTHER computer (its own server, an empty data folder, the product without any test content), where the
 * draft is checked, published and played twice, to either of its two endings: the way home with the check passed, the
 * long working-off with it failed.
 */
test.use({ actionTimeout: Number(process.env.E2E_ACTION_TIMEOUT) || 15_000 });   // a missing control fails with its name instead of hanging

const SHOTS = process.env.UI_EVIDENCE_DIR;
if (SHOTS) mkdirSync(SHOTS, { recursive: true });
const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: false });
};

/** A drawn picture (a yard with a path and a pond), so that a missing background is seen at once on a screenshot. */
function picture(w: number, h: number, seed: number): Buffer {
  const p = new PNG({ width: w, height: h });
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const path = Math.abs(y - h * 0.3 - Math.sin(x / 60) * 18) < 26;
      const pond = (x - w * 0.72) ** 2 / 2.2 + (y - h * 0.72) ** 2 < (h * 0.17) ** 2;
      const n = ((x * 73856093) ^ (y * 19349663) ^ seed) & 15;
      const c = pond ? [58, 96, 120] : path ? [150, 124, 86] : [74, 104, 62];
      p.data.set([c[0] + n, c[1] + n, c[2] + n, 255], (y * w + x) * 4);
    }
  }
  return PNG.sync.write(p);
}

/** Another computer: the same build with an empty data folder and none of the suites' extra campaigns. */
async function anotherComputer(port: number): Promise<{ url: string; stop: () => void }> {
  const python = process.env.TABLETOP_PYTHON ?? resolve(import.meta.dirname, '..', '..', 'backend', '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
  const app = resolve(process.cwd(), process.env.E2E_BACKEND ?? '../backend');
  const env = { ...process.env, TABLETOP_DATA_DIR: resolve(runDir('receiver')), TABLETOP_LAN_HOST: '127.0.0.1', TABLETOP_LAN_PORT: String(port + 1) };
  delete (env as Record<string, string | undefined>).TABLETOP_EXTRA_CAMPAIGNS;
  delete (env as Record<string, string | undefined>).TABLETOP_EXTRA_CORE;
  const proc = spawn(python, ['-m', 'uvicorn', 'app.main:create_app', '--factory', '--app-dir', app, '--host', '127.0.0.1', '--port', String(port)], { env, stdio: 'ignore' });
  const url = `http://127.0.0.1:${port}`;
  await expect.poll(async () => fetch(`${url}/api/health`).then((r) => r.ok, () => false), { timeout: 90_000 }).toBe(true);
  return { url, stop: () => { proc.kill(); } };
}

/** The members of a package, read from the zip's own directory. */
function files(zip: Buffer): string[] {
  const out: string[] = [];
  for (let i = zip.indexOf('PK\x01\x02', 0, 'latin1'); i >= 0; i = zip.indexOf('PK\x01\x02', i + 46, 'latin1')) out.push(zip.toString('utf8', i + 46, i + 46 + zip.readUInt16LE(i + 28)));
  return out.sort();
}

const cell = (page: Page, board: string, x: number, y: number) => page.locator(`[data-testid="${board}"] [data-x="${x}"][data-y="${y}"]`).click();
/** Chooses in a reference list the entity whose shown name starts with `name`. */
async function choose(select: Locator, name: string) {
  const option = select.locator('option', { hasText: name });
  await expect(option).toHaveCount(1);
  await select.selectOption((await option.getAttribute('value'))!);
}

type Steps = Partial<Record<'base' | 'meta' | 'props' | 'media' | 'links', () => Promise<void>>>;
/** «Новая сущность» from the choice of the type to «Сохранить»: `steps` fills the cards it has something to say on. */
async function construct(page: Page, type: string, name: string, steps: Steps) {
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
}
/** Created from «Игровой контент»: returns the id of the new card. */
async function create(page: Page, kind: string, type: string, name: string, steps: Steps): Promise<string> {
  await page.goto(`/workshop/content/new?kind=${kind}`);
  await construct(page, type, name, steps);
  await expect(page.getByTestId('edit-card')).toBeVisible();
  return decodeURIComponent(new URL(page.url()).pathname.split('/').pop()!);
}

/** The buttons are also disabled while a save is on its way: the header says when nothing is left to save. */
const saved = (page: Page) => expect(page.getByTestId('ws-save-status')).not.toContainText(/несохран/i);
async function check(page: Page) {
  await page.getByTestId('ws-tab-check').click();
  await page.getByTestId('validate').click();
  await expect(page.getByTestId('error-count')).toHaveText(/^0 /, { timeout: 25_000 });
}
async function publish(page: Page) {
  await page.getByTestId('publish').click();
  await page.getByTestId('publish-confirm-ok').click();
  await expect(page.getByTestId('published')).toBeVisible();
}

/** The story itself, by clicks: up to the miller, the check with the wanted dice, what follows from it, the exit. */
async function play(page: Page, pid: string, dice: 'ok' | 'fail', tag: string): Promise<View> {
  const player = new UiPlayer(page, page.request, pid, { board: 'field', tag, dice: () => dice });
  const run = async (cmd: Record<string, unknown> & { type: string }) => {
    const r = await player.perform(cmd, await player.settle());
    expect(r.ok, `${cmd.type}: ${r.code} ${player.uiMisses.join('; ')}`).toBe(true);
    return player.settle();
  };
  /** Turn by turn along the free cells the page offers, until the hero stands next to (or on) the cell. */
  const go = async (x: number, y: number, on = false) => {
    const steps = (cx: number, cy: number) => Math.abs(cx - x) + Math.abs(cy - y);
    for (let i = 0; i < 12; i++) {
      const v = await player.settle();
      const { x: hx, y: hy } = v.heroes[0].pos as { x: number; y: number };
      if (steps(hx, hy) <= (on ? 0 : 1)) return v;
      const cells = (v as unknown as { legal_moves?: [number, number][] }).legal_moves ?? [];
      const best = [...cells].sort((a, b) => steps(...a) - steps(...b))[0];
      if (best && steps(...best) < steps(hx, hy)) await run({ type: 'move', hero: 'h1', x: best[0], y: best[1] });
      else await run({ type: 'end_turn', hero: 'h1' });
    }
    throw new Error(`the hero did not reach ${x},${y}`);
  };
  let v = await player.settle();
  const miller = v.npcs[0];
  await go(miller.pos.x!, miller.pos.y!);
  v = await player.settle();
  let r = await player.perform({ type: 'dialogue_start', hero: 'h1', npc: miller.id }, v);
  for (let i = 0; !r.ok && i < 3; i++) {                 // the turn's action was spent on the way
    await run({ type: 'end_turn', hero: 'h1' });
    r = await player.perform({ type: 'dialogue_start', hero: 'h1', npc: miller.id }, await player.settle());
  }
  expect(r.ok, `talk: ${r.code}`).toBe(true);
  await shot(page, `${tag}-1-talk`);
  await run({ type: 'dialogue_choose', hero: 'h1', option: 'o1' });
  await shot(page, `${tag}-2-after-the-check`);
  await expect(page.getByTestId('dialogue')).toContainText(dice === 'ok' ? 'Бери, раз так.' : 'Тогда отработай.');
  if (dice === 'fail') {
    await run({ type: 'dialogue_choose', hero: 'h1', option: 'o1' });
  } else await run({ type: 'dialogue_leave', hero: 'h1' });
  v = await player.settle();
  // two passages leave from one place, each to its own ending: only the one the talk has opened lets the hero through
  const open = (v.exits as unknown as { condition_met?: boolean }[]).map((e) => e.condition_met);
  expect(open.filter(Boolean)).toHaveLength(1);
  const exit = v.exits[open.indexOf(true)];
  await go(exit.x!, exit.y!, true);
  for (let i = 0; i < 3; i++) {
    r = await player.perform({ type: 'travel', hero: 'h1', transition: exit.transition }, await player.settle());
    if (r.ok) break;
    await run({ type: 'end_turn', hero: 'h1' });
  }
  expect(r.ok, `travel: ${r.code}`).toBe(true);
  return player.settle();
}

test('E3: a campaign from an empty card to the ending on another computer', async ({ page, browser }: { page: Page; browser: Browser }, info) => {
  test.setTimeout(240_000);
  const N = Date.now() % 100000;
  const name = (s: string) => `${s} ${N}`;
  const SEAL = name('Печать мельника'), TALK = name('Разговор у мельницы'), EVENT = name('Скрип колеса'), HERO = name('Сборщик долгов'),
    MILLER = name('Мельник Остап'), QUEST = name('Вернуть печать'), YARD = name('Двор мельницы'), CAMP = name('Мельничный долг');

  // ------------------------------------------------ the cards of «Игровой контент»
  await test.step('an item with its own picture; the right to it is not confirmed yet', async () => {
    await create(page, 'item', 'item', SEAL, {
      base: async () => { await page.getByTestId('f-flavor').fill('Тяжёлый медный кругляш с колесом.'); },
      media: async () => {
        await page.getByTestId('add-media').click();
        await page.getByTestId('media-file').setInputFiles({ name: 'печать.png', mimeType: 'image/png', buffer: picture(128, 128, 7) });
        await expect(page.getByTestId('media-license')).toHaveAttribute('data-exportable', 'false');
        await shot(page, '01-item-picture-right');
      },
    });
  });
  await test.step('a conversation with a check and two different endings', async () => {
    await create(page, 'dialogue', 'dialogue', TALK, {
      meta: async () => { await page.getByTestId('opt-universal-no').click(); },
      props: async () => {
        const box = page.getByTestId('dialogue');
        await box.getByRole('button', { name: /реплика/ }).click();
        await box.getByRole('button', { name: /реплика/ }).click();
        const node = (i: number) => box.locator('> .sub-card').nth(i);
        for (const [i, id, text] of [[0, 'start', 'Печать? А кто спрашивает?'], [1, 'ok', 'Бери, раз так.'], [2, 'angry', 'Тогда отработай.']] as const) {
          await node(i).getByLabel('Код реплики').fill(id);
          await node(i).getByLabel('Говорит').fill('Мельник');
          await node(i).locator('textarea').fill(text);
        }
        await page.getByTestId('add-option-start').click();
        const ask = node(0).getByTestId('dlg-option');
        await ask.getByLabel('Текст').fill('Убедить вернуть печать');
        await ask.getByRole('button', { name: /проверка/ }).click();
        await ask.getByLabel(/^Дальше/).selectOption('ok');
        await page.getByTestId('fail-next-o1').selectOption('angry');
        const adders = ask.getByLabel('+ действие…');
        await adders.first().selectOption('give_item');
        await choose(ask.locator('.op-row').first().getByLabel('предмет'), SEAL);
        await adders.last().selectOption('set_flag');
        await ask.locator('.op-row').last().getByLabel('флаг').fill('miller_angry');
        await page.getByTestId('add-option-angry').click();
        const work = node(2).getByTestId('dlg-option');
        await work.getByLabel('Текст').fill('Отработать долг');
        await work.getByLabel('+ действие…').selectOption('give_item');
        await choose(work.locator('.op-row').first().getByLabel('предмет'), SEAL);
        await shot(page, '02-dialogue-two-outcomes');
      },
    });
  });
  await test.step('an event and a hero', async () => {
    await create(page, 'event', 'event_story', EVENT, {
      base: async () => { await page.getByTestId('f-flavor').fill('Колесо мельницы скрипнуло и встало.'); },
      meta: async () => { await page.getByTestId('opt-scope-local').click(); },
      props: async () => {
        await page.getByTestId('prop-ops-add').selectOption('set_flag');
        await page.locator('.op-row').first().getByLabel('флаг').fill('wheel_stopped');
      },
    });
  });
  const hero = await create(page, 'hero_template', 'hero_template', HERO, {
    base: async () => { await page.getByTestId('f-flavor').fill('Привык возвращать своё словом.'); },
    meta: async () => { await page.getByTestId('step-meta').getByText('Воин', { exact: true }).first().click(); },
  });

  // ------------------------------------------------ the campaign, its map with an own background, the scene
  await page.goto('/workshop/campaigns');
  await page.getByTestId('campaign-create').click();
  await page.getByTestId('campaign-name').fill(CAMP);
  await page.getByTestId('campaign-description').fill('Короткая история о долге.');
  await page.getByTestId('campaign-premise').fill('Мельник не отдаёт печать, а без неё не закрыть долг.');
  await page.getByTestId('campaign-create-save').click();
  await expect(page.getByTestId('campaign-workspace')).toBeVisible();
  const cid = decodeURIComponent(new URL(page.url()).pathname.split('/').pop()!);
  await page.getByTestId('add-map').click();
  await page.getByTestId('create-missing-map').click();
  await page.getByTestId('map-tab-details').click();
  await page.getByTestId('map-name').fill(YARD);
  await page.getByTestId('map-description').fill('Двор у воды.');
  await page.getByTestId('map-file').setInputFiles({ name: 'двор.png', mimeType: 'image/png', buffer: picture(768, 512, 3) });
  await expect(page.getByTestId('media-license')).toHaveAttribute('data-exportable', 'false');   // the background too asks for a right
  await shot(page, '03-map-background-right');
  await page.getByTestId('map-tab-layout').click();
  await page.getByTestId('tool-block').click();
  await cell(page, 'map-board', 5, 4);
  await page.getByTestId('tool-entry').click();
  await cell(page, 'map-board', 1, 1);
  await page.getByTestId('tool-exit').click();
  await cell(page, 'map-board', 6, 1);
  await shot(page, '04-map-layout');
  await page.getByTestId('map-save-return').click();
  await expect(page.getByTestId('scene-list')).toContainText(YARD);
  await page.getByTestId('campaign-save').click();
  await saved(page);

  await test.step('the character is created from the scene and placed', async () => {
    await page.getByTestId('ws-tab-points').click();
    await page.getByTestId('open-scene-map').click();
    await page.getByTestId('tool-place').click();
    await page.getByTestId('picker-create').click();
    await page.getByTestId('group-characters').click();
    if (!(await page.getByTestId('type-npc').isVisible())) await page.getByTestId('step-next').click();
    await construct(page, 'npc', MILLER, {
      meta: async () => { await page.getByTestId('opt-nrole-quest_giver').click(); },
      links: async () => {
        await page.getByTestId('add-link').click();
        await choose(page.getByTestId('link-target'), TALK);
        await expect(page.getByTestId('link-row')).toHaveCount(1);
      },
    });
    await expect(page.getByTestId('selected-object')).toContainText(MILLER);
    await cell(page, 'scene-board', 3, 1);
    await expect(page.getByTestId('object-list')).toContainText(MILLER);
    await page.getByTestId('scene-tab-events').click();
    await page.getByTestId('add-pool').first().click();
    await choose(page.getByTestId('pool').locator('select').first(), EVENT);
    await shot(page, '05-scene-event-pool');
    await page.getByTestId('scene-save').click();
    await saved(page);
    await page.getByTestId('ws-back').click();
  });
  await test.step('a quest with a reward, created from the story tab', async () => {
    await page.getByTestId('ws-tab-story').click();
    await page.getByTestId('create-missing-quest').click();
    await construct(page, 'quest', QUEST, {
      meta: async () => { await page.getByTestId('opt-activation-initial').click(); await page.getByTestId('opt-qoptional-required').click(); },
      props: async () => {
        // the kind of the goal decides what may be its target: an item cannot be «visited»
        await expect(page.getByTestId('objective-type')).toHaveValue('visit');
        await expect(page.getByTestId('objective-target')).toHaveCount(0);
        await page.getByTestId('objective-type').selectOption('collect');
        await choose(page.getByTestId('objective-target'), SEAL);
        await expect(page.getByTestId('objective-hint')).toContainText('попадает к герою');
        await page.getByTestId('add-prop').click();
        await page.getByTestId('add-prop-rewards').click();
        await choose(page.getByTestId('prop-rewards').getByLabel('предмет'), 'Малое зелье лечения');
      },
    });
    await expect(page.getByTestId('quests')).toContainText(QUEST);
  });
  await test.step('two endings, the passages to them, who may play', async () => {
    await page.getByTestId('ws-tab-scenes').click();
    await page.getByTestId('add-map').click();
    await page.getByTestId('add-map-row').filter({ hasText: YARD }).getByTestId('add-map-pick').click();
    await expect(page.getByTestId('scene-item')).toHaveCount(2);                       // the new scene is open
    await expect(page).toHaveURL(/scene=scene2/);
    await page.getByTestId('scene-name').fill('Дорога домой');
    await page.getByTestId('scene-role').selectOption('terminal');
    await page.getByTestId('scene-outcome').selectOption('victory');
    await page.getByTestId('add-map').click();
    await page.getByTestId('add-map-row').filter({ hasText: YARD }).getByTestId('add-map-pick').click();
    await expect(page.getByTestId('scene-item')).toHaveCount(3);
    await expect(page).toHaveURL(/scene=scene3/);
    await page.getByTestId('scene-name').fill('Долгая отработка');
    await page.getByTestId('scene-role').selectOption('terminal');
    await page.getByTestId('scene-outcome').selectOption('defeat');
    await page.getByTestId('scene-select').filter({ hasText: YARD }).click();
    for (const [i, to, when] of [[0, 'Дорога домой', 'Флага нет'], [1, 'Долгая отработка', 'Флаг установлен']] as const) {
      await page.getByTestId('add-transition').click();
      const way = page.getByTestId('transition').nth(i);
      await way.getByTestId('to-scene').selectOption({ label: to });
      await way.locator('summary').click();
      await way.getByRole('button', { name: /условие/i }).click();
      await way.getByLabel(when, { exact: true }).fill('miller_angry');
    }
    await page.getByTestId('transition').first().scrollIntoViewIfNeeded();
    await shot(page, '05-two-endings');
    await page.getByTestId('ws-tab-params').click();
    await page.getByTestId('party-classes').locator('select').selectOption('class.class.warrior');
    await page.getByTestId('max-heroes').fill('1');
    await page.getByTestId('campaign-save').click();
    await saved(page);
    await shot(page, '06-params');
  });

  // ------------------------------------------------ edit the cards, come back: every binding is still there
  await test.step('edited cards and description are kept, nothing comes loose', async () => {
    await page.goto('/workshop/content');
    await page.getByTestId('content-search').fill(SEAL);
    await page.getByTestId('content-search').press('Enter');
    await page.getByTestId('content-row').filter({ hasText: SEAL }).getByTestId('item-name').click();
    await page.getByTestId('f-flavor').fill('Тяжёлый медный кругляш. На ребре — зарубки по числу долгов.');
    await page.getByTestId('save').click();
    await expect(page.getByTestId('card-msg')).not.toHaveClass(/error/);
    await expect(page.getByTestId('def-version')).toContainText('2');
    await page.goto(`/workshop/campaigns/${encodeURIComponent(cid)}?tab=params`);
    await page.getByTestId('campaign-description').fill('Короткая история о долге и упрямом мельнике.');
    await page.getByTestId('campaign-save').click();
    await saved(page);
    await page.reload();
    await expect(page.getByTestId('campaign-description')).toHaveValue('Короткая история о долге и упрямом мельнике.');
    await page.getByTestId('ws-tab-links').click();
    await expect(page.getByTestId('placement')).toContainText(MILLER);
    await shot(page, '07-bindings');
    await page.getByTestId('ws-tab-story').click();
    await expect(page.getByTestId('quests')).toContainText(QUEST);
  });

  await check(page);
  await publish(page);
  await shot(page, '08-published');

  // ------------------------------------------------ the package: what stays behind is said before the download
  const card = page.getByTestId('export-card');
  await expect(card.locator('[data-code="hero_not_listed"]')).toContainText(HERO);     // here the lobby offers the hero, there it would not
  await expect(card.getByTestId('left-out-file')).toHaveCount(3);
  await card.scrollIntoViewIfNeeded();
  await shot(page, '09-export-hero-not-named');
  await page.getByTestId('ws-tab-params').click();
  await choose(page.getByTestId('party-heroes').locator('select'), HERO);
  await expect(page.getByTestId('party-heroes')).toContainText(HERO);
  await page.getByTestId('campaign-save').click();
  await saved(page);
  await check(page);
  await publish(page);
  await expect(card.getByTestId('left-out-file')).toHaveCount(2);
  await expect(card).toContainText(`фон карты «${YARD}»`);
  await expect(card).toContainText(`карточка «${SEAL}»`);
  await expect(card).toContainText('карта откроется без картинки');
  await card.scrollIntoViewIfNeeded();
  await shot(page, '10-export-without-rights');
  const bare = readFileSync(await (await Promise.all([page.waitForEvent('download'), page.getByTestId('campaign-export').click()]))[0].path());
  expect(files(bare).filter((f) => f.startsWith('media/'))).toEqual([]);               // nothing unconfirmed slips in
  // the author confirms the background as their own work right here; the item's picture stays unconfirmed on purpose
  await card.getByTestId('left-out-file').filter({ hasText: YARD }).getByTestId('media-own').click();   // the line leaves the list at once
  await expect(card.getByTestId('left-out-file')).toHaveCount(1);
  await expect(card).toContainText('свои картинки — 1');
  await shot(page, '10-export-background-confirmed-after');
  const [fromCard] = await Promise.all([page.waitForEvent('download'), page.getByTestId('campaign-export').click()]);
  const packed = await fromCard.path();
  const kept = files(readFileSync(packed));
  expect(kept.filter((f) => f.startsWith('media/'))).toHaveLength(1);

  await page.getByTestId('ws-export').click();
  const row = page.getByTestId('export-row').filter({ hasText: CAMP });
  await row.getByTestId('export-look').click();
  await expect(row.getByTestId('left-out-file')).toHaveCount(1);
  await shot(page, '11-export-sidebar');
  const [fromSidebar] = await Promise.all([page.waitForEvent('download'), row.getByTestId('export-one').click()]);
  expect(files(readFileSync(await fromSidebar.path()))).toEqual(kept);                 // both ways give the same package
  await page.getByTestId('dialog-close').click();
  if (SHOTS) copyFileSync(packed, `${SHOTS}/package.zip`);

  // ------------------------------------------------ it plays here
  const here = await start(page, CAMP, hero, 'Горпина');
  const home = await play(page, here, 'ok', '12-author');
  expect(home.outcome).toBe('victory');

  // ------------------------------------------------ another computer with an empty database
  const other = await anotherComputer(Number(process.env.E2E_RECEIVER_PORT) || Number(new URL(info.project.use.baseURL!).port) + 4);
  const ctx = await browser.newContext({ baseURL: other.url, viewport: { width: 1366, height: 768 }, locale: 'ru-RU' });
  try {
    const far = await ctx.newPage();
    await far.goto('/workshop/campaigns');
    await expect(far.getByTestId('campaign-catalog')).toBeVisible();
    await expect(far.getByTestId('campaign-tile').filter({ hasText: CAMP })).toHaveCount(0);
    await far.getByTestId('ws-import').click();
    await far.getByTestId('import-file').setInputFiles(packed);
    const left = far.getByTestId('import-left-out');
    await expect(left.getByTestId('left-out-file')).toHaveCount(1);                    // said before the import is confirmed
    await expect(left).toContainText(`карточка «${SEAL}»`);
    await expect(left).toContainText('обычный значок');
    await shot(far, '13-import-before');
    await far.getByTestId('import-commit').click();
    await expect(far.getByTestId('import-summary')).toHaveClass(/ok/);
    await far.getByTestId('dialog-close').click();
    await far.getByTestId('campaign-tile').filter({ hasText: CAMP }).getByTestId('campaign-open').click();
    await far.getByTestId('ws-tab-links').click();
    await expect(far.getByTestId('placement')).toContainText(MILLER);
    await far.getByTestId('ws-tab-story').click();
    await expect(far.getByTestId('quests')).toContainText(QUEST);
    await far.getByTestId('ws-tab-scenes').click();
    const thumb = far.getByTestId('scene-card').locator('img').first();
    await expect.poll(() => thumb.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth)).toBe(768);   // the background travelled
    await check(far);
    await publish(far);
    await shot(far, '14-other-published');
    for (const [dice, tag] of [['ok', '15-other-passed'], ['fail', '16-other-failed']] as const) {
      const pid = await start(far, CAMP, hero, dice === 'ok' ? 'Горпина' : 'Данило');
      const end = await play(far, pid, dice, tag);
      expect(end.outcome).toBe(dice === 'ok' ? 'victory' : 'defeat');
      expect((end as unknown as { me: { inventory: string[] } }).me.inventory, 'the reward of the quest').toContain('consumable.healing_potion.minor');
      await shot(far, `${tag}-3-ending`);
    }
  } finally {
    await ctx.close();
    other.stop();
  }
});
