import { expect, test, type APIRequestContext, type Locator, type Page } from '@playwright/test';
import { clickCell, openSection, publishCampaign, POTION, shot, tapCell, viewOf } from './helpers';
import { heroAt, menuSave, moveTo, phoneGame, startSolo, tokenOf } from './party';

/**
 * 0.3.3 U1, U2, U4–U11, S4 on the real server: a conversation that goes on in its own window and is only listened to by
 * the companion; one information card instead of a chain; the place, the decision and the goal told once after a break;
 * the attack in the common bottom area with its reason before the tap; a map nothing lies on. Phones are Playwright
 * device emulation (viewport, touch), not handsets.
 */

const flag = (f: string) => ({ op: 'set_flag', flag: f });

/** A hall with a talking raven next to both entries: a free look, a gift, then a check; every outcome only «to the map». */
async function publishTalk(request: APIRequestContext, tag: string, heroes = 2): Promise<{ id: string; name: string }> {
  const s = `${tag}${Date.now() % 1000000}`, name = `Разговор у ворот старой механической мастерской ${s}`;
  const post = async (url: string, data: unknown) => { const r = await request.post(url, { data }); expect(r.status(), await r.text()).toBe(201); };
  const map = [{ id: 'map', text: 'К карте', next: null }];
  await post('/api/v2/library/definitions', { definition: { id: `ui.dlg.${s}`, kind: 'dialogue', name: `Ворон ${s}`, universal: true, start: 's', nodes: [
    { id: 's', speaker: 'Механический ворон', text: 'Ворон скрипит и косит стеклянным глазом.', options: [
      { id: 'look', text: 'Осмотреть крыло', condition: { flag_absent: 'seen' }, ops: [flag('seen')], next: 'seen' },
      { id: 'gear', text: 'Вынуть склянку из-под крыла', condition: { flag: 'seen', flag_absent: 'gear' }, ops: [{ op: 'give_item', item: POTION }, flag('gear')], next: 'got' },
      { id: 'force', text: 'Открыть грудную створку', condition: { flag: 'gear', flag_absent: 'open' }, check: { stat: 'strength', difficulty: 'easy' }, ops: [flag('open')], next: 'won', fail_next: 'lost' },
      { id: 'wind', text: 'Завести пружину', condition: { flag: 'gear', flag_absent: 'wound' }, ops: [flag('wound')], next: 'wound' },
      { id: 'away', text: 'Отойти', next: null }] },
    { id: 'seen', speaker: 'Рассказчик', text: 'Под крылом поблёскивает склянка.', options: map },
    { id: 'got', speaker: 'Рассказчик', text: 'Склянка легко выходит из зажима.', options: map },
    { id: 'wound', speaker: 'Рассказчик', text: 'Пружина натягивается с тихим щелчком.', options: map },
    { id: 'won', speaker: 'Рассказчик', text: 'Створка поддаётся, внутри тихо тикает механизм.', options: map },
    { id: 'lost', speaker: 'Рассказчик', text: 'Створку заклинило.', options: map }] } });
  await post('/api/v2/library/definitions', { definition: { id: `ui.npc.${s}`, kind: 'npc', name: `Механический ворон ${s}`, role: 'villager', dialogues: [`ui.dlg.${s}`] } });
  await post('/api/v2/library/definitions', { definition: { id: `ui.quest.${s}`, kind: 'quest', name: `Разобраться с вороном ${s}`, activation: 'initial', optional: false,
    objective: { type: 'flag', flag: 'wound', count: 1 }, hint: 'Заведите пружину в груди ворона.', rewards: [] } });
  await post('/api/v2/maps', { map: { id: `ui.map.${s}`, name: `Двор ${s}`, grid: { cols: 10, rows: 8, cell_px: 64 }, blocked: Array(8).fill('..........'),
    points: [{ id: 'entry1', kind: 'entry', cell: { x: 0, y: 0 } }, { id: 'entry2', kind: 'entry', cell: { x: 0, y: 1 } }, { id: 'exit1', kind: 'exit', cell: { x: 9, y: 7 } }] } });
  await post('/api/v2/campaigns', { campaign: { id: `ui.camp.${s}`, name, premise: 'Испытание разговора.',
    party: { min_heroes: 1, max_heroes: heroes, allowed_classes: ['class.class.berserker', 'class.class.guardian', 'class.class.envoy'],
      hero_templates: ['hero_template.berserker.raging', 'hero_template.guardian.bulwark', 'hero_template.envoy.skald'] },
    quests: [{ quest: `ui.quest.${s}` }],
    scenes: [{ id: 's1', map_id: `ui.map.${s}`, map_version: 1, name: 'Двор мастерской', role: 'start', placements: [{ id: 'raven', ref: `ui.npc.${s}`, cell: { x: 1, y: 1 }, pinned: true }] },
      { id: 's2', map_id: `ui.map.${s}`, map_version: 1, name: 'Выход', role: 'terminal', outcome: 'victory' }],
    transitions: [{ id: 't1', from_scene: 's1', from_point: 'exit1', to_scene: 's2', to_point: 'entry1' }], start_scene: 's1', start_point: 'entry1' } });
  await post(`/api/v2/campaigns/ui.camp.${s}/publish`, {});
  return { id: `ui.camp.${s}`, name };
}

