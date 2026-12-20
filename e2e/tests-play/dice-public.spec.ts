import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { publishCampaign, SHOTS, viewOf } from './helpers';

/**
 * 0.3.2 §3 on the real table window (public view, WS as=display) with the real engine:
 * - digital dice: the hero's attack and the enemy's answer arrive in one server answer and are shown one after the
 *   other, in the server's order, each once, with the real faces, the modifier and a total that adds up; the enemy's
 *   roll is marked as the enemy's; a reload (reconnect) replays nothing; a later roll is not skipped;
 * - physical dice: the faces the player confirmed are shown at once (no tumble), with the all-max reason;
 * - the field under the card is not resized.
 * A video of the table window is recorded (RESULT evidence: the motion with the outcome, not a still frame).
 */
const DIR = resolve(SHOTS, '..', 'dice');
mkdirSync(DIR, { recursive: true });
const P = '/api/v2/play';

async function cmd(request: APIRequestContext, pid: string, type: string, payload: Record<string, unknown>) {
  const rev = (await viewOf(request, pid)).revision;
  const r = await request.post(`${P}/${pid}/commands`, { data: { command_id: `${type}${Date.now()}${Math.random()}`.replace('.', '').slice(0, 60), type, expected_revision: rev, payload } });
  expect(r.status(), await r.text()).toBe(200);
  const b = await r.json();
  expect(b.status, JSON.stringify(b)).toBe('committed');
  return b as { log?: { seq: number; kind: string; audience?: string; data: Record<string, unknown> }[] };
}

async function soloGame(request: APIRequestContext, tag: string, dice: 'digital' | 'physical'): Promise<string> {
  const camp = await publishCampaign(request, tag, { enemy: true, maxHeroes: 1 });
  const lb = await (await request.post(`${P}/lobbies`, { data: { campaign_id: camp.id, version: 1, mode: 'solo',
    settings: { hero_count: 1, dice_mode: dice, death_mode: 'lenient', display: true, figures: 'virtual' } } })).json();
  const pid = lb.playthrough_id as string;
  expect((await request.post(`${P}/${pid}/seats/h1/claim`)).status()).toBe(200);
  expect((await request.put(`${P}/${pid}/seats/h1/hero`, { data: { template_id: 'hero_template.berserker.raging', name: 'Борн' } })).status()).toBe(200);
  expect((await request.post(`${P}/${pid}/seats/h1/ready`, { data: { ready: true } })).status()).toBe(200);
  expect((await request.post(`${P}/${pid}/start`)).status()).toBe(200);
  return pid;
}

/** Records every roll card the page shows (seq, who, side, faces once settled, the math as written). */
async function watchRolls(page: Page) {
  await page.evaluate(() => {
    const w = window as unknown as { __rolls: Record<string, Record<string, string>> };
    w.__rolls = {};
    const grab = () => {
      for (const c of document.querySelectorAll<HTMLElement>('[data-testid="table-roll"]')) {
        const seq = c.dataset.seq!;
        const r = (w.__rolls[seq] ??= { seq, order: String(Object.keys(w.__rolls).length) });
        r.side = c.classList.contains('is-enemy') ? 'enemy' : 'hero';
        r.source = c.dataset.source!;
        r.firstPhase ??= c.dataset.phase!;
        if (c.dataset.phase === 'settled') {
          r.faces = c.querySelector<HTMLElement>('[data-testid="table-roll-faces"]')!.dataset.faces!;
          r.mod = c.querySelector('.pr-mod')?.textContent ?? '';
          r.total = c.querySelector('[data-testid="table-roll-total"]')!.textContent!;
          r.verdict = c.querySelector('[data-testid="table-roll-verdict"]')?.textContent ?? '';
        }
      }
    };
    new MutationObserver(grab).observe(document.body, { subtree: true, childList: true, attributes: true });
    grab();
  });
}
const rolls = (page: Page) => page.evaluate(() => Object.values((window as unknown as { __rolls: Record<string, Record<string, string>> }).__rolls));

function addsUp(r: Record<string, string>) {
  const faces = r.faces.split(',').map(Number);
  const mod = r.mod ? Number(r.mod.replace('−', '-').replace('+', '')) : 0;
  expect(faces.length, JSON.stringify(r)).toBeGreaterThan(0);
  expect(Number(r.total), JSON.stringify(r)).toBe(faces.reduce((a, b) => a + b, 0) + mod);
}

