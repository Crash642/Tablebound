import { devices, expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { openSection, pickHero, shot } from './helpers';
import { UiPlayer, type PlayOptions, type PlayResult, type View } from './campaign-player';

/**
 * Task §11 — the two shipped campaigns, «Ведьмы» and «Царство теней», played from the main menu to their ending
 * THROUGH THE INTERFACE (see campaign-player.ts: the player-observable balance auto-player reads the player's view
 * through GET /view and names one command at a time; every command the server receives is sent by the page after a
 * click on the field / a button of the panel / a dice face).
 *
 * Controlled dice: the games use the lobby's «physical dice» option — the player puts the faces of their own dice into
 * the roll card. The test chooses the faces: the smallest honest faces that reach the target, except the checks the
 * test fails on purpose (the failure branch). The enemies' rolls stay the server's own (secret seed), so the fights
 * are real fights; heroes can be hurt and a run could be lost — it is not faked.
 *
 * Covered: «Ведьмы» with one hero (warrior), «Царство теней» with a party of two (warrior + field medic) on the PC;
 * in each: the hero cards, the current goal in the quest sheet, actions from the panel, a check failed on purpose and
 * checks passed, a fight, scene changes, save → main menu → continue, the ending card and its save. Then the other starts:
 * the GM mode (the GM at this computer, the hero on an emulated phone) — «Ведьмы» again to its
 * ending, now tapped on the phone —, and the free table (no GM, no phone) from the menu to its first actions.
 */

const VET = 'hero_template.warrior.veteran';
const MEDIC = 'hero_template.healer.field_medic';

async function lobbyFromMenu(page: Page, kind: 'no_gm' | 'gm' | 'free_table', title: string) {
  if (title === 'Ведьмы') {
    // Replay the original launch card for this legacy route only. Gameplay uses the pinned real campaign.
    const old = JSON.parse(readFileSync(new URL('../../backend/tests/fixtures/campaigns/witches/campaign.json', import.meta.url), 'utf8'));
    await page.route('**/api/v2/catalog', async route => {
      const response = await route.fetch();
      const cards = await response.json();
      expect(cards.some((c: { campaign_id: string }) => c.campaign_id === 'witches_spoon')).toBe(true);
      const card = { campaign_id: old.id, version: 1, name: old.name, kind: old.kind, premise: old.premise,
        modes: old.party.modes, players: { min: old.party.min_heroes, max: old.party.max_heroes },
        setting: old.setting, origin: old.prep, duration: old.duration, death_modes: old.party.death_modes };
      await route.fulfill({ response, json: [card, ...cards.filter((c: { campaign_id: string }) => c.campaign_id !== 'witches_spoon')] });
    });
  }
  await page.goto('/');
  await page.getByTestId('menu-start').click();
  if (kind === 'free_table') {
    await page.getByTestId('mode-free_table').click();
  } else {
    await page.getByTestId('mode-campaign').click();
    await page.getByTestId(`mode-${kind}`).click();
  }
  await page.getByTestId('catalog-list').locator('li', { hasText: title }).getByTestId('catalog-choose').click();
  await expect(page.getByTestId('campaign-detail')).toContainText(title);
  await page.getByTestId('detail-prepare').click();
  await expect(page.getByTestId('lobby-step1')).toBeVisible();
  await page.unrouteAll({ behavior: 'wait' });       // the replaced catalogue is not asked for again half an hour later
}

/** Menu → Кампания → без ведущего → the campaign → this computer → heroes picked from their cards → start. */
async function startOnPc(page: Page, title: string, heroes: { template: string; name: string }[], kind: 'no_gm' | 'free_table' = 'no_gm') {
  await lobbyFromMenu(page, kind, title);
  if (kind === 'free_table') await expect(page.getByTestId('lobby-gm-none')).toBeChecked();   // no GM by default
  await page.getByTestId('devices-pc').check();
  await page.getByTestId('lobby-count').fill(String(heroes.length));
  await page.getByTestId('lobby-dice-physical').check();
  await page.getByTestId('lobby-next').click();
  await expect(page.getByTestId('lobby-step2')).toBeVisible();
  await expect(page.locator('[data-testid="lobby-invite"], [data-testid="lobby-pairing"]')).toHaveCount(0);   // no phone
  for (const [i, h] of heroes.entries()) {
    const seat = `solo-h${i + 1}`;
    const card = page.getByTestId(`${seat}-pick-${h.template}-card`);
    await expect(card).toContainText(/Здоровье \d+ · защита \d+ · шагов за ход \d+/);   // the card says what the hero is
    await pickHero(page, seat, h.template);
    await page.getByTestId(`${seat}-name`).fill(h.name);
    await page.getByTestId(`${seat}-ready`).click();
    await expect(page.getByTestId(`seat-ready-h${i + 1}`)).toHaveText(/готов|ready/);
  }
  await shot(page, `${kind}-${heroes.length}-heroes-lobby`);
  await page.getByTestId('lobby-start').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  return new URL(page.url()).searchParams.get('playthrough')!;
}

async function viewOf(request: APIRequestContext, pid: string, token?: string): Promise<View> {
  const r = await request.get(`/api/v2/play/${pid}/view`, token ? { headers: { Authorization: `Bearer ${token}` } } : {});
  expect(r.status()).toBe(200);
  return ((await r.json()) as { view: View }).view;
}

/** The current goal, read in the quest sheet of the panel: every active quest the view lists is shown with its name. */
async function readGoal(page: Page, v: View, tag: string) {
  const active = v.quests.filter((q) => (q.status ?? 'active') === 'active');
  expect(active.length, 'a story campaign opens with a goal').toBeGreaterThan(0);
  await openSection(page, 'quests');
  for (const q of active) {
    await expect(page.getByTestId(`quest-${q.id}`)).toBeVisible();
    if (q.name) await expect(page.getByTestId(`quest-${q.id}`)).toContainText(String(q.name));
  }
  await shot(page, `${tag}-goal`);
  await page.getByTestId('ptab-map').click();
}

function report(name: string, r: PlayResult) {
  console.log(`[${name}] ${r.done.outcome ?? r.done.unfinished} in ${(r.ms / 1000).toFixed(0)} s, ${r.steps} UI commands, ` +
    `${r.scenes.length - 1} scene changes (${r.scenes.join(' → ')}), physical rolls ${r.checks} (failed on purpose ${r.failedOnPurpose}), ` +
    `refused by the server ${r.rejected.length}, refused by the page itself (nothing sent) ${r.refusedByPage.length}, UI misses ${r.uiMisses.length}, actions ${JSON.stringify(r.notes.actions ?? {})}`);
  for (const m of r.rejected) console.log(`  refused by the server: ${m}`);
  for (const m of r.refusedByPage) console.log(`  refused by the page: ${m}`);
  for (const m of r.uiMisses) console.log(`  miss: ${m}`);
  if (r.done.unfinished && r.done.unfinished !== 'stopped') console.log(`  oracle: ${r.done.detail}\n  tail: ${r.tail.join(' | ')}`);
}

/**
 * The checkpoints every full run asserts on the way (their effect, not only the click):
 * the failed check is in the journal as a failure; a fight was fought; each scene change is shown in the panel;
 * at `saveAt` the game is saved from the session menu, the main menu offers it, «Продолжить» brings the same
 * playthrough back with the same heroes where they were.
 */
function checkpoints(page: Page, request: APIRequestContext, pid: string, title: string, saveAt: string, tag: string) {
  const seen = { failure: false, combat: false, combatWon: false, saved: false, sceneShown: 0 };
  let lastScene: string | null = null;
  let failedBefore = 0;
  let player: UiPlayer;
  const after: PlayOptions['after'] = async ({ view: v }) => {
    if (v.combat) seen.combat = true;
    else if (seen.combat && v.heroes.some((h) => h.alive)) seen.combatWon = true;   // a fight ended and the party stands
    if (player.failedOnPurpose > failedBefore) {            // the roll just failed on purpose: the journal says so
      failedBefore = player.failedOnPurpose;
      await openSection(page, 'journal');
      await expect(page.getByTestId('log')).toContainText(/провал/i);
      await shot(page, `${tag}-failed-check`);
      await page.getByTestId('ptab-map').click();
      seen.failure = true;
    }
    const sc = v.scene?.id ?? null;
    if (sc && sc !== lastScene) {
      if (lastScene !== null && !v.outcome) {
        await expect(page.getByTestId('pp-where')).toHaveText(String(v.scene!.name));
        seen.sceneShown += 1;
      }
      lastScene = sc;
      if (sc === saveAt && !seen.saved && !v.outcome) {
        const before = await viewOf(request, pid);
        await page.keyboard.press('Escape');
        await expect(page.getByTestId('session-menu')).toBeVisible();
        await page.getByTestId('session-save').click();
        await expect(page).toHaveURL(/\/$/);
        await expect(page.getByTestId('last-save')).toContainText(title);
        await shot(page, `${tag}-saved-menu`);
        await page.getByTestId('continue').click();
        await page.getByTestId('continue-pc').click();
        await expect(page.getByTestId('solo-screen')).toBeVisible();
        expect(new URL(page.url()).searchParams.get('playthrough')).toBe(pid);
        const after = await viewOf(request, pid);
        expect(after.scene?.id).toBe(sc);
        expect(after.heroes.map((h) => [h.id, h.pos, h.hp])).toEqual(before.heroes.map((h) => [h.id, h.pos, h.hp]));
        await expect(page.getByTestId('pp-where')).toHaveText(String(v.scene!.name));
        seen.saved = true;
      }
    }
  };
  return { seen, after, bind: (p: UiPlayer) => { player = p; } };
}

/** The ending as the player sees it: the outcome card with its text, no turn to end, saved to the menu as a victory. */
async function ending(page: Page, title: string, tag: string) {
  const card = page.getByTestId('outcome-card');
  await expect(card).toContainText('Победа');
  await expect(page.getByTestId('outcome-text')).not.toBeEmpty();
  await expect(page.getByTestId('end-turn')).toHaveCount(0);
  await shot(page, `${tag}-ending`);
  await page.getByTestId('outcome-save').click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByTestId('last-save')).toContainText(title);
  await expect(page.getByTestId('last-save')).toContainText(/победа/);
}

