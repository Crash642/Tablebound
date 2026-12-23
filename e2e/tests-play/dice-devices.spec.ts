import { expect, test, type APIRequestContext, type Browser, type Page } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';
import { openSection, publishCampaign, viewOf } from './helpers';
import { phoneGame } from './party';

/**
 * 0.3.3: one exchange of blows on several screens. A hero strikes from a phone, two enemies answer in the same server
 * answer; the shared map throws the dice one after another. For every roll the test films, on the shared map and on both
 * phones, when the roll appears, when its result can be read, when the health changes, when the journal has the line and
 * when the computer makes the sound. What an ENEMY's roll did may not be on a phone before its dice have landed on the
 * map — and a map that is closed, hidden, slow or lost never leaves a phone without the news.
 * Phones are Playwright emulation in one browser on one computer: one clock, no real network.
 */
interface Entry { seq: number; kind: string; audience?: string; data: Record<string, unknown> }
type What = 'appears' | 'result' | 'hp' | 'journal' | 'sound';
interface Mark { t: number; what: string }
const FRAME = 50;                    // the films of different pages are taken frame by frame: a frame or two of difference is none

/** Notes the first time of everything the page shows (`roll:SEQ`, `result:SEQ`, `hp:ID:VALUE`, `journal:N`, `sfx:KIND`), and what goes and comes back. */
const FILM = () => {
  const w = window as unknown as { __marks: { t: number; what: string }[]; __again: string[] };
  w.__marks = []; w.__again = [];
  const seen = new Set<string>(), stood = new Set<string>(), health: Record<string, number> = {};
  let sounds = 0;
  const now = () => performance.timeOrigin + performance.now();
  const note = (what: string) => { if (!seen.has(what)) { seen.add(what); w.__marks.push({ t: now(), what }); } };
  const all = (sel: string) => [...document.querySelectorAll<HTMLElement>(sel)];
  const tick = () => {
    const cards = new Set<string>();
    for (const id of ['field-roll', 'table-roll']) {
      for (const c of all(`[data-testid="${id}"][data-seq], [data-testid="${id}-past"]`)) {
        cards.add(c.dataset.seq!);
        note(`roll:${c.dataset.seq}`);
        if (c.dataset.phase !== 'tumble') note(`result:${c.dataset.seq}`);
      }
    }
    for (const s of cards) if (seen.has(`gone:${s}`)) w.__again.push(s);
    for (const s of stood) if (!cards.has(s)) note(`gone:${s}`);
    stood.clear(); cards.forEach((s) => stood.add(s));
    for (const c of all('[data-testid="beat-card"] [data-testid="roll-result"]')) {
      note(`roll:${c.dataset.seq}`);
      if (c.querySelector('[data-testid="last-check-result"]')) note(`result:${c.dataset.seq}`);
    }
    for (const c of all('[data-testid="beat-line"]')) if (c.querySelector('[data-testid="beat-line-roll"]')) note(`beat:${c.dataset.beat}`);
    for (const c of all('[data-testid^="co-"]')) {
      const id = c.dataset.testid!.slice(3), hp = Number(c.querySelector('.co-num')?.textContent?.split('/')[0]);
      if (hp > (health[id] ?? Infinity)) w.__again.push(`health of ${id} went back to ${hp}`);      // nobody heals in these fights
      health[id] = hp;
      note(`hp:${id}:${hp}`);
    }
    all('[data-testid="team"] li').forEach((c, i) => note(`hp:h${i + 1}:${/(\d+)\s*\/\s*\d+/.exec(c.textContent ?? '')?.[1] ?? 0}`));
    const lines = all('[data-testid="log"] li[data-kind="check"]').length;
    for (let i = lines; i > 0 && !seen.has(`journal:${i}`); i--) note(`journal:${i}`);
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
  new MutationObserver((all) => all.forEach(() => note(`sfx:${++sounds}:${document.documentElement.dataset.lastSfx}`)))
    .observe(document.documentElement, { attributes: true, attributeFilter: ['data-last-sfx'] });
};
const marks = (p: Page) => p.evaluate(() => (window as unknown as { __marks: Mark[] }).__marks);
const again = (p: Page) => p.evaluate(() => (window as unknown as { __again: string[] }).__again);

interface Fight { dice: string; pid: string; pc: Page; hero: Page; mate: Page; log: Entry[]; close: () => Promise<void> }

async function fight(browser: Browser, pc: Page, request: APIRequestContext, tag: string, dice: 'digital' | 'physical' = 'digital'): Promise<Fight> {
  // two bandits who stand a long fight and do not end it: every exchange has their answers
  const thug = `play.enemy.${tag}${Date.now() % 1000000}`;
  const made = await request.post('/api/v2/library/definitions', { data: { definition: { id: thug, kind: 'enemy', name: `Лесной разбойник ${thug.slice(-6)}`, family: 'bandit', role: 'minion', subtype: 'bandit',
    behaviour: { profile: 'aggressive', weights: { attack: 0.9, advance: 0.1 } },
    body: { hp: 90, stats: { strength: 4, dexterity: 1, endurance: 1, intellect: 0, luck: 0, perception: 2 }, abilities: [], attacks: [{ name: 'Удар дубинкой', stat: 'strength', damage: 1, range: 1, accuracy: 1, on_hit: [] }] } } } });
  expect(made.status(), await made.text()).toBe(201);
  const camp = await publishCampaign(request, tag, { twoEnemies: true, enemyRef: thug, deathModes: ['lenient'] });
  const { pid, phones: [a, b] } = await phoneGame(browser, pc, camp.id, 'no_gm', dice);
  const log: Entry[] = [];
  for (const p of [a.page, b.page]) {
    p.on('response', (r) => { if (/\/commands$/.test(r.url())) void r.json().then((x: { log?: Entry[] }) => log.push(...(x.log ?? [])), () => null); });
  }
  return { dice, pid, pc, hero: a.page, mate: b.page, log, close: async () => { await a.ctx.close(); await b.ctx.close(); } };
}
const checksOf = (log: Entry[], from = 0) => log.filter((e) => e.kind === 'check' && e.seq > from && (e.audience ?? 'all') === 'all').sort((a, b) => a.seq - b.seq);
const top = (log: Entry[]) => log.reduce((m, e) => Math.max(m, e.seq), 0);
const isReply = (e: Entry) => !/^h\d$/.test(String(e.data.actor));

/** The hero of this phone strikes whom it can (taps, as a player does), else ends the turn. Returns the rolls of the answer. */
async function turnOf(f: Fight, p: Page): Promise<Entry[]> {
  await expect(p.getByTestId('phone-turn')).toHaveAttribute('data-state', 'mine', { timeout: 20_000 });
  const from = top(f.log), foes = p.locator('[data-testid^="combat-card-"][data-attack="ok"], [data-testid^="combat-card-"][data-attack="approach"]');
  if (await p.getByTestId('ptab-map').count()) await p.getByTestId('pnav-map').tap();
  const answer = p.waitForResponse((r) => /\/commands$/.test(r.url()) && /attack|end_turn/.test(r.request().postData() ?? ''));
  if (await foes.count()) {
    if ((await p.locator('[data-testid^="combat-card-"][data-selected="1"]').count()) === 0) await foes.first().tap();
    await p.getByTestId('pp-attack').tap();
    if (f.dice === 'physical') {                                              // the blow waits for the player's own dice
      const pending = p.getByTestId('pending-check'), rolled = p.waitForResponse((r) => /\/commands$/.test(r.url()) && /"roll"/.test(r.request().postData() ?? ''));
      await expect(pending).toBeVisible();
      await p.getByTestId('face-0-4').tap();
      await p.getByTestId('face-1-3').tap();
      await p.getByTestId('roll-submit').tap();
      const b = await (await rolled).json() as { status: string; log?: Entry[] };
      expect(b.status, JSON.stringify(b)).toBe('committed');
      await expect.poll(() => top(f.log)).toBeGreaterThanOrEqual(top(b.log ?? []));
      return checksOf(f.log, from);
    }
  } else await p.getByTestId('end-turn').tap();
  const r = await (await answer).json() as { status: string; log?: Entry[] };
  expect(r.status, JSON.stringify(r)).toBe('committed');
  await expect.poll(() => top(f.log)).toBeGreaterThanOrEqual(top(r.log ?? []));
  return checksOf(f.log, from);
}
/** Whole rounds until the enemies have answered at least `n` times in one answer. */
async function untilReplies(f: Fight, n = 2): Promise<Entry[]> {
  for (let i = 0; i < 12; i++) {
    const v = (await viewOf(f.pc.request, f.pid)).view as unknown as { turn: { active: string } };
    const got = await turnOf(f, v.turn.active === 'h1' ? f.hero : f.mate);
    if (got.filter(isReply).length >= n) return got;
  }
  throw new Error('the enemies never answered');
}

/** When everything about each roll of `rolls` was on the page; damage after a roll and before the next belongs to it. */
async function table(p: Page, rolls: Entry[], log: Entry[], journal0: number) {
  const m = await marks(p), at = (k: string) => m.find((x) => x.what === k)?.t ?? null;
  const beats = m.filter((x) => x.what.startsWith('beat:')).map((x) => ({ t: x.t, id: Number(x.what.slice(5)) }));
  return rolls.map((e, i) => {
    const until = rolls[i + 1]?.seq ?? Infinity;
    const hit = log.find((x) => x.kind === 'damage' && x.seq > e.seq && x.seq < until);
    const prev = Math.max(0, ...checksOf(log).filter((x) => x.seq < e.seq).map((x) => x.seq));
    const line = beats.find((b) => b.id < e.seq && b.id > prev)?.t ?? null;
    return { seq: e.seq, reply: isReply(e), appears: at(`roll:${e.seq}`) ?? line, result: at(`result:${e.seq}`) ?? line,
      hp: hit ? at(`hp:${hit.data.target}:${hit.data.hp}`) : null, journal: at(`journal:${journal0 + i + 1}`), sound: null as number | null };
  });
}
const diceGone = (p: Page, id = 'field-roll') => expect(p.locator(`[data-testid="${id}"], [data-testid="${id}-past"]`)).toHaveCount(0, { timeout: 40_000 });
const linesOf = (p: Page) => p.locator('[data-testid="log"] li[data-kind="check"]').count();

const report: Record<string, unknown>[] = [];
const OUT = process.env.DICE_TABLE;            // write the times down as JSON
const MEASURE = !!process.env.DICE_BEFORE;     // … of a build before the fix: only measure
function put(rows: Record<string, unknown>[]) {
  report.push(...rows);
  if (!OUT) return;
  mkdirSync(dirname(OUT), { recursive: true });
  writeFileSync(OUT, JSON.stringify(report, null, 1));
}

test('a phone tells what an enemy\'s roll did when its dice have landed on the shared map, not before', async ({ page: pc, browser, request }) => {
  test.setTimeout(240_000);
  const f = await fight(browser, pc, request, 'dicedev');
  await pc.mouse.click(5, 5);                                                  // sounds may start (the test browser is muted)
  for (const p of [pc, f.hero, f.mate]) await p.evaluate(FILM);
  let replies = 0;
  for (let round = 0; round < 4; round++) {
    // every other exchange one of the two phones reads the journal instead of the map
    const reader = round % 2 ? f.hero : null;
    const lines = await linesOf(pc);
    let own = 0;
    if (reader) { await expect(reader.getByTestId('phone-turn')).toHaveAttribute('data-state', 'mine', { timeout: 20_000 }); await turnOf(f, reader); await diceGone(pc); await openSection(reader, 'journal', true); own = await linesOf(reader); }
    const lines1 = reader ? await linesOf(pc) : lines;
    const from = Date.now(), rolls = await untilReplies(f, reader ? 1 : 2);
    await diceGone(pc);
    await pc.waitForTimeout(400);
    const map = await table(pc, rolls, f.log, lines1);
    const sounds = (await marks(pc)).filter((x) => x.what.startsWith('sfx:') && x.t >= from).map((x) => x.t);
    map.forEach((x) => { x.sound = sounds.find((t) => x.result !== null && t >= x.result - FRAME) ?? null; });
    const before = sounds.filter((t) => t < Math.min(...map.map((x) => x.result ?? Infinity)) - FRAME);
    const screens = { hero: await table(f.hero, rolls, f.log, reader === f.hero ? own : 1e6), mate: await table(f.mate, rolls, f.log, 1e6) };
    const ms = (t: number | null, zero: number) => (t === null ? null : Math.round(t - zero));
    put(map.map((x, i) => ({ round: round + 1, seq: x.seq, by: String(rolls[i].data.actor), enemy: x.reply, map_ms_after_command: { appears: ms(x.appears, from), result: ms(x.result, from), hp: ms(x.hp, from), journal: ms(x.journal, from), sound: ms(x.sound, from) },
      phone_minus_map_result_ms: Object.fromEntries(Object.entries(screens).map(([k, s]) => [k, x.result === null ? null : { appears: ms(s[i].appears, x.result), result: ms(s[i].result, x.result), hp: ms(s[i].hp, x.result), journal: ms(s[i].journal, x.result) }])) })));
    if (MEASURE) continue;
    expect(before, 'no sound ahead of the dice').toEqual([]);
    expect(map.every((x) => x.result !== null), 'every public roll is on the shared map').toBe(true);
    for (let i = 1; i < map.length; i++) expect(map[i].result!, 'one after another').toBeGreaterThan(map[i - 1].result!);
    for (const [i, x] of map.entries()) {
      for (const k of ['hp', 'journal'] as What[]) if (x[k as 'hp'] !== null) expect(x[k as 'hp']!, `the computer: ${k} of roll ${x.seq}`).toBeGreaterThanOrEqual(x.result! - FRAME);
      if (!x.reply) continue;
      replies += 1;
      for (const [who, s] of Object.entries(screens)) {
        for (const k of ['result', 'hp', 'journal'] as const) {
          if (s[i][k] !== null) expect(s[i][k]!, `${who}: ${k} of the enemy's roll ${x.seq} against its dice on the map`).toBeGreaterThanOrEqual(x.result! - FRAME);
        }
        if (x.hp !== null && s[i].hp !== null) expect(s[i].hp! - x.result!, `${who}: and right after them`).toBeLessThan(1000);
      }
    }
  }
  for (const p of [pc, f.hero, f.mate]) expect(await again(p), 'no roll is shown twice').toEqual([]);
  if (!MEASURE) expect(replies).toBeGreaterThanOrEqual(4);
  await f.close();
});

const BASE = process.env.DICE_BEFORE ? test.skip : test;
/** The next exchange with both enemies' answers: when the phone of the one who struck told each of them, and when the map did. */
async function exchange(f: Fight) {
  const rolls = await untilReplies(f), at = Date.now(), mine = String(rolls.find((r) => !isReply(r))?.data.actor ?? 'h1') === 'h1' ? f.hero : f.mate;
  const told = async () => (await table(mine, rolls, f.log, 1e6)).filter((x) => x.reply).map((x) => x.result);
  return { rolls, at, mine, told, all: async (within: number, why: string) => { await expect.poll(async () => (await told()).every((t) => t !== null), { message: why, timeout: within, intervals: [50] }).toBe(true); return (await told()) as number[]; } };
}

BASE('nobody waits for a map that is not there: hidden, silent or closed', async ({ page: pc, browser, request }) => {
  test.setTimeout(240_000);
  const f = await fight(browser, pc, request, 'dicenomap');
  for (const p of [pc, f.hero, f.mate]) await p.evaluate(FILM);
  const look = (state: string) => pc.evaluate((s) => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => s });
    document.dispatchEvent(new Event('visibilitychange'));
  }, state);
  // the window with the map is behind another one: it shows nothing to anybody
  await look('hidden');
  let x = await exchange(f);
  await x.all(2000, 'a hidden map is not waited for');
  // it comes back in the middle of its dice: what the phones have told stays told, the next answer follows the map again
  await look('visible');
  await diceGone(pc);
  x = await exchange(f);
  await x.all(12_000, 'the answers come');
  await diceGone(pc);
  const map = (await table(pc, x.rolls, f.log, 1e6)).filter((r) => r.reply);
  for (const [i, t] of (await x.told()).entries()) expect(t!, 'after the dice on the map').toBeGreaterThanOrEqual(map[i].result! - FRAME);
  // a second map is connected but stands still: the phones give it one chance, then they no longer look at it
  await f.pc.evaluate((pid) => new Promise<void>((done) => {
    const s = new WebSocket(`ws://${location.host}/ws/v2/playthroughs/${pid}`);
    (window as unknown as { __dead: WebSocket }).__dead = s;
    s.onopen = () => s.send(JSON.stringify({ type: 'auth', token: null, as: 'display' }));
    s.onmessage = (e) => { const m = JSON.parse(String(e.data)); if (m.type === 'view') { s.send(JSON.stringify({ type: 'stage', shown: m.log_seq })); done(); } };
  }), f.pid);
  x = await exchange(f);
  await x.all(14_000, 'a map that says nothing holds the news back for a few seconds only');
  await diceGone(pc);
  x = await exchange(f);
  await x.all(9000, '… and after that not at all');
  await diceGone(pc);
  await pc.evaluate(() => (window as unknown as { __dead: WebSocket }).__dead.close());
  for (const p of [pc, f.hero, f.mate]) expect(await again(p), 'nothing twice, nothing taken back').toEqual([]);
  // the computer leaves the map: the phones play on by themselves
  await pc.goto('about:blank');
  x = await exchange(f);
  await x.all(2000, 'no shared map at all');
  for (const p of [f.hero, f.mate]) expect(await again(p)).toEqual([]);
  await f.close();
});