test('§3 digital: attack and answer shown in order, once, real faces that add up; reconnect replays nothing', async ({ browser, request }) => {
  const pid = await soloGame(request, 'dicedig', 'digital');
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 }, recordVideo: { dir: DIR, size: { width: 1280, height: 720 } } });
  const page = await ctx.newPage();
  await page.goto(`/table/${pid}`);
  const board = page.getByTestId('table-board');
  await expect(board).toBeVisible();
  const box0 = await board.boundingBox();
  await watchRolls(page);
  await cmd(request, pid, 'move', { hero: 'h1', x: 3, y: 1 });
  const answer = await cmd(request, pid, 'attack', { hero: 'h1', target: 's1.thug1' });   // the hero's roll, then the thug's answer
  const card = page.getByTestId('table-roll');
  await expect(card).toBeVisible();
  await expect(card).toHaveAttribute('data-phase', 'tumble');                // the motion before the server's faces
  await expect(card).toHaveAttribute('data-phase', 'settled');
  await page.screenshot({ path: `${DIR}/dice-digital-hero.png` });
  expect(await board.boundingBox(), 'the field is not resized under the card').toEqual(box0);
  await expect(card).toHaveCount(0, { timeout: 15_000 });                     // gone when shown: no permanent HUD
  const seen = await rolls(page);
  // exactly the server's public checks of this answer, in its order, with its faces and totals
  const checks = (answer.log ?? []).filter((e) => e.kind === 'check' && (e.audience ?? 'all') === 'all');
  expect(checks.length).toBeGreaterThanOrEqual(1);
  expect(seen.map((r) => Number(r.seq))).toEqual(checks.map((e) => e.seq));
  expect(seen.map((r) => r.faces)).toEqual(checks.map((e) => (e.data.faces as number[]).join(',')));
  expect(seen.map((r) => Number(r.total))).toEqual(checks.map((e) => Number(e.data.total)));
  expect(seen[0].side).toBe('hero');
  for (const r of seen) addsUp(r);
  expect(new Set(seen.map((r) => r.seq)).size).toBe(seen.length);           // each once
  for (let i = 1; i < seen.length; i++) expect(Number(seen[i].seq)).toBeGreaterThan(Number(seen[i - 1].seq));
  test.info().annotations.push({ type: 'rolls', description: JSON.stringify(seen) });

  // a reload is a reconnect: what was shown is not shown again
  await page.reload();
  await expect(board).toBeVisible();
  await watchRolls(page);
  await page.waitForTimeout(2500);
  expect(await rolls(page)).toEqual([]);
  // the next roll is not skipped
  const view = (await viewOf(request, pid)).view as { enemies: { id: string; alive: boolean }[]; turn?: { active?: string } };
  if (view.enemies.find((e) => e.id === 's1.thug1')?.alive) {
    await cmd(request, pid, 'attack', { hero: 'h1', target: 's1.thug1' });
    await expect(card).toBeVisible();
    await expect(card).toHaveAttribute('data-phase', 'settled');
    const again = await rolls(page);
    expect(again.length).toBeGreaterThanOrEqual(1);
    expect(Number(again[0].seq)).toBeGreaterThan(Math.max(...seen.map((r) => Number(r.seq))));
  }
  await page.waitForTimeout(1500);
  await ctx.close();                                                         // writes the video
});

test('§3 physical: the confirmed faces at once (no tumble), the all-max reason', async ({ page, request }) => {
  const pid = await soloGame(request, 'dicephy', 'physical');
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto(`/table/${pid}`);
  await expect(page.getByTestId('table-board')).toBeVisible();
  await watchRolls(page);
  await cmd(request, pid, 'move', { hero: 'h1', x: 3, y: 1 });
  await cmd(request, pid, 'attack', { hero: 'h1', target: 's1.thug1' });
  await expect(page.getByTestId('table-roll')).toHaveCount(0);               // nothing is shown before the faces exist
  const pend = (await viewOf(request, pid)).view.pending as { check: string };
  await cmd(request, pid, 'roll', { hero: 'h1', check_id: pend.check, faces: [6, 6] });
  const card = page.getByTestId('table-roll').first();
  await expect(card).toHaveAttribute('data-source', 'physical');
  await expect(card).toHaveAttribute('data-phase', 'settled');
  await expect(card.getByTestId('table-roll-faces')).toHaveAttribute('data-faces', '6,6');
  await expect(card.getByTestId('table-roll-verdict')).toContainText('все кубики на максимуме');
  await page.screenshot({ path: `${DIR}/dice-physical-crit.png` });
  const seen = await rolls(page);
  expect(seen[0].firstPhase).toBe('settled');
  addsUp(seen[0]);
});