async function fullRun(page: Page, request: APIRequestContext, o: { campaign: string; title: string; heroes: { template: string; name: string }[]; saveAt: string; tag: string; seed?: number }) {
  await page.setViewportSize({ width: 1366, height: 768 });
  const pid = await startOnPc(page, o.title, o.heroes);
  const cp = checkpoints(page, request, pid, o.title, o.saveAt, o.tag);
  // the first check that is not an attack fails on purpose (the failure branch); every other roll succeeds
  let failed = false;
  const player = new UiPlayer(page, request, pid, {
    board: 'field', tag: o.tag, after: cp.after, seed: o.seed,
    dice: (p) => (!failed && p.kind !== 'attack' ? ((failed = true), 'fail') : 'ok'),
  });
  cp.bind(player);
  await readGoal(page, await player.settle(), o.tag);
  const r = await player.play(o.campaign);
  report(o.campaign, r);
  expect(r.uiMisses, 'every command the player chose was available in the interface').toEqual([]);
  expect(r.done.outcome, `${r.done.unfinished}: ${r.done.detail}`).toBe('victory');
  expect(cp.seen).toMatchObject({ failure: true, combat: true, combatWon: true, saved: true });
  expect(cp.seen.sceneShown).toBeGreaterThanOrEqual(5);
  expect(r.checks - r.failedOnPurpose).toBeGreaterThan(0);                 // checks passed
  await ending(page, o.title, o.tag);
}