BASE('a slow map is waited for; a phone or a map that comes back after a break repeats nothing and gives nothing away', async ({ page: pc, browser, request }) => {
  test.setTimeout(240_000);
  let late = 0;
  await pc.routeWebSocket(/\/ws\/v2\/playthroughs\//, (ws) => {
    const server = ws.connectToServer();
    server.onMessage((m) => { if (late) setTimeout(() => ws.send(m), late); else ws.send(m); });
  });
  const keep = () => {
    const w = window as unknown as { __ws: WebSocket[] };
    w.__ws = [];
    const WS = window.WebSocket;
    window.WebSocket = class extends WS { constructor(...a: ConstructorParameters<typeof WebSocket>) { super(...a); w.__ws.push(this); } };
  };
  const cut = (p: Page) => p.evaluate(() => (window as unknown as { __ws: WebSocket[] }).__ws.forEach((s) => s.close()));
  const f = await fight(browser, pc, request, 'diceslow');
  for (const p of [f.hero, f.mate]) { await p.addInitScript(keep); await p.reload(); await expect(p.getByTestId('phone-hero')).toBeVisible(); }
  for (const p of [pc, f.hero, f.mate]) await p.evaluate(FILM);
  const inOrder = async (x: Awaited<ReturnType<typeof exchange>>, why: string) => {
    await x.all(20_000, why);
    await diceGone(pc);
    const map = (await table(pc, x.rolls, f.log, 1e6)).filter((r) => r.reply);
    for (const [i, t] of (await x.told()).entries()) expect(t!, `${why}: roll ${map[i].seq}`).toBeGreaterThanOrEqual(map[i].result! - FRAME);
  };
  late = 1500;                                                                 // the news reaches the computer's page later than the phones
  await inOrder(await exchange(f), 'a slow map');
  late = 0;
  const x = await exchange(f);
  await x.mine.waitForTimeout(1200);
  await cut(x.mine);                                                           // the phone loses its connection while the enemies' dice are in the air
  await inOrder(x, 'a phone that comes back');
  for (const p of [pc, f.hero, f.mate]) expect(await again(p), 'nothing twice, nothing taken back').toEqual([]);
  await expect(x.mine.getByTestId('live-status')).toHaveClass(/live-live/, { timeout: 15_000 });
  const y = await exchange(f);
  await pc.waitForTimeout(1200);
  await pc.reload();                                                           // the map itself is gone and comes back: history is not thrown again
  await expect(pc.getByTestId('host-screen')).toBeVisible();
  await y.all(3000, 'the phones do not wait for dice nobody will see');
  await expect(pc.getByTestId('field-roll')).toHaveCount(0);
  await inOrderAgain();
  await f.close();

  async function inOrderAgain() {
    await pc.evaluate(FILM);
    await inOrder(await exchange(f), 'after the break of the map');
  }
});

BASE('real dice: the faces the player set are told at once, the enemies\' answer still follows the map', async ({ page: pc, browser, request }) => {
  test.setTimeout(240_000);
  const f = await fight(browser, pc, request, 'dicereal', 'physical');
  for (const p of [pc, f.hero, f.mate]) await p.evaluate(FILM);
  const x = await exchange(f);
  await x.all(20_000, 'the answers come');
  await diceGone(pc);
  const map = (await table(pc, x.rolls, f.log, 1e6)).filter((r) => r.reply);
  for (const [i, t] of (await x.told()).entries()) expect(t!, `roll ${map[i].seq}`).toBeGreaterThanOrEqual(map[i].result! - FRAME);
  for (const p of [pc, f.hero, f.mate]) expect(await again(p)).toEqual([]);
  await f.close();
});
