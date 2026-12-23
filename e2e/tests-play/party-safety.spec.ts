import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { clickCell, openSection, savesOf, shot, tapCell, viewOf } from './helpers';
import { heroAt, menuSave, moveTo, newCode, pairPhone, phoneGame, startSolo, tokenOf } from './party';

/**
 * 0.3.3 S1–S3: the party is never lost behind a screen that cannot be played.
 * S1 — a game closed by «exit without saving», by another window or by a lost answer opens as a game that runs (or
 *      says plainly why it does not), from both entries of the book, solo and with phones, with one save throughout.
 * S2 — a passage waiting for a phone that is gone is taken back by the one who called or by the host; saving works
 *      again and the late answer moves nobody. A game with a Game Master hands the hero of a lost phone to a new one or
 *      leaves it to the Game Master, who can walk with it.
 * S3 — the system «Back» of a running game opens the way out with a choice; it never drops unsaved progress.
 *      Emulated here: history.back(), the browser's own step to an EARLIER entry (a real press of the button skips
 *      entries added without a click), the mouse's side button through CDP, a phone's viewport and touch. Not a real
 *      mouse, gesture or handset.
 */

const stampOf = (tag: string) => `${tag}${Date.now() % 1000000}`;

/** A hall whose way on starts next to the entries: a passage can be proposed on the first turn. */
async function publishHall(request: APIRequestContext, tag: string, heroes = 2): Promise<{ id: string; name: string }> {
  const stamp = stampOf(tag), mapId = `safe.map.${stamp}`, id = `safe.camp.${stamp}`, name = `Переправа ${stamp}`;
  const map = await request.post('/api/v2/maps', { data: { map: {
    id: mapId, name: `Берег ${stamp}`, grid: { cols: 8, rows: 6, cell_px: 64 }, blocked: Array(6).fill('........'),
    points: [{ id: 'entry1', kind: 'entry', cell: { x: 0, y: 0 } }, { id: 'entry2', kind: 'entry', cell: { x: 0, y: 1 } }, { id: 'exit1', kind: 'exit', cell: { x: 1, y: 1 } }],
  } } });
  expect(map.status(), await map.text()).toBe(201);
  const camp = await request.post('/api/v2/campaigns', { data: { campaign: {
    id, name, premise: 'Испытание переправы.',
    party: { min_heroes: 1, max_heroes: heroes, allowed_classes: ['class.class.berserker', 'class.class.guardian', 'class.class.envoy'],
      hero_templates: ['hero_template.berserker.raging', 'hero_template.guardian.bulwark', 'hero_template.envoy.skald'] },
    scenes: [
      { id: 's1', map_id: mapId, map_version: 1, name: 'Берег', role: 'start', placements: [] },
      { id: 's2', map_id: mapId, map_version: 1, name: 'Другой берег', placements: [] },
      { id: 's3', map_id: mapId, map_version: 1, name: 'Дорога', role: 'terminal', outcome: 'victory' }],
    transitions: [
      { id: 't1', from_scene: 's1', from_point: 'exit1', to_scene: 's2', to_point: 'entry1' },
      { id: 't2', from_scene: 's2', from_point: 'exit1', to_scene: 's3', to_point: 'entry1' }],
    start_scene: 's1', start_point: 'entry1',
  } } });
  expect(camp.status(), await camp.text()).toBe(201);
  const pub = await request.post(`/api/v2/campaigns/${id}/publish`);
  expect(pub.status(), await pub.text()).toBe(201);
  return { id, name };
}

/** What must not change: the public state of the running game and its one save. */
async function kept(request: APIRequestContext, pid: string) {
  const v = await viewOf(request, pid);
  const saves = await savesOf(request);
  return JSON.stringify({ revision: v.revision, status: v.status, view: v.view, save: saves.find((s) => s.playthrough_id === pid) ?? null });
}
async function exitWithoutSaving(page: Page) {
  await page.keyboard.press('Escape');
  await page.getByTestId('session-exit').click();
  await page.getByTestId('session-exit-confirm').click();
  await expect(page.getByTestId('main-menu')).toBeVisible();
  await expect(page).toHaveURL(/\/$/);
}