test('«Ведьмы. Седьмая ложка»: one hero on the PC — from the menu to the ending, saved and continued on the slope', async ({ page, request }) => {
  test.setTimeout(30 * 60_000);
  await fullRun(page, request, { campaign: 'witches_spoon', title: 'Ведьмы. Седьмая ложка', heroes: [{ template: VET, name: 'Остап' }], saveAt: 'slope', tag: 'ws', seed: 2 });
});

test('«Ведьмы. Седьмая ложка»: a party of two on the PC (warrior + field medic) — from the menu to the ending', async ({ page, request }) => {
  test.setTimeout(40 * 60_000);
  await fullRun(page, request, {
    campaign: 'witches_spoon', title: 'Ведьмы. Седьмая ложка', saveAt: 'slope', tag: 'ws2', seed: 4,
    heroes: [{ template: VET, name: 'Остап' }, { template: MEDIC, name: 'Мила' }],
  });
});

test('«Ведьмы»: one hero on the PC — menu, hero card, goal, failed and passed checks, fights, save/continue, ending', async ({ page, request }) => {
  test.setTimeout(30 * 60_000);
  await fullRun(page, request, { campaign: 'witches', title: 'Ведьмы', heroes: [{ template: VET, name: 'Остап' }], saveAt: 'cellar', tag: 'wt' });
});

test('«Царство теней»: a party of two on the PC (warrior + field medic) — to the ending through the interface', async ({ page, request }) => {
  test.setTimeout(40 * 60_000);
  await fullRun(page, request, {
    campaign: 'shadow_kingdom', title: 'Царство теней', saveAt: 'study', tag: 'sk',
    heroes: [{ template: VET, name: 'Конан' }, { template: MEDIC, name: 'Валерия' }],
  });
});