const npcOf = async (request: APIRequestContext, pid: string) => ((await viewOf(request, pid)).view.npcs as { id: string; pos: { x: number; y: number } }[])[0];
type Foe = { id: string; alive: boolean; pos: { x: number; y: number } };
const foesOf = async (request: APIRequestContext, pid: string) => ((await viewOf(request, pid)).view.enemies as Foe[]).filter((e) => e.alive);

/** Nothing (the legend, the round strip, the banner) lies over a cell the hero may go to. */
async function mapIsFree(board: Locator, moves: [number, number][], label: string) {
  const over = await board.evaluate((b, cells) => {
    const [z, ox, oy] = ['data-z', 'data-ox', 'data-oy'].map((a) => Number(b.getAttribute(a)));
    const c = b.querySelector('canvas[role="application"]')!.getBoundingClientRect();
    const panel = b.closest('.pp') ?? document.body;
    const lids = [...panel.querySelectorAll('.board-legend, .combat-order, .g-turn-banner')].map((e) => e.getBoundingClientRect()).filter((r) => r.width > 0);
    const hit: string[] = [];
    for (const [x, y] of cells) {
      const l = c.left + ox + x * 48 * z, t = c.top + oy + y * 48 * z, s = 48 * z;
      if (l < c.left - 1 || t < c.top - 1 || l + s > c.right + 1 || t + s > c.bottom + 1) continue;       // out of the frame: panned to, not covered
      if (lids.some((r) => r.left < l + s - 1 && r.right > l + 1 && r.top < t + s - 1 && r.bottom > t + 1)) hit.push(`${x}:${y}`);
    }
    return hit;
  }, moves);
  expect(over, `${label}: cells under the legend or the strip`).toEqual([]);
}
const movesOf = async (request: APIRequestContext, pid: string, id = 'h1') =>
  ((await viewOf(request, pid)).view as unknown as { legal_moves_by_hero?: Record<string, [number, number][]> }).legal_moves_by_hero?.[id] ?? [];