// ------------------------------------------------------------------ S1

test('S1: solo — left without saving, the book opens a game that can be played, from both of its entries', async ({ page, request }) => {
  const camp = await publishHall(request, 'solo', 1);
  const other = await publishHall(request, 'older', 1);
  await startSolo(page, other.id, 'Прежняя');
  await menuSave(page);                                             // «Other saves» needs a second party
  const pid = await startSolo(page, camp.id);
  await moveTo(page, request, pid, 1, 0);
  await menuSave(page);
  const saves = await savesOf(request);
  const point = await heroAt(request, pid);

  // the main entry: «Continue the game»
  for (const entry of ['continue', 'other-saves'] as const) {
    await page.getByTestId(entry).click();
    if (entry === 'other-saves') await page.getByTestId(`save-${pid}`).getByTestId('save-continue').click();
    await page.getByTestId('continue-pc').click();
    await expect(page.getByTestId('solo-screen')).toBeVisible();
    expect(await heroAt(request, pid)).toEqual(point);
    await moveTo(page, request, pid, 2, 0);                         // a move the player then throws away
    await exitWithoutSaving(page);
    expect((await viewOf(request, pid)).status).toBe('exited');
  }
  await page.getByTestId('continue').click();
  await expect(page.getByTestId('continue-control')).toBeVisible();   // who holds the heroes is asked for `exited` too
  await page.getByTestId('continue-pc').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  const back = await viewOf(request, pid);
  expect(back.status).toBe('active');
  expect(await heroAt(request, pid)).toEqual(point);                  // the last manual save, not the dropped move
  await moveTo(page, request, pid, 2, 0);
  await page.getByTestId('end-turn').click();
  await expect.poll(async () => ((await viewOf(request, pid)).view as { round?: number }).round).toBe(2);
  await menuSave(page);
  expect((await savesOf(request)).length).toBe(saves.length);   // no copy was made
});

test('S1: a game closed behind the screen says so and goes on; a lost answer and a double press do no harm', async ({ page, context, request }) => {
  const camp = await publishHall(request, 'shut', 1);
  const pid = await startSolo(page, camp.id);
  await menuSave(page);
  const url = `/game?playthrough=${encodeURIComponent(pid)}`;

  // the answer to «continue» is lost: the save is kept, the player tries again
  await page.route('**/resume', (r) => r.abort());
  await page.getByTestId('continue').click();
  await page.getByTestId('continue-pc').click();
  await expect(page.getByTestId('resume-failed')).toBeVisible();
  await shot(page, 's1-resume-failed');
  await expect(page.getByTestId('solo-screen')).toHaveCount(0);
  await page.unroute('**/resume');
  await page.getByTestId('resume-retry').click();
  await page.getByTestId('continue-pc').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();

  // the same save opened twice (two windows): both join the one running game, nothing is rolled back
  await moveTo(page, request, pid, 1, 0);
  const second = await context.newPage();
  await second.goto(url);
  await expect(second.getByTestId('solo-screen')).toBeVisible();
  expect(await heroAt(request, pid)).toMatchObject({ x: 1, y: 0 });

  // the other window leaves without saving: this one shows a way on, not controls the server refuses
  await second.keyboard.press('Escape');
  await second.getByTestId('session-exit').click();
  await second.getByTestId('session-exit-confirm').click();
  await expect(second.getByTestId('main-menu')).toBeVisible();
  await expect(page.getByTestId('game-closed')).toBeVisible();
  await expect(page.getByTestId('end-turn')).toHaveCount(0);
  await shot(page, 's1-closed-behind');
  await page.getByTestId('game-closed-continue').click();
  await page.getByTestId('continue-pc').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  await moveTo(page, request, pid, 2, 0);
  await second.close();

  // a reload in the middle of a running game joins it as it is
  await page.reload();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  expect(await heroAt(request, pid)).toMatchObject({ x: 2, y: 0 });

  // the window that saves waits for a slow book: it closed the game itself, so it does not say that somebody else did
  await page.route('**/api/v2/saves', async (r) => { await new Promise((ok) => setTimeout(ok, 1500)); await r.continue().catch(() => undefined); });
  const foreign = page.getByTestId('game-closed').waitFor({ timeout: 3000 }).then(() => true, () => false);
  await menuSave(page);
  expect(await foreign, 'the player\'s own save is announced as somebody else\'s').toBe(false);
  await page.unrouteAll({ behavior: 'ignoreErrors' });
});

