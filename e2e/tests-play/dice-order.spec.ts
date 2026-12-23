import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { publishCampaign, viewOf } from './helpers';

/**
 * U3: the public dice of a fight against TWO enemies of one name, on the real screens with the real engine. The owner's
 * impression was «the enemy's strike seems to come first»: the order of the dice was right, but a player who struck
 * again was still shown the strikes of the round before, while health and results ran ahead of the dice. Here a film of
 * every painted frame is compared with the server's own log:
 * - every public roll once, in the server's order, big or as a line readable for 3 s; the player's new blow is on the
 *   map at once, whatever was still waiting; each roll names its round, who rolls and against whom;
 * - the hero's health never runs ahead of the roll that changed it;
 * - a story text and the end of the game come after the dice that led to them, the player's answer is not held back;
 *   the author's words about a check on the result card come with its verdict, not before it;
 * - a broken connection loses and repeats nothing; the current roll is never cut off on a low field.
 */
const P = '/api/v2/play';
interface Entry { seq: number; kind: string; audience?: string; data: Record<string, unknown> }
interface Frame { t: number; card: number | null; phase: string | null; lines: number[]; hp: number | null; text: boolean; said: boolean }
interface Shown { seq: number; from: number; landed: number; gone: number; times: number }

async function game(request: APIRequestContext, tag: string, opts: { narrative?: boolean; death?: 'lenient' | 'permadeath'; thing?: string } = {}) {
  const death = opts.death ?? 'lenient';
  // `thing`: an object of the test's own on the first enemy's cell instead of the fight
  const camp = await publishCampaign(request, tag, { ...(opts.thing ? { enemy: true, enemyRef: opts.thing } : { twoEnemies: true }), maxHeroes: 1, narrative: opts.narrative, deathModes: [death] });
  const lb = await (await request.post(`${P}/lobbies`, { data: { campaign_id: camp.id, version: 1, mode: 'solo',
    settings: { hero_count: 1, dice_mode: 'digital', death_mode: death, display: true, figures: 'virtual' } } })).json();
  const pid = lb.playthrough_id as string;
  expect((await request.post(`${P}/${pid}/seats/h1/claim`)).status()).toBe(200);
  expect((await request.put(`${P}/${pid}/seats/h1/hero`, { data: { template_id: 'hero_template.berserker.raging', name: 'Борн' } })).status()).toBe(200);
  expect((await request.post(`${P}/${pid}/seats/h1/ready`, { data: { ready: true } })).status()).toBe(200);
  expect((await request.post(`${P}/${pid}/start`)).status()).toBe(200);
  const log: Entry[] = [];
  const cmd = async (type: string, payload: Record<string, unknown>) => {
    const rev = (await viewOf(request, pid)).revision;
    const r = await request.post(`${P}/${pid}/commands`, { data: { command_id: `${type}${Date.now()}${Math.random()}`.replace('.', '').slice(0, 60), type, expected_revision: rev, payload } });
    const b = await r.json() as { status: string; log?: Entry[] };
    expect(b.status, JSON.stringify(b)).toBe('committed');
    log.push(...(b.log ?? []));
    return { at: Date.now(), checks: checksOf(b.log ?? []) };
  };
  type V = { outcome: string | null; enemies: { id: string; alive: boolean }[]; heroes: { hp: number }[]; actions_by_hero?: Record<string, { characters?: Record<string, { type: string; available: boolean }[]> }> };
  const view = async () => (await viewOf(request, pid)).view as unknown as V;
  /** The hero strikes whom it can reach (the enemies answer in the same server answer), else waits for them. */
  const strike = async () => {
    const v = await view(), can = v.actions_by_hero?.h1?.characters ?? {};
    const foe = v.enemies.find((e) => e.alive && (can[e.id] ?? []).some((a) => a.type === 'attack' && a.available));
    return foe ? cmd('attack', { hero: 'h1', target: foe.id }) : cmd('end_turn', { hero: 'h1' });
  };
  return { pid, log, cmd, view, strike };
}
const checksOf = (log: Entry[]) => log.filter((e) => e.kind === 'check' && (e.audience ?? 'all') === 'all').map((e) => e.seq);