test('U1, S4, U10, U11: the talk goes on in its window; after a break the place, the decision and the goal are told once', async ({ page, request }) => {
  const camp = await publishTalk(request, 'talk', 1);
  await page.setViewportSize({ width: 1280, height: 720 });
  const pid = await startSolo(page, camp.id);
  // U11: the long campaign name is read whole at 1280×720; U10: the round is told to a single hero too
  const title = page.locator('.pp-campaign');
  await expect(title).toHaveText(camp.name);
  expect(await title.evaluate((e) => e.scrollHeight - e.clientHeight), 'the campaign name is not cut').toBeLessThanOrEqual(1);
  await expect(page.getByTestId('phone-turn')).toContainText(/раунд 1/);
  await expect(page.getByTestId('recap')).toHaveCount(0);                    // a fresh game has nothing to recall

  const npc = await npcOf(request, pid);
  await clickCell(page.getByTestId('board'), npc.pos.x, npc.pos.y);
  await page.getByTestId(`act-talk-${npc.id}`).click();
  await expect(page.getByTestId('dialogue')).toBeVisible();
  const more = page.getByTestId('dlg-more');
  await expect(more).toHaveCount(0);                                          // the first window has its own answers
  await page.getByTestId('dlg-look').click();
  await expect(page.getByTestId('dialogue-text')).toContainText('поблёскивает склянка');
  await expect(more).toHaveText('Продолжить взаимодействие');
  expect((await more.boundingBox())!.y, 'going on leads, the author\'s answers follow').toBeLessThan((await page.getByTestId('dlg-map').boundingBox())!.y);
  await shot(page, 'u1-solo-go-on');
  await more.click();
  await expect(page.getByTestId('dialogue-text')).toContainText('стеклянным глазом');
  await expect(page.getByTestId('dlg-look')).toBeDisabled();                  // done: closed, with the reason under it
  await expect(page.getByTestId('dlg-reason-look')).toBeVisible();
  await page.getByTestId('dlg-gear').click();
  await expect(page.getByTestId('dialogue-text')).toContainText('выходит из зажима');
  expect(((await viewOf(request, pid)).view as unknown as { me: { inventory: string[] } }).me.inventory.filter((i) => i === POTION)).toHaveLength(1);

  // S4: a break in the middle of the talk: it is open again, and the three lines are told once
  await menuSave(page);
  await page.getByTestId('continue').click();
  await page.getByTestId('continue-pc').click();
  const recap = page.getByTestId('recap');
  await expect(recap).toBeVisible();
  await expect(page.getByTestId('dialogue-text')).toContainText('выходит из зажима');
  await expect(page.getByTestId('recap-place')).toHaveText(/Двор мастерской · раунд 1/);
  await expect(page.getByTestId('recap-last')).toHaveAttribute('data-decision', '1');
  await expect(page.getByTestId('recap-last')).toContainText('Вынуть склянку из-под крыла');
  await expect(page.getByTestId('recap-goal')).toHaveText(/^Разобраться с вороном talk\d+$/);        // §3: named; its hint (the next clue) stays on the quest card
  await expect(page.getByTestId('beat-card')).toHaveCount(0);                 // one card about the past, not two
  await expect(page.getByTestId('dialogue-text')).toBeInViewport({ ratio: 1 });   // and the talk itself is on the same screen
  await expect(more).toBeInViewport({ ratio: 0.5 });
  await shot(page, 's4-solo-recap');
  await page.reload();
  await expect(recap).toBeVisible();                                          // not read yet: a reload keeps it
  await page.getByTestId('recap-close').click();
  await expect(recap).toHaveCount(0);
  await page.reload();
  await expect(page.getByTestId('dialogue')).toBeVisible();
  await expect(recap).toHaveCount(0);                                         // read once
  await openSection(page, 'journal');
  await expect(page.getByTestId('pp-screen-journal').getByTestId('recap-last')).toContainText('Вынуть склянку');   // still in the journal
  await page.getByTestId('ptab-map').click();

  // another break: the player's own first action puts it away
  await menuSave(page);
  await page.getByTestId('continue').click();
  await page.getByTestId('continue-pc').click();
  await expect(recap).toBeVisible();
  await more.click();
  await expect(recap).toHaveCount(0);
  // U3: what comes of a risky answer is the result of its roll: it is read when the dice land, not before them
  const early = page.evaluate(() => new Promise<boolean>((done) => {
    let thrown = false;
    const look = () => {
      const phase = document.querySelector<HTMLElement>('[data-testid="field-roll"]')?.dataset.phase;
      thrown ||= phase === 'tumble';
      if (/поддаётся|заклинило/.test(document.querySelector('[data-testid="dialogue-text"]')?.textContent ?? '')) done(!thrown || phase === 'tumble');
      else requestAnimationFrame(look);
    };
    look();
  }));
  await page.getByTestId('dlg-force').click();                                // the check spends the turn: later, not «no way back»
  await expect(page.getByTestId('dialogue-text')).toContainText(/поддаётся|заклинило/);
  expect(await early, 'the outcome is told before its dice land').toBe(false);
  await expect(more).toHaveCount(0);
  await page.getByTestId('dlg-map').click();
  await expect(page.getByTestId('dialogue')).toHaveCount(0);
});

test('U3: on a phone the other side answers a risky line when the dice in hand have landed, not before', async ({ page: pc, browser, request }) => {
  test.setTimeout(120_000);
  const camp = await publishTalk(request, 'hand');
  const { pid, phones } = await phoneGame(browser, pc, camp.id);
  const p = phones[0].page, npc = await npcOf(request, pid);
  await tapCell(p.getByTestId('board'), npc.pos.x, npc.pos.y);
  await p.getByTestId(`act-talk-${npc.id}`).tap();
  for (const k of ['dlg-look', 'dlg-more', 'dlg-gear', 'dlg-more']) await p.getByTestId(k).tap();
  // over a home network the push with the news may well overtake the answer to the command itself
  await p.route('**/commands', async (r) => {
    const answer = await r.fetch();
    await new Promise((ok) => setTimeout(ok, 400));
    await r.fulfill({ response: answer });
  });
  const seen = p.evaluate(() => new Promise<{ rolled: boolean; early: boolean }>((done) => {
    let rolled = false, early = false;
    const look = () => {
      const rolling = !!document.querySelector('[data-testid="roll-dice"][data-rolling="1"]');
      const told = /поддаётся|заклинило/.test(document.querySelector('[data-testid="dialogue-text"]')?.textContent ?? '');
      rolled ||= rolling;
      early ||= told && rolling;
      if (told && !rolling) done({ rolled, early });
      else requestAnimationFrame(look);
    };
    look();
  }));
  await p.getByTestId('dlg-force').tap();
  expect(await seen).toEqual({ rolled: true, early: false });
  await Promise.all(phones.map((x) => x.ctx.close()));
});