// ------------------------------------------------------------------ S1 with phones, S2

test('S1, S2: two phones — the party returns after an exit; a passage a lost phone never answered is taken back', async ({ page: pc, browser, request }) => {
  test.setTimeout(180_000);
  const camp = await publishHall(request, 'pair');
  const { pid, phones: [p1, p2] } = await phoneGame(browser, pc, camp.id);
  await menuSave(pc);
  await pc.getByTestId('continue').click();
  await pc.getByTestId('continue-phones').click();
  await expect(pc.getByTestId('host-screen')).toBeVisible();
  await exitWithoutSaving(pc);
  for (const p of [p1, p2]) await expect(p.page.getByTestId('phone-closed')).toBeVisible();   // no controls of a closed game
  await pc.getByTestId('continue').click();
  await expect(pc.getByTestId('continue-phones')).toContainText(/сейчас|now/);
  await pc.getByTestId('continue-phones').click();
  await expect(pc.getByTestId('host-screen')).toBeVisible();
  await expect(p1.page.getByTestId('phone-hero')).toHaveAttribute('data-hero', 'h1');   // the same phones, the same heroes
  await expect(p2.page.getByTestId('phone-hero')).toHaveAttribute('data-hero', 'h2');
  await expect(p1.page.getByTestId('end-turn')).toBeEnabled();

  // the first calls everyone on; the second phone is gone
  const t2 = await tokenOf(p2.page);
  await p2.ctx.setOffline(true);
  const travel = p1.page.getByTestId('pp-travel-t1');
  await expect(travel).toBeEnabled();
  await travel.tap();
  await expect(p1.page.getByTestId('pause-panel')).toBeVisible();
  const proposal = (await viewOf(request, pid)).view as { pause?: { id: string; proposal?: string; data?: { proposal?: string }; awaiting: string[] } };
  expect(proposal.pause!.awaiting).toEqual(['h2']);
  const refused = await request.post(`/api/v2/play/${pid}/save-and-finish`, { data: {} });
  expect(refused.status()).toBe(409);                                 // the reason the party could be lost
  await shot(p1.page, 's2-phone-initiator');
  await shot(pc, 's2-host-waiting');
  await expect(pc.getByTestId('pause-withdraw')).toBeVisible();
  await expect(p1.page.getByTestId('pause-withdraw')).toBeInViewport();
  await p1.page.getByTestId('pause-withdraw').tap();                  // the one who called takes it back
  await expect(p1.page.getByTestId('pause-panel')).toHaveCount(0);
  await expect(pc.getByTestId('pause-panel')).toHaveCount(0);

  // the returning phone's late «I agree» is about a proposal that is gone
  const rev = (await viewOf(request, pid, t2)).revision;
  const late = await request.post(`/api/v2/play/${pid}/commands`, { headers: { Authorization: `Bearer ${t2}` },
    data: { command_id: `late${Date.now()}`, type: 'ack', expected_revision: rev, payload: { hero: 'h2', accept: true, pause: proposal.pause!.id } } });
  expect((await late.json()).status).not.toBe('committed');
  expect(((await viewOf(request, pid)).view as { scene?: { id: string } }).scene!.id).toBe('s1');

  // again, and now the host takes it back; the save works at once
  await expect(travel).toBeEnabled();
  await travel.tap();
  await expect(pc.getByTestId('pause-withdraw')).toBeVisible();
  await pc.getByTestId('pause-withdraw').click();
  await expect(p1.page.getByTestId('pause-panel')).toHaveCount(0);
  await expect(p1.page.getByTestId('end-turn')).toBeEnabled();
  await menuSave(pc);

  // the phone returns to the same hero; the passage still works when everybody answers
  await expect(p1.page.getByTestId('phone-closed')).toBeVisible();
  await p2.ctx.setOffline(false);
  await pc.getByTestId('continue').click();
  await pc.getByTestId('continue-phones').click();
  await expect(pc.getByTestId('host-screen')).toBeVisible();
  await expect(p2.page.getByTestId('phone-hero')).toHaveAttribute('data-hero', 'h2', { timeout: 20_000 });
  await expect(travel).toBeEnabled({ timeout: 20_000 });
  await travel.tap();
  await expect(p2.page.getByTestId('pause-ack')).toBeVisible({ timeout: 20_000 });
  await shot(p2.page, 's2-phone-asked');
  await p2.page.getByTestId('pause-ack').tap();
  await expect.poll(async () => ((await viewOf(request, pid)).view as { scene?: { id: string } }).scene!.id).toBe('s2');
  await Promise.all([p1.ctx.close(), p2.ctx.close()]);
});