/** Films the page: what stands on the shared map in every painted frame (only changes are kept). */
async function film(page: Page, id: string) {
  await page.evaluate((testId) => {
    const w = window as unknown as { __film: unknown[] };
    w.__film = [];
    let last = '';
    const tick = () => {
      const card = document.querySelector<HTMLElement>(`[data-testid="${testId}"][data-seq]`);
      const hp = /(\d+)\s*\//.exec(document.querySelector('[data-testid="hero-hp"]')?.textContent ?? '');
      const f = { card: card ? Number(card.dataset.seq) : null, phase: card?.dataset.phase ?? null,
        lines: [...document.querySelectorAll<HTMLElement>(`[data-testid="${testId}-past"]`)].map((e) => Number(e.dataset.seq)),
        hp: hp ? Number(hp[1]) : null, text: !!document.querySelector(`[data-testid="${testId.replace(/-roll$/, '-event')}"]`),
        said: !!document.querySelector('[data-testid="narrative-text"]') };
      const k = JSON.stringify(f);
      if (k !== last) { last = k; w.__film.push({ t: performance.timeOrigin + performance.now(), ...f }); }
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }, id);
}
const frames = (page: Page) => page.evaluate(() => (window as unknown as { __film: Frame[] }).__film);

/** Every roll of the film: when it appeared, when its result could be read, when it left. */
function read(fs: Frame[]): Shown[] {
  const out = new Map<number, Shown>();
  for (const f of fs) {
    const now = new Map<number, boolean>(f.lines.map((s) => [s, true]));
    if (f.card !== null) now.set(f.card, f.phase === 'settled');
    for (const [seq, landed] of now) {
      const s = out.get(seq) ?? { seq, from: f.t, landed: Infinity, gone: Infinity, times: 1 };
      if (s.gone !== Infinity) { s.gone = Infinity; s.times += 1; }
      if (landed && s.landed === Infinity) s.landed = f.t;
      out.set(seq, s);
    }
    for (const s of out.values()) if (s.gone === Infinity && !now.has(s.seq)) s.gone = f.t;
  }
  return [...out.values()].sort((a, b) => a.from - b.from || a.seq - b.seq);
}
const diceGone = (page: Page, id: string) => expect(page.locator(`[data-testid="${id}"], [data-testid="${id}-past"]`)).toHaveCount(0, { timeout: 40_000 });

test('U3: a second blow during the answer — the dice keep the server order, the new blow is on the map at once, health follows the dice', async ({ page, request }) => {
  const g = await game(request, 'diceord');
  await page.goto(`/game?playthrough=${g.pid}`);
  await expect(page.getByTestId('field-board')).toBeVisible();
  const hp0 = (await g.view()).heroes[0].hp;
  await film(page, 'field-roll');
  await g.cmd('move', { hero: 'h1', x: 3, y: 1 });
  const first = await g.strike();
  expect(first.checks.length, 'the hero and both enemies roll in one answer').toBeGreaterThanOrEqual(2);
  const card = page.getByTestId('field-roll');
  await expect(card).toHaveAttribute('data-phase', 'settled');
  // who, against whom and in which round — on the card itself, two enemies of one name are told apart
  await expect(card.getByTestId('field-roll-who')).toHaveText('Борн');
  await expect(card.getByTestId('field-roll-target')).toHaveText(/№[12]$/);
  await expect(page.getByTestId('field-roll-round').first()).toHaveText(/^Раунд \d+$/);
  await expect(page.locator('.board-fx-who')).not.toHaveCount(0);            // and on the figures
  await page.waitForTimeout(700);
  const second = await g.strike();                                           // the player does not wait for the enemies' dice
  await diceGone(page, 'field-roll');

  const fs = await frames(page), shown = read(fs), all = [...first.checks, ...second.checks];
  expect(shown.map((s) => s.seq), 'the server order, nothing lost').toEqual(all);
  expect(shown.map((s) => s.times), 'each once').toEqual(all.map(() => 1));
  for (const s of shown) expect(s.gone - s.landed, `roll ${s.seq} is readable`).toBeGreaterThan(2800);
  expect(shown.find((s) => s.seq === second.checks[0])!.from - second.at, 'the new blow does not queue behind the old round').toBeLessThan(2500);
  // health in every frame = what the landed dice have done so far, never more
  const landedAt = new Map(shown.map((s) => [s.seq, s.landed]));
  const damage = g.log.filter((e) => e.kind === 'damage' && e.data.target === 'h1');
  for (const f of fs) {
    if (f.hp === null) continue;
    const cut = all.find((q) => landedAt.get(q)! > f.t) ?? Infinity;
    const due = damage.filter((e) => e.seq < cut).reduce((n, e) => n - Number(e.data.amount), hp0);
    expect(f.hp, `health at the frame where roll ${cut} has not landed`).toBe(due);
  }
  expect(fs[fs.length - 1].hp, 'the damage is applied once').toBe((await g.view()).heroes[0].hp);
});

test('U3: a story text waits for the dice on the map; the player can answer it at once', async ({ page, request }) => {
  const g = await game(request, 'dicetext', { narrative: true });
  await page.goto(`/game?playthrough=${g.pid}`);
  await expect(page.getByTestId('field-board')).toBeVisible();
  await g.cmd('move', { hero: 'h1', x: 3, y: 1 });
  await film(page, 'field-roll');
  const blow = await g.strike();
  await page.waitForTimeout(900);
  const step = await g.cmd('move', { hero: 'h1', x: 2, y: 3 });              // into the place that tells its story
  await expect(page.getByTestId('pause-ack')).toBeVisible({ timeout: 1500 });
  expect(Date.now() - step.at, 'the answer is not held back by the dice').toBeLessThan(1500);
  await expect(page.getByTestId('field-event')).toBeVisible({ timeout: 15_000 });
  const fs = await frames(page), shown = read(fs);
  expect(shown.map((s) => s.seq), 'no roll is lost to the text').toEqual(blow.checks);
  const text = fs.find((f) => f.text)!.t;
  for (const s of shown) expect(text - s.landed, `roll ${s.seq} could be read before the text`).toBeGreaterThan(1800);
  // the same words in the panel beside the map: they may tell what the dice decided, so not before the last one has landed
  const said = fs.find((f) => f.said)!.t;
  for (const s of shown) expect(said, `the panel tells the story after roll ${s.seq} has landed`).toBeGreaterThanOrEqual(s.landed);
  expect(text - step.at, 'and the text does not wait long').toBeLessThan(6000);
});

test('U3: the author\'s words about a check come with its verdict, never ahead of the dice', async ({ page, request }) => {
  const thing = `play.obj.coffer${Date.now() % 1000000}`;
  const made = await request.post('/api/v2/library/definitions', { data: { definition: { id: thing, name: `Кофр ${thing.slice(-6)}`, flavor: 'Тяжёлый кофр.', kind: 'world_object', subtype: 'container',
    states: ['locked', 'open'], initial_state: 'locked', interactions: [{ action: 'pick_lock', from_states: ['locked'], check: { stat: 'dexterity', difficulty: 'normal' }, to_state: 'open',
      text: 'Замок щёлкает.', fail_text: 'Пальцы соскальзывают.' }] } } });
  expect(made.status(), await made.text()).toBe(201);
  const g = await game(request, 'dicewords', { thing });
  await page.goto(`/game?playthrough=${g.pid}`);
  await expect(page.getByTestId('field-board')).toBeVisible();
  await g.cmd('move', { hero: 'h1', x: 3, y: 1 });
  const box = (await viewOf(request, g.pid)).view as unknown as { objects: { id: string; name: string }[] };
  await page.evaluate(() => {
    const w = window as unknown as { __words: string[] };
    w.__words = [];
    const seen = (e?: Element | null) => (e && e.getClientRects().length > 0 ? 1 : 0);
    const tick = () => {
      const card = document.querySelector('[data-testid="beat-card"]');
      const k = card ? `${seen(card.querySelector('[data-testid="last-check-result"]'))}${seen(card.querySelector('[data-testid="beat-text"]'))}` : '';
      if (k !== w.__words[w.__words.length - 1]) w.__words.push(k);
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
  await g.cmd('interact', { hero: 'h1', object: box.objects.find((o) => o.name.startsWith('Кофр'))!.id, action: 'pick_lock' });
  await expect(page.getByTestId('field-roll')).toHaveAttribute('data-phase', 'settled');
  await expect(page.getByTestId('beat-text')).toBeVisible();
  // verdict + words in every painted frame of the card: neither, then both
  expect((await page.evaluate(() => (window as unknown as { __words: string[] }).__words)).filter(Boolean)).toEqual(['00', '11']);
});

test('U3, U2: one card for the whole answer — it tells an enemy\'s strike when its dice have landed on the map, not before', async ({ page, request }) => {
  const g = await game(request, 'dicecard');
  await page.goto(`/game?playthrough=${g.pid}`);
  await expect(page.getByTestId('field-board')).toBeVisible();
  await g.cmd('move', { hero: 'h1', x: 3, y: 1 });
  await page.evaluate(() => {
    const w = window as unknown as { __told: { landed: number[]; own: number[]; beats: number[] }[] };
    w.__told = [];
    const nums = (sel: string, key: string) => [...document.querySelectorAll<HTMLElement>(sel)].map((e) => Number(e.dataset[key]));
    const tick = () => {
      const f = { landed: nums('[data-testid="field-roll"][data-phase="settled"], [data-testid="field-roll-past"]', 'seq'),
        own: nums('[data-testid="beat-card"] [data-testid="roll-result"]:has([data-testid="last-check-result"])', 'seq'),
        beats: nums('[data-testid="beat-card"] [data-testid="beat-line"]:has([data-testid="beat-line-roll"])', 'beat') };
      if (JSON.stringify(f) !== JSON.stringify(w.__told[w.__told.length - 1])) w.__told.push(f);
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
  const blow = await g.strike();
  expect(blow.checks.length, 'the hero and the enemies roll in one answer').toBeGreaterThanOrEqual(2);
  const rolls = page.getByTestId('beat-line-roll');
  await expect(rolls).toHaveCount(blow.checks.length - 1, { timeout: 20_000 });
  await diceGone(page, 'field-roll');
  await expect(rolls).toHaveCount(blow.checks.length - 1);                   // the card stays: the last word until the next action
  const landed = new Set<number>(), told: number[] = [];
  for (const f of await page.evaluate(() => (window as unknown as { __told: { landed: number[]; own: number[]; beats: number[] }[] }).__told)) {
    f.landed.forEach((s) => landed.add(s));
    // a line is named by the first entry of its beat: its check is the next one of the answer
    for (const s of [...f.own, ...f.beats.map((b) => blow.checks.find((c) => c > b)!)]) {
      if (!told.includes(s)) told.push(s);
      expect([...landed], `the card tells roll ${s}`).toContain(s);
    }
  }
  expect(told, 'in the order of the server').toEqual(blow.checks);
});

test('U3: the blow that ends the game is shown before the end, on the map and in the panel', async ({ page, request }) => {
  test.setTimeout(240_000);
  const g = await game(request, 'dicefall', { death: 'permadeath' });
  await g.cmd('move', { hero: 'h1', x: 3, y: 1 });
  // two enemies take at most 12 in a round (3 each, twice that on an all-max roll): the end comes with the page open
  while ((await g.view()).heroes[0].hp > 12) await g.cmd('end_turn', { hero: 'h1' });
  await page.goto(`/game?playthrough=${g.pid}`);
  await expect(page.getByTestId('field-board')).toBeVisible();
  await film(page, 'field-roll');
  let last = { at: 0, checks: [] as number[] };
  for (let i = 0; i < 40 && !(await g.view()).outcome; i++) {
    await diceGone(page, 'field-roll');
    last = await g.cmd('end_turn', { hero: 'h1' });
  }
  expect(last.checks.length).toBeGreaterThan(0);
  await expect(page.getByTestId('outcome-card')).toHaveCount(0);              // the last dice are still rolling: nobody says it is over
  await expect(page.getByTestId('field-event')).toBeVisible({ timeout: 15_000 });
  await expect(page.getByTestId('outcome-card')).toBeVisible();
  const fs = await frames(page), shown = read(fs).filter((s) => last.checks.includes(s.seq));
  expect(shown.map((s) => s.seq)).toEqual(last.checks);
  const end = fs.find((f) => f.text)!.t;
  for (const s of shown) expect(end - s.landed).toBeGreaterThan(1800);
  expect(fs[fs.length - 1].hp).toBe(0);
});

test('U3: the connection breaks in the middle of the series — nothing is lost, nothing comes twice (table window)', async ({ page, request }) => {
  await page.addInitScript(() => {
    const w = window as unknown as { __ws: WebSocket[] };
    w.__ws = [];
    const WS = window.WebSocket;
    window.WebSocket = class extends WS { constructor(...a: ConstructorParameters<typeof WebSocket>) { super(...a); w.__ws.push(this); } };
  });
  const g = await game(request, 'dicecut');
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto(`/table/${g.pid}`);
  await expect(page.getByTestId('table-board')).toBeVisible();
  await film(page, 'table-roll');
  await g.cmd('move', { hero: 'h1', x: 3, y: 1 });
  const a = await g.strike();
  await page.waitForTimeout(900);
  await page.evaluate(() => (window as unknown as { __ws: WebSocket[] }).__ws.forEach((s) => s.close()));
  const b = await g.strike();                                                // played while the table is away
  await expect.poll(async () => read(await frames(page)).length, { timeout: 40_000 }).toBe(a.checks.length + b.checks.length);
  await diceGone(page, 'table-roll');
  const shown = read(await frames(page));
  expect(shown.map((s) => s.seq)).toEqual([...a.checks, ...b.checks]);
  expect(new Set(shown.map((s) => s.times))).toEqual(new Set([1]));
});

test('U3: on a low field the current roll is whole, older lines give way; reduced motion shows the faces at once', async ({ page, request }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const g = await game(request, 'dicelow');
  await page.setViewportSize({ width: 844, height: 390 });
  await page.goto(`/game?playthrough=${g.pid}`);
  await expect(page.getByTestId('field-board')).toBeVisible();
  await film(page, 'field-roll');
  await g.cmd('move', { hero: 'h1', x: 3, y: 1 });
  for (let i = 0; i < 3; i++) await g.strike();                              // three exchanges without a pause: the fullest panel
  const card = page.getByTestId('field-roll');
  await expect(card).toBeVisible();
  for (let i = 0; i < 12 && (await card.count()); i++) {
    const inside = await card.first().evaluate((el) => {
      const c = el.getBoundingClientRect(), f = el.closest('.pf')!.getBoundingClientRect();
      return c.top >= f.top - 1 && c.bottom <= f.bottom + 1 && c.left >= f.left - 1 && c.right <= f.right + 1;
    }).catch(() => true);
    expect(inside, 'the current roll lies inside the field').toBe(true);
    await page.waitForTimeout(400);
  }
  await diceGone(page, 'field-roll');
  const fs = await frames(page);
  expect(fs.filter((f) => f.phase === 'tumble'), 'no motion').toEqual([]);
  expect(read(fs).map((s) => s.seq)).toEqual(checksOf(g.log));
});