test('U3: the last roll beside the shared map shows the dice of that very roll, one after another', async ({ page: pc, browser, request }) => {
  test.setTimeout(150_000);
  const camp = await publishCampaign(request, 'lastroll', { twoEnemies: true });
  const { pid, phones } = await phoneGame(browser, pc, camp.id);
  const keys: Record<string, string> = { h1: await tokenOf(phones[0].page), h2: await tokenOf(phones[1].page) };
  type Entry = { seq: number; kind: string; data: { faces?: number[]; total?: number } };
  const log: Entry[] = [];
  const send = async (hero: string, type: string, payload: Record<string, unknown> = {}) => {
    const headers = { Authorization: `Bearer ${keys[hero]}` };
    const r = await request.post(`/api/v2/play/${pid}/commands`, { headers, data: { command_id: `${type}${Date.now()}${Math.random()}`.replace('.', '').slice(0, 60), type,
      expected_revision: (await viewOf(request, pid, keys[hero])).revision, payload: { hero, ...payload } } });
    const b = await r.json() as { status: string; log?: Entry[] };
    expect(b.status, JSON.stringify(b)).toBe('committed');
    log.push(...(b.log ?? []));
  };
  await pc.evaluate(() => {
    const w = window as unknown as { __last: Record<string, string> };
    w.__last = {};
    const look = () => {
      const c = document.querySelector<HTMLElement>('[data-testid="last-check"]');
      if (c) w.__last[c.dataset.seq!] = `${[...c.querySelectorAll('[data-testid="roll-dice"] svg')].map((d) => d.getAttribute('aria-label')).join('+')}=${c.querySelector('[data-testid="roll-total"]')!.textContent}`;
      requestAnimationFrame(look);
    };
    look();
  });
  const checks = () => log.filter((e) => e.kind === 'check');
  const near = (a: { x: number; y: number }, b: { x: number; y: number }) => Math.max(Math.abs(a.x - b.x), Math.abs(a.y - b.y));
  type V = { turn: { active: string }; legal_moves?: [number, number][]; heroes: { id: string; pos: { x: number; y: number } }[]; enemies: Foe[]; actions?: { characters?: Record<string, { type: string; available: boolean }[]> } };
  for (let i = 0; i < 24 && checks().length < 5; i++) {
    const hero = ((await viewOf(request, pid)).view as unknown as V).turn.active;
    const look = async () => (await viewOf(request, pid, keys[hero])).view as unknown as V;
    const strike = async (v: V) => {
      const foe = v.enemies.find((e) => e.alive && (v.actions?.characters?.[e.id] ?? []).some((a) => a.type === 'attack' && a.available));
      if (foe) await send(hero, 'attack', { target: foe.id });
      return !!foe;
    };
    const v = await look(), at = v.heroes.find((h) => h.id === hero)!.pos, foe = v.enemies.find((e) => e.alive);
    if (!foe || await strike(v)) continue;
    const step = (v.legal_moves ?? []).map(([x, y]) => ({ x, y })).sort((a, b) => near(a, foe.pos) - near(b, foe.pos))[0];
    if (step && near(step, foe.pos) < near(at, foe.pos)) { await send(hero, 'move', step); if (await strike(await look())) continue; }
    if (((await viewOf(request, pid)).view as unknown as V).turn.active === hero) await send(hero, 'end_turn');
  }
  const rolls = checks();
  expect(rolls.length, 'a series of rolls').toBeGreaterThanOrEqual(3);
  await expect(pc.getByTestId('last-check')).toHaveAttribute('data-seq', String(rolls[rolls.length - 1].seq), { timeout: 40_000 });
  const seen = await pc.evaluate(() => (window as unknown as { __last: Record<string, string> }).__last);
  expect(Object.keys(seen).length, 'the card went along with the series').toBeGreaterThanOrEqual(2);
  for (const [seq, shown] of Object.entries(seen)) {
    const e = rolls.find((r) => String(r.seq) === seq)!;
    expect(shown, `roll ${seq}`).toBe(`${e.data.faces!.join('+')}=${e.data.total}`);
  }
  await Promise.all(phones.map((x) => x.ctx.close()));
});