test('S2: with a Game Master — a lost phone is replaced; the hero nobody takes is played at the computer', async ({ page: pc, browser, request }) => {
  test.setTimeout(120_000);
  const camp = await publishHall(request, 'master');
  const { pid, phones: [p1, p2] } = await phoneGame(browser, pc, camp.id, 'gm');
  await p1.ctx.close();                                               // gone between two evenings
  await pc.getByTestId('open-menu').click();
  await pc.getByTestId('session-save').click();
  await expect(pc.getByTestId('main-menu')).toBeVisible();

  await pc.getByTestId('continue').click();
  await expect(pc.getByTestId('continue-gm')).toBeVisible();
  await shot(pc, 's2-gm-continue');
  await expect(pc.getByTestId('continue-gm')).toContainText('теми же телефонами');
  await pc.getByTestId('continue-phones-again').click();
  await expect(pc.getByTestId('lobby-handover')).toBeVisible();
  await pc.getByTestId('handover-back').click();                      // a second thought: the old phones are already cut off
  await expect(pc.getByTestId('continue-gm')).toBeVisible();
  await expect(pc.getByTestId('continue-gm')).not.toContainText('теми же телефонами');
  await pc.getByTestId('continue-phones').click();
  await expect(pc.getByTestId('lobby-handover')).toBeVisible();
  const fresh = await pairPhone(browser, 'Pixel 5', await newCode(pc));
  await fresh.page.getByTestId('phone-claim-h2').click();
  await fresh.page.getByTestId('phone-handover-ready').click();
  await expect(pc.getByTestId('lobby-ready-count')).toContainText('1');
  await shot(pc, 's2-gm-handover');
  await pc.getByTestId('lobby-start').click();                        // the first hero has no phone: the Game Master plays it
  await expect(pc.getByTestId('gm-screen')).toBeVisible();
  await expect(pc.getByTestId('gm-hero-turn')).toBeVisible();
  await moveTo(pc, request, pid, 0, 1);
  await shot(pc, 's2-gm-walks');
  await pc.getByTestId('end-turn').click();
  await expect(fresh.page.getByTestId('phone-hero')).toHaveAttribute('data-hero', 'h2');
  await expect(fresh.page.getByTestId('end-turn')).toBeEnabled();     // … and the new phone its own hero
  await Promise.all([p2.ctx.close(), fresh.ctx.close()]);
});