test('GM mode: the GM at this computer, the hero on an emulated phone — «Ведьмы» to the ending', async ({ page, browser, request }) => {
  test.setTimeout(30 * 60_000);
  await page.setViewportSize({ width: 1366, height: 768 });
  await lobbyFromMenu(page, 'gm', 'Ведьмы');
  await expect(page.getByTestId('param-control')).toHaveCount(0);          // with a GM the heroes play on phones
  await page.getByTestId('lobby-count').fill('1');
  await page.getByTestId('lobby-dice-physical').check();
  await page.getByTestId('lobby-next').click();
  await page.getByTestId('lobby-invite').click();
  const code = (await page.getByTestId('lobby-code').textContent())!.trim();
  const pid = new URL(page.url()).searchParams.get('playthrough')!;

  // Playwright device emulation of a phone (viewport, touch, user agent) — not a real device
  const ctx = await browser.newContext({ ...devices['Pixel 5'] });
  const phone = await ctx.newPage();
  await phone.goto('/phone');
  await phone.getByTestId('phone-code').fill(code);
  await phone.getByTestId('phone-name').fill('Телефон Остапа');
  await phone.getByTestId('phone-pair-submit').click();
  await expect(phone.getByTestId('phone-lobby')).toBeVisible();
  await phone.getByTestId('phone-claim-h1').click();
  await pickHero(phone, 'phone-hero', VET);
  await phone.getByTestId('phone-hero-name').fill('Остап');
  await phone.getByTestId('phone-hero-ready').click();
  await expect(phone.getByTestId('phone-ready')).toBeVisible();
  await page.getByTestId('lobby-start').click();
  await expect(page.getByTestId('gm-screen')).toBeVisible();
  await expect(phone.getByTestId('phone-hero')).toBeVisible();
  const token = (JSON.parse((await phone.evaluate(() => localStorage.getItem('tb.v2.device')))!) as { token: string }).token;

  // the phone plays the whole story; the GM computer answers what waits for the GM (the narrations it confirms)
  let hutSeen = false;
  const player = new UiPlayer(phone, request, pid, {
    board: 'personal', token, gm: page, tag: 'gm',
    after: async ({ view: v }) => {
      if (!hutSeen && v.scene?.id === 'hut') {                 // the first scene change, on both screens
        hutSeen = true;
        await expect(phone.getByTestId('pp-where')).toHaveText(String(v.scene.name));
        await expect(page.getByTestId('gm-screen')).toContainText(String(v.scene.name));
        await shot(phone, 'gm-phone-hut');
        await shot(page, 'gm-pc-hut');
      }
    },
  });
  const v0 = await player.settle();
  expect(v0.scene?.id).toBe('fair');
  const r = await player.play('witches');
  report('witches/gm', r);
  expect(r.uiMisses).toEqual([]);
  expect(hutSeen).toBe(true);
  // the story is played to ITS end: one warrior against the enemies' own (server) dice can also fall in the last
  // fight — then the defeat is the ending both screens must show (it is never turned into a win)
  expect(['victory', 'defeat'], `${r.done.unfinished}: ${r.done.detail}`).toContain(r.done.outcome);
  const label = r.done.outcome === 'victory' ? 'Победа' : 'Поражение';
  if (r.done.outcome === 'victory') expect(r.scenes[r.scenes.length - 1]).toBe('epilogue');
  await expect(phone.getByTestId('outcome-card')).toContainText(label);
  await expect(page.getByTestId('gm-screen')).toContainText(label);
  await shot(phone, 'gm-phone-ending');
  await shot(page, 'gm-pc-ending');
  await ctx.close();
});

test('free table «Придорожный тракт»: no GM, no phone — from the menu to the first actions on the PC', async ({ page, request }) => {
  test.setTimeout(10 * 60_000);
  await page.setViewportSize({ width: 1366, height: 768 });
  const pid = await startOnPc(page, 'Придорожный тракт', [{ template: VET, name: 'Остап' }, { template: MEDIC, name: 'Мила' }], 'free_table');
  let n = 0;
  const player = new UiPlayer(page, request, pid, { board: 'field', tag: 'ft', stopWhen: () => ++n >= 40 });
  const v0 = await player.settle();
  await expect(page.getByTestId('pp-where')).toHaveText(String(v0.scene!.name));
  const r = await player.play('free_table_roadside');
  report('free_table', r);
  expect(r.uiMisses).toEqual([]);
  expect(r.done.unfinished).toBe('stopped');
  const v = await viewOf(request, pid);
  expect(v.outcome).toBeNull();
  expect(v.heroes.some((h) => JSON.stringify(h.pos) !== JSON.stringify(v0.heroes.find((x) => x.id === h.id)?.pos))).toBe(true);  // the party moved
  await shot(page, 'ft-after');
});