test('U1, U5, U6: two phones — one answers, the other listens without buttons; the listener folds the sheet and it stays folded', async ({ page: pc, browser, request }) => {
  test.setTimeout(120_000);
  const camp = await publishTalk(request, 'pair');
  const { pid, phones: [p1, p2] } = await phoneGame(browser, pc, camp.id);
  await p2.page.setViewportSize({ width: 360, height: 640 });
  const npc = await npcOf(request, pid);
  await tapCell(p1.page.getByTestId('board'), npc.pos.x, npc.pos.y);
  await p1.page.getByTestId(`act-talk-${npc.id}`).tap();
  await expect(p1.page.getByTestId('dlg-look')).toBeEnabled();
  // the companion hears the same words and sees who answers, with nothing to press
  await expect(p2.page.getByTestId('phone-turn')).toContainText('Выбирает Ария');
  await expect(p2.page.getByTestId('dialogue-text')).toContainText('стеклянным глазом');
  await expect(p2.page.getByTestId('dialogue-listen')).toHaveText('Отвечает Ария. Вы слушаете.');
  await expect(p2.page.getByTestId('dlg-heard-look')).toContainText('Осмотреть крыло');
  await expect(p2.page.getByTestId('dialogue').getByRole('button')).toHaveCount(0);
  await shot(p2.page, 'u5-listener-360x640');
  await shot(p1.page, 'u5-speaker');

  // U6: folded by the listener the map is free, the touches reach it, and the next words do not push it open
  const dock = p2.page.getByTestId('pp-dock');
  await p2.page.getByTestId('pp-sheet-handle').tap();
  await expect(dock).toHaveAttribute('data-sheet', 'min');
  expect((await dock.boundingBox())!.height).toBeLessThanOrEqual(46);
  await shot(p2.page, 'u6-listener-folded-360x640');
  await p1.page.getByTestId('dlg-look').tap();
  await expect(p1.page.getByTestId('dlg-more')).toBeVisible();
  await expect.poll(async () => ((await viewOf(request, pid)).view as unknown as { world: { dialogue: { text: string } } }).world.dialogue.text).toContain('склянка');
  await p2.page.waitForTimeout(700);
  await expect(dock).toHaveAttribute('data-sheet', 'min');
  await p2.page.getByTestId('pp-sheet-handle').tap();
  await expect(p2.page.getByTestId('dialogue-text')).toContainText('поблёскивает склянка');   // the same line of the talk
  await expect(p2.page.getByTestId('dlg-more')).toHaveCount(0);

  // the speaker looks at the map: folded at once, one tap leads back to the same line
  await p1.page.getByTestId('pp-event-map').tap();
  await expect(p1.page.getByTestId('pp-dock')).toHaveAttribute('data-sheet', 'min');
  await expect(p1.page.getByTestId('board')).toBeVisible();
  const at = await heroAt(request, pid);
  await tapCell(p1.page.getByTestId('board'), 3, 0);                          // the talk is on: a look, never a step
  await expect(p1.page.getByTestId('act-move')).toHaveCount(0);
  expect(await heroAt(request, pid)).toEqual(at);
  await shot(p1.page, 'u6-speaker-peek');
  await p1.page.getByTestId('pp-event-back').tap();
  await expect(p1.page.getByTestId('dialogue-text')).toContainText('поблёскивает склянка');
  await p1.page.getByTestId('dlg-leave').tap();
  for (const p of [p1, p2]) await expect(p.page.getByTestId('dialogue')).toHaveCount(0);
  await Promise.all([p1.ctx.close(), p2.ctx.close()]);
});

test('U2: the newest result is the only card; the next action replaces it, a tab or a reload does not bring it back', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'uione', { maxHeroes: 1 });
  await page.setViewportSize({ width: 1366, height: 820 });
  const pid = await startSolo(page, camp.id);
  const board = page.getByTestId('board'), card = page.getByTestId('beat-card');
  await clickCell(board, 1, 1);
  await page.getByTestId('act-force-crate1').click();
  await expect(card).toBeVisible();
  await expect(card).toBeInViewport({ ratio: 1 });
  await expect(card.getByTestId('roll-next')).toHaveText('Понятно');
  const first = (await card.getAttribute('data-beat'))!;
  await page.reload();
  await expect(card).toHaveAttribute('data-beat', first);                     // not read yet: still the last word
  // not closed, simply played on: the card of the past is gone, and nothing else comes up from the past
  await moveTo(page, request, pid, 1, 0);
  await expect(card).toHaveCount(0);
  await openSection(page, 'journal');
  await expect(page.getByTestId('log')).toContainText(/ящик/i);               // the journal keeps it
  await page.getByTestId('ptab-map').click();
  await expect(card).toHaveCount(0);
  await page.reload();
  await expect(page.getByTestId('pp-dock')).toBeVisible();
  await expect(card).toHaveCount(0);
});