test('S2: with a Game Master — heroes played at the computer agree to a passage there, so the party goes on', async ({ page: pc, browser, request }) => {
  test.setTimeout(120_000);
  const camp = await publishHall(request, 'both');
  const { pid, phones } = await phoneGame(browser, pc, camp.id, 'gm');
  await pc.getByTestId('open-menu').click();
  await pc.getByTestId('session-save').click();
  await expect(pc.getByTestId('main-menu')).toBeVisible();
  await Promise.all(phones.map((p) => p.ctx.close()));                // nobody comes back: the Game Master plays both
  await pc.getByTestId('continue').click();
  await pc.getByTestId('continue-phones-again').click();
  await pc.getByTestId('lobby-start').click();
  await expect(pc.getByTestId('gm-screen')).toBeVisible();
  const now = async () => (await viewOf(request, pid)).view as unknown as { turn: { active: string }; pause?: { awaiting: string[] } | null };
  const first = (await now()).turn.active;
  await moveTo(pc, request, pid, 0, 1);
  await pc.getByTestId('end-turn').click();
  await expect.poll(async () => (await now()).turn.active).not.toBe(first);
  await clickCell(pc.getByTestId('board'), 1, 1);
  await pc.getByTestId('act-travel-t1').click();
  await expect.poll(async () => (await now()).pause?.awaiting).toEqual([first]);   // the other hero has to agree …
  await shot(pc, 's2-gm-agrees');
  await pc.getByTestId('pause-ack').click();                          // … and only this computer can say so
  await expect.poll(async () => ((await viewOf(request, pid)).view as { scene?: { id: string } }).scene!.id).toBe('s2');
  await expect(pc.getByTestId('pause-panel')).toHaveCount(0);
});

// ------------------------------------------------------------------ S3

test('S3: «Back» in a running game opens the way out and keeps everything, however it is pressed', async ({ page, request }) => {
  const camp = await publishHall(request, 'back', 1);
  const pid = await startSolo(page, camp.id);
  await menuSave(page);
  await page.getByTestId('continue').click();
  await page.getByTestId('continue-pc').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  await moveTo(page, request, pid, 1, 0);                             // progress the save does not have
  const url = page.url();
  const before = await kept(request, pid);
  const node = await page.getByTestId('solo-screen').evaluate((e) => { (window as unknown as { __solo: Element }).__solo = e; return true; });
  expect(node).toBe(true);
  const same = async (label: string) => {
    await expect(page, label).toHaveURL(url);
    expect(await page.evaluate(() => document.querySelector('[data-testid="solo-screen"]') === (window as unknown as { __solo: Element }).__solo), label).toBe(true);
    expect(await kept(request, pid), label).toBe(before);
  };

  await page.goBack();
  await expect(page.getByTestId('session-menu')).toBeVisible();       // the way out, with «back to the game» first
  await expect(page.getByTestId('session-resume')).toBeFocused();
  await shot(page, 's3-back-menu');
  await same('one press');
  await page.goBack();
  await expect(page.getByTestId('session-menu')).toHaveCount(0);      // the second closes the menu, not the game
  await same('second press');

  // two presses at once, back and forward
  await page.evaluate(() => { history.back(); history.back(); });
  await page.waitForTimeout(500);
  await same('two at once');
  await page.keyboard.press('Escape');
  if (await page.getByTestId('session-menu').count()) await page.getByTestId('session-resume').click();
  await page.goBack();
  await page.goForward().catch(() => null);
  await expect(page.getByTestId('session-menu')).toBeVisible();
  await same('back and forward');
  await page.getByTestId('session-resume').click();

  // the browser's own button skips an entry that was added without a click: one press then lands on the menu's address
  const cdp = await page.context().newCDPSession(page);
  const hist = await cdp.send('Page.getNavigationHistory') as { currentIndex: number; entries: { id: number; url: string }[] };
  const menu = hist.entries.slice(0, hist.currentIndex).reverse().find((e) => new URL(e.url).pathname === '/');
  expect(menu).toBeTruthy();
  await cdp.send('Page.navigateToHistoryEntry', { entryId: menu!.id });
  await expect(page.getByTestId('session-menu')).toBeVisible();
  await same('a press that skipped an entry');
  await page.getByTestId('session-resume').click();

  // the side button of a mouse and Alt+←: whatever the browser makes of them, the game stays
  const box = (await page.getByTestId('board').boundingBox())!;
  for (const type of ['mousePressed', 'mouseReleased'] as const) {
    await cdp.send('Input.dispatchMouseEvent', { type, x: box.x + 5, y: box.y + 5, button: 'back', buttons: type === 'mousePressed' ? 8 : 0, clickCount: 1 });
  }
  await page.keyboard.press('Alt+ArrowLeft');
  await page.keyboard.press('Backspace');
  await page.waitForTimeout(400);
  await same('side button, Alt+Left, Backspace');
  if (await page.getByTestId('session-menu').count()) await page.getByTestId('session-resume').click();

  // «exit without saving» asked and not confirmed: «Back» returns step by step
  await page.keyboard.press('Escape');
  await page.getByTestId('session-exit').click();
  await expect(page.getByTestId('session-exit-confirm')).toBeVisible();
  await page.goBack();
  await expect(page.getByTestId('session-exit-confirm')).toHaveCount(0);
  await expect(page.getByTestId('session-menu')).toBeVisible();
  await page.goBack();
  await expect(page.getByTestId('session-menu')).toHaveCount(0);
  await same('inside the exit question');

  // a section over the map closes first
  await openSection(page, 'journal');
  await page.goBack();
  await expect(page.getByTestId('pp-screen-journal')).toHaveCount(0);
  await expect(page.getByTestId('session-menu')).toHaveCount(0);
  await same('from a section');

  // after a reload the answer is the same
  await page.reload();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  await page.goBack();
  await expect(page.getByTestId('session-menu')).toBeVisible();
  expect(await kept(request, pid)).toBe(before);

  // the way out chosen on purpose works, and «Back» in the menu does not open the closed game again
  await page.getByTestId('session-save').click();
  await expect(page.getByTestId('main-menu')).toBeVisible();
  await expect(page).toHaveURL(/\/$/);
  await page.evaluate(() => history.back());
  await page.waitForTimeout(400);
  await expect(page.getByTestId('solo-screen')).toHaveCount(0);
  expect((await viewOf(request, pid)).status).toBe('finished');
});

test('S3: the keyboard goes round the session menu and returns to where it was', async ({ page, request }) => {
  const camp = await publishHall(request, 'keys', 1);
  await startSolo(page, camp.id);
  await page.getByTestId('open-menu').focus();
  await page.keyboard.press('Escape');
  const inside = () => page.evaluate(() => !!document.activeElement?.closest('[data-testid="session-menu"]'));
  await expect(page.getByTestId('session-resume')).toBeFocused();
  for (let i = 1; i <= 12; i++) {
    await page.keyboard.press('Tab');
    expect(await inside(), `Tab ${i}`).toBe(true);
  }
  await page.getByTestId('session-resume').focus();
  await page.keyboard.press('Shift+Tab');
  expect(await inside()).toBe(true);
  await page.keyboard.press('Tab');
  await expect(page.getByTestId('session-resume')).toBeFocused();
  await page.getByTestId('session-exit').press('Enter');              // the question replaces the commands under the keyboard
  await page.keyboard.press('Tab');
  await expect(page.getByTestId('session-exit-confirm')).toBeFocused();
  await page.getByTestId('session-exit-back').press('Enter');
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('session-menu')).toHaveCount(0);
  await expect(page.getByTestId('open-menu')).toBeFocused();
});

test('S3: the cross of the program window asks while a party is running, and only then', async ({ page, request }) => {
  // the launcher's side of the bridge is Api.unsaved in desktop/launcher.py (backend/tests/test_launcher_unsaved.py)
  await page.addInitScript(() => {
    const w = window as unknown as { asked: (string | null)[]; pywebview: unknown };
    w.asked = [];
    w.pywebview = { api: { unsaved: (q: string | null) => { w.asked.push(q); return Promise.resolve(!!q); } } };
  });
  const asked = () => page.evaluate(() => (window as unknown as { asked: (string | null)[] }).asked.at(-1) ?? null);
  const camp = await publishHall(request, 'cross', 1);
  await startSolo(page, camp.id);
  await expect.poll(asked).toContain('Партия идёт и не сохранена');
  await menuSave(page);
  await expect.poll(asked).toBeNull();                                // the book has nothing to lose
  await page.getByTestId('continue').click();
  await page.getByTestId('continue-pc').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  await expect.poll(asked).toContain('Партия идёт и не сохранена');
  await page.reload();                                               // a reloaded page takes its question back
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  await expect.poll(asked).toContain('Партия идёт и не сохранена');
  await page.keyboard.press('Escape');
  await page.getByTestId('session-exit').click();
  await page.getByTestId('session-exit-confirm').click();
  await expect(page.getByTestId('main-menu')).toBeVisible();
  await expect.poll(asked).toBeNull();
});