test('U2: the answers of two enemies are read whole under the own result, on the smallest computer screen too', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'uianswer', { twoEnemies: true, maxHeroes: 1 });
  await page.setViewportSize({ width: 1280, height: 720 });
  const pid = await startSolo(page, camp.id, 'Ирма', 'hero_template.berserker.raging');
  await page.getByTestId(`combat-card-${(await foesOf(request, pid))[0].id}`).click();
  await page.getByTestId('pp-attack').click();
  const card = page.getByTestId('beat-card');
  await expect(card.getByTestId('beat-line')).toHaveCount(2, { timeout: 15_000 });
  for (const [w, h] of [[1280, 720], [1366, 820], [1920, 1080]] as const) {
    await page.setViewportSize({ width: w, height: h });
    // nothing of the card is under the edge of its scrolling area: no answer has to be looked for
    await expect.poll(() => card.evaluate((c) => {
      const box = c.getBoundingClientRect(), area = c.closest('.pp-dock')!.getBoundingClientRect();
      return box.top >= area.top - 1 && box.bottom <= area.bottom + 1;
    }), { message: `${w}×${h}` }).toBe(true);
    await shot(page, `u2-two-answers-${w}x${h}`);
  }
});

test('U4, U7, U8, U9: both enemies on one screen, the attack in the bottom bar with its reason, a lost target is never swapped', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'uifight', { twoEnemies: true, maxHeroes: 1 });
  await page.setViewportSize({ width: 1366, height: 820 });
  const pid = await startSolo(page, camp.id, 'Ирма', 'hero_template.berserker.raging');
  await expect(page.getByTestId('combat-cards')).toHaveAttribute('data-count', '2');
  const [A, B] = await foesOf(request, pid);
  for (const e of [A, B]) {
    const c = page.getByTestId(`combat-card-${e.id}`);
    await expect(c).toBeInViewport({ ratio: 1 });
    // the portrait has a band of its own: never over the name, the health or the choice
    const lap = await c.evaluate((el) => {
      const pic = el.querySelector('.cb-pic')!.getBoundingClientRect();
      return [...el.querySelectorAll('.cb-name, .cb-hp, .cb-avail')].filter((x) => { const r = x.getBoundingClientRect(); return r.height > 0 && r.top < pic.bottom - 0.5 && r.bottom > pic.top + 0.5; }).length;
    });
    expect(lap, `${e.id}: the portrait covers nothing`).toBe(0);
  }
  const strike = page.getByTestId('pp-attack');
  await expect(strike).toBeInViewport({ ratio: 1 });
  await expect(strike).toBeDisabled();
  await expect(page.getByTestId('pp-attack-why')).toHaveText('Сначала выберите врага на карте');
  await mapIsFree(page.getByTestId('board'), await movesOf(request, pid), '1366×820');
  await shot(page, 'u4-two-enemies-1366x820');

  // U9: too far for the ability — said before the tap, with the way to it when there is one
  await page.getByTestId(`combat-card-${A.id}`).click();
  await expect(strike).toContainText(/Атаковать/);
  await expect(page.locator('[data-testid^="ability-reason-"], [data-testid^="ability-"][data-approach]').first()).toBeVisible();
  const turn = async () => (await viewOf(request, pid)).view.turn as { acted?: boolean; active: string };
  expect((await turn()).acted ?? false).toBe(false);                          // choosing never strikes
  await shot(page, 'u9-chosen-1366x820');

  // hold on, the target falls or leaves: the choice is lost with words, the other one is never taken instead
  await page.getByTestId('combat-hold').check();
  await strike.click();
  await expect(page.getByTestId('beat-card')).toBeVisible();
  for (let i = 0; i < 14; i++) {
    const v = await viewOf(request, pid);
    if (v.status !== 'active' || (v.view as { outcome?: string }).outcome) break;
    const alive = (await foesOf(request, pid)).map((e) => e.id);
    if (!alive.includes(A.id)) {
      const other = page.getByTestId(`combat-card-${B.id}`);
      if (alive.includes(B.id)) {
        await expect(other).toHaveAttribute('data-selected', '0');
        await expect(strike).toBeDisabled();
        await expect(page.getByTestId('combat-hold-note')).toHaveAttribute('data-note', 'lost');
        await shot(page, 'u8-lost-not-swapped');
      }
      break;
    }
    await expect(page.getByTestId('phone-turn')).toHaveAttribute('data-state', /mine|outcome/, { timeout: 15_000 });
    if (await page.getByTestId('phone-turn').getAttribute('data-state') === 'outcome') break;
    if (!(await strike.isEnabled())) await page.getByTestId(`combat-card-${A.id}`).click();
    const before = v.revision;
    await strike.click();
    await expect.poll(async () => (await viewOf(request, pid)).revision).toBeGreaterThan(before);
  }
});