test('S3: «Back» on a phone asks before it takes the player out; the hero stays theirs', async ({ page: pc, browser, request }) => {
  const camp = await publishHall(request, 'gest');
  const { pid, phones: [p1, p2] } = await phoneGame(browser, pc, camp.id);
  const before = await kept(request, pid);
  await openSection(p1.page, 'team', true);
  await p1.page.goBack();
  await expect(p1.page.getByTestId('pp-screen-team')).toHaveCount(0);      // the section first
  await expect(p1.page.getByTestId('phone-leave')).toHaveCount(0);
  await p1.page.goBack();
  await expect(p1.page.getByTestId('phone-leave')).toBeVisible();
  await shot(p1.page, 's3-phone-leave');
  await p1.page.getByTestId('phone-stay').tap();
  await expect(p1.page.getByTestId('phone-leave')).toHaveCount(0);
  await p1.page.goBack();
  await p1.page.goBack();                                                  // the second press closes the question
  await expect(p1.page.getByTestId('phone-leave')).toHaveCount(0);
  await expect(p1.page.getByTestId('phone-hero')).toHaveAttribute('data-hero', 'h1');
  await p1.page.goBack();
  await p1.page.getByTestId('phone-leave-yes').tap();
  await expect(p1.page.getByTestId('phone-away')).toBeVisible();
  await shot(p1.page, 's3-phone-away');
  await p1.page.getByTestId('phone-return').tap();
  await expect(p1.page.getByTestId('phone-hero')).toHaveAttribute('data-hero', 'h1');
  expect(await kept(request, pid)).toBe(before);
  // the hero still acts after all that
  const [x, y] = ((await viewOf(request, pid, await tokenOf(p1.page))).view.legal_moves as [number, number][])[0];
  await tapCell(p1.page.getByTestId('board'), x, y);
  await p1.page.getByTestId('act-move').tap();
  await expect.poll(async () => heroAt(request, pid)).toMatchObject({ x, y });
  await Promise.all([p1.ctx.close(), p2.ctx.close()]);
});

test('S3: «Back» in the Workshop asks about an unsaved map; a saved one is left as before', async ({ page }) => {
  await page.goto('/workshop');
  await page.getByTestId('ws-section-maps').click();
  await page.getByTestId('map-create').click();
  await expect(page.getByTestId('map-editor')).toBeVisible();
  await page.getByTestId('map-tab-details').click();
  await page.getByTestId('map-name').fill(`Берег ${Date.now() % 100000}`);
  await page.getByTestId('map-tab-layout').click();
  const cell = page.locator('[data-testid="map-cell"][data-x="3"][data-y="3"]');
  await page.getByTestId('tool-block').click();
  await cell.click();
  await expect(cell).toHaveClass(/blocked/);

  await page.goBack();
  await expect(page.getByTestId('leave-dialog')).toBeVisible();
  await expect(page).toHaveURL(/\/workshop\/maps\/new/);
  await shot(page, 's3-workshop-back');
  await page.getByTestId('leave-stay').click();
  await expect(page.getByTestId('map-editor')).toBeVisible();
  await expect(cell).toHaveClass(/blocked/);                              // the draft is as it was
  await page.goBack();
  await page.getByTestId('leave-save').click();                           // saved, and the way back goes on
  await expect(page.getByTestId('map-editor')).toHaveCount(0);
  await expect(page).toHaveURL(/\/workshop\/maps$/);
});