test('U7: the personal map keeps the reachable cells and the camera free at every size', async ({ page: pc, browser, request }) => {
  test.setTimeout(120_000);
  const camp = await publishCampaign(request, 'uimap', { enemy: true });
  const { pid, phones: [p1, p2] } = await phoneGame(browser, pc, camp.id);
  const p = p1.page, board = p.getByTestId('board');
  for (const [w, h] of [[360, 640], [390, 844], [844, 390]] as const) {
    await p.setViewportSize({ width: w, height: h });
    const handle = p.getByTestId('pp-sheet-handle');
    if (await handle.getAttribute('aria-expanded') === 'true') await handle.tap();
    await p.waitForTimeout(400);
    await mapIsFree(board, await movesOf(request, pid), `${w}×${h}`);
    await expect(p.getByTestId('pp-attack')).toBeInViewport({ ratio: 1 });
    await expect(p.getByTestId('end-turn')).toBeInViewport({ ratio: 1 });
    expect(await p.evaluate(() => document.documentElement.scrollWidth - innerWidth), `${w}×${h}: no sideways scroll`).toBeLessThanOrEqual(1);
    await shot(p, `u7-map-${w}x${h}`);
  }
  // zoomed in by the player: another hero's move or a new round in the same scene leaves the camera where it is
  await p.setViewportSize({ width: 390, height: 844 });
  await p.getByRole('button', { name: /Приблизить/ }).tap();
  await p.waitForTimeout(300);
  const cam = () => board.evaluate((b) => ['data-z', 'data-ox', 'data-oy'].map((a) => b.getAttribute(a)).join('|'));
  const before = await cam();
  await p.getByTestId('end-turn').tap();
  await expect(p2.page.getByTestId('phone-turn')).toHaveAttribute('data-state', 'mine', { timeout: 20_000 });
  await p.waitForTimeout(400);
  expect(await cam(), 'the camera stays with the player').toBe(before);
  await Promise.all([p1.ctx.close(), p2.ctx.close()]);
});

const LONG_LINE = 'У костров слуги ищут туфлю. Плясуны хромают через одного. Чёрный пускает на запах полыни. Но к помосту идут только за тем, '
  + 'кто за них поручится, а поручителя ищут у крайнего стола, пока не догорела третья свеча.';

/** The last story line stays at three lines so the map keeps its room; a longer one opens whole where it stands. */
async function readsWhole(p: Page, label: string, tap: boolean) {
  const text = p.getByTestId('pp-scene-text'), more = p.getByTestId('pp-scene-more');
  const cut = () => text.evaluate((e) => e.scrollHeight > e.clientHeight + 2);
  await expect(text).toHaveText(LONG_LINE);
  expect(await cut(), `${label}: three lines at first`).toBe(true);
  await expect(more, `${label}: the line says that it goes on`).toHaveAttribute('aria-expanded', 'false');
  const box = text.locator('..'), at = { position: { x: 90, y: 20 } };       // the text itself is the target, not only the small words under it
  const press = () => (tap ? box.tap(at) : box.click(at));
  await press();
  await expect(more).toHaveAttribute('aria-expanded', 'true');
  expect(await cut(), `${label}: the whole text`).toBe(false);
  await expect(p.getByTestId('end-turn')).toBeInViewport({ ratio: 1 });
  expect(await p.evaluate(() => document.documentElement.scrollWidth - innerWidth), `${label}: no sideways scroll`).toBeLessThanOrEqual(1);
  await shot(p, `u11-line-${label}`);
  await press();
  await expect(more).toHaveAttribute('aria-expanded', 'false');
  expect(await cut(), `${label}: folded again`).toBe(true);
}

test('U11: the last story line opens whole on the phone', async ({ page: pc, browser, request }) => {
  test.setTimeout(120_000);
  const camp = await publishCampaign(request, 'longline', { opening: LONG_LINE });
  const { phones: [p1, p2] } = await phoneGame(browser, pc, camp.id);
  for (const p of [p1, p2]) await p.page.getByTestId('pause-ack').tap();
  const p = p1.page;
  for (const [w, h] of [[360, 640], [390, 844]] as const) {
    await p.setViewportSize({ width: w, height: h });
    await readsWhole(p, `${w}x${h}`, true);
  }
  await p.setViewportSize({ width: 844, height: 390 });          // sideways the whole line fits, so there is nothing to open
  await expect(p.getByTestId('pp-scene-more')).toHaveCount(0);
  expect(await p.getByTestId('pp-scene-text').evaluate((e) => e.scrollHeight > e.clientHeight + 2)).toBe(false);
  await Promise.all([p1.ctx.close(), p2.ctx.close()]);
});

test('U11: the last story line opens whole beside the map on the computer', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'longpc', { opening: LONG_LINE, maxHeroes: 1 });
  await startSolo(page, camp.id);
  await page.getByTestId('pause-ack').click();
  for (const [w, h] of [[1280, 720], [1366, 820]] as const) {
    await page.setViewportSize({ width: w, height: h });
    await readsWhole(page, `pc-${w}x${h}`, false);
  }
});

test('U7: every fighter of a small fight stands whole in the strip over the personal map', async ({ page: pc, browser, request }) => {
  test.setTimeout(120_000);
  const camp = await publishCampaign(request, 'strip', { twoEnemies: true });
  const { phones: [p1, p2] } = await phoneGame(browser, pc, camp.id);
  const p = p1.page, strip = p.getByTestId('combat-order');
  for (const [w, h] of [[360, 640], [390, 844], [844, 390]] as const) {
    await p.setViewportSize({ width: w, height: h });
    await expect(strip.locator('li')).toHaveCount(4);
    await expect.poll(() => strip.evaluate((s) => {
      const r = s.getBoundingClientRect();
      return [...s.querySelectorAll('li')].filter((l) => { const b = l.getBoundingClientRect(); return b.left < r.left - 1 || b.right > r.right + 1; }).map((l) => l.textContent);
    }), { message: `${w}×${h}: fighters out of the strip` }).toEqual([]);
    const now = strip.locator('li.now .co-name');
    expect(await now.evaluate((e) => e.scrollWidth <= e.clientWidth), `${w}×${h}: the name of the one whose turn it is`).toBe(true);
    await shot(p, `u7-strip-${w}x${h}`);
  }
  await Promise.all([p1.ctx.close(), p2.ctx.close()]);
});

test('S2, U5: the private talk of a lost phone is answered and ended where its hero is played — at the Game Master\'s computer', async ({ page: pc, browser, request }) => {
  test.setTimeout(120_000);
  const camp = await publishTalk(request, 'priv');
  const { pid, phones } = await phoneGame(browser, pc, camp.id, 'gm');
  const h1 = await tokenOf(phones[0].page);
  const seen = await viewOf(request, pid, h1);
  const talk = await request.post(`/api/v2/play/${pid}/commands`, { headers: { Authorization: `Bearer ${h1}` },
    data: { command_id: `priv${Date.now()}`, type: 'dialogue_start', expected_revision: seen.revision, payload: { hero: 'h1', npc: (await npcOf(request, pid)).id, private: true } } });
  expect((await talk.json()).status).toBe('committed');
  await expect(pc.getByTestId('dialogue')).toBeVisible();
  await expect(pc.getByTestId('dlg-leave')).toHaveCount(0);           // the talk of a phone stays the phone's
  await pc.getByTestId('open-menu').click();
  await pc.getByTestId('session-save').click();
  await expect(pc.getByTestId('main-menu')).toBeVisible();
  await Promise.all(phones.map((p) => p.ctx.close()));
  await pc.getByTestId('continue').click();
  await pc.getByTestId('continue-phones-again').click();
  await pc.getByTestId('lobby-start').click();                        // nobody took the hero: the Game Master plays it
  await expect(pc.getByTestId('gm-screen')).toBeVisible();
  await shot(pc, 'u5-gm-private');
  await pc.getByTestId('dlg-look').click();
  await expect(pc.getByTestId('dialogue-text')).toContainText('склянка');
  await pc.getByTestId('dlg-leave').click();
  await expect(pc.getByTestId('dialogue')).toHaveCount(0);
  await pc.getByTestId('end-turn').click();                           // the party goes on
  await expect.poll(async () => ((await viewOf(request, pid)).view as unknown as { turn: { active: string } }).turn.active).toBe('h2');
});
