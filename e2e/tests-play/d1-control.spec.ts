import { devices, expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { publishCampaign, savesOf, SHOTS, viewOf, pickHero } from './helpers';

/**
 * D1-06: a saved solo game continues with phones and back, through the real UI, API and engine. Only the control
 * changes — the same playthrough, hero and position; the phone takes over the EXISTING hero (no hero form); going
 * back to the computer disconnects the phone (one controller per hero).
 */
const DIR = resolve(SHOTS, '..', 'd0d2');
mkdirSync(DIR, { recursive: true });
const snap = (page: Page, name: string) => page.screenshot({ path: `${DIR}/${name}.png` });

async function saveAndFinish(request: APIRequestContext, pid: string) {
  const r = await request.post(`/api/v2/play/${pid}/save-and-finish`, { data: {} });
  expect(r.status(), await r.text()).toBe(200);
}
/** 0.3.3 S1: the open screen learns that its game was closed and gives its history back before anything else is opened. */
const closedHere = (page: Page) => expect(page.getByTestId('game-closed')).toBeVisible();

test('D1-06: continue a saved solo game with a phone, then back on this computer', async ({ page, browser, request }) => {
  const camp = await publishCampaign(request, 'dctl');
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`/game?campaign=${encodeURIComponent(camp.id)}&version=1&mode=no_gm`);
  await page.getByTestId('devices-pc').check();
  await page.getByTestId('lobby-count').fill('1');
  await page.getByTestId('lobby-next').click();
  await pickHero(page, 'solo-h1', { index: 1 });
  await page.getByTestId('solo-h1-name').fill('Ирма');
  await page.getByTestId('solo-h1-ready').click();
  await page.getByTestId('lobby-start').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  const pid = new URL(page.url()).searchParams.get('playthrough')!;
  const before = (await viewOf(request, pid)).view.heroes.find((h) => h.id === 'h1')!.pos;
  await saveAndFinish(request, pid);
  await closedHere(page);
  const savesBefore = (await savesOf(request)).length;

  // «Continue»: the computer asks who controls the heroes
  await page.goto(`/game?playthrough=${encodeURIComponent(pid)}`);
  await expect(page.getByTestId('continue-control')).toBeVisible();
  await expect(page.getByTestId('continue-pc')).toContainText(/сейчас|now/);
  await snap(page, 'd1-06-continue-choice');
  await page.getByTestId('continue-phones').click();
  await expect(page.getByTestId('lobby-handover')).toBeVisible();
  await expect(page.getByTestId('lobby-start')).toBeDisabled();             // no phone has the hero yet
  await page.getByTestId('lobby-invite').click();
  const code = (await page.getByTestId('lobby-code').textContent())!.trim();

  // the phone takes the existing hero: no class, no stats, no name to choose
  const ctx = await browser.newContext({ ...devices['Pixel 5'] });
  const phone = await ctx.newPage();
  await phone.goto('/phone');
  await phone.getByTestId('phone-code').fill(code);
  await phone.getByTestId('phone-pair-submit').click();
  await expect(phone.getByTestId('phone-lobby')).toBeVisible();
  await phone.getByTestId('phone-claim-h1').click();
  await expect(phone.getByTestId('phone-handover-hero')).toContainText('Ирма');
  await expect(phone.getByTestId('phone-hero-name')).toHaveCount(0);
  await snap(phone, 'd1-06-phone-handover');
  await phone.getByTestId('phone-handover-ready').click();
  await expect(page.getByTestId('lobby-start')).toBeEnabled({ timeout: 6000 });
  await snap(page, 'd1-06-pc-handover-ready');
  await page.getByTestId('lobby-start').click();
  await expect(page.getByTestId('host-screen')).toBeVisible();
  await expect(phone.getByTestId('phone-hero')).toHaveAttribute('data-hero', 'h1', { timeout: 10000 });
  const v = await viewOf(request, pid);
  expect(v.view.heroes.find((h) => h.id === 'h1')!.pos).toEqual(before);   // the same hero where it stood
  expect((await savesOf(request)).length).toBe(savesBefore);

  // back to this computer: the phone loses the game
  await saveAndFinish(request, pid);
  await closedHere(page);
  await page.goto(`/game?playthrough=${encodeURIComponent(pid)}`);
  await expect(page.getByTestId('continue-phones')).toContainText(/сейчас|now/);
  await page.getByTestId('continue-pc').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  await phone.reload();
  await expect(phone.getByTestId('phone-pair')).toBeVisible();
  await expect(phone.getByTestId('phone-dropped')).toBeVisible();          // UX audit: it says why
  expect((await viewOf(request, pid)).view.heroes.find((h) => h.id === 'h1')!.pos).toEqual(before);
  await ctx.close();
});

test('D1-06: changed mind after «continue with phones» — the window closed, re-entry offers the way back to this computer', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'dback');
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto(`/game?campaign=${encodeURIComponent(camp.id)}&version=1&mode=no_gm`);
  await page.getByTestId('devices-pc').check();
  await page.getByTestId('lobby-count').fill('1');
  await page.getByTestId('lobby-next').click();
  await pickHero(page, 'solo-h1', { index: 1 });
  await page.getByTestId('solo-h1-name').fill('Ирма');
  await page.getByTestId('solo-h1-ready').click();
  await page.getByTestId('lobby-start').click();
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  const pid = new URL(page.url()).searchParams.get('playthrough')!;
  const before = (await viewOf(request, pid)).view.heroes.find((h) => h.id === 'h1')!.pos;
  await saveAndFinish(request, pid);
  await closedHere(page);
  const savesBefore = (await savesOf(request)).length;

  await page.goto(`/game?playthrough=${encodeURIComponent(pid)}`);
  await page.getByTestId('continue-phones').click();
  await expect(page.getByTestId('lobby-handover')).toBeVisible();
  await page.goto('/');                                                     // the window is closed / the menu opened
  await page.goto(`/game?playthrough=${encodeURIComponent(pid)}`);           // re-entry: still waiting for phones…
  await expect(page.getByTestId('lobby-handover')).toBeVisible();
  await expect(page.getByTestId('handover-back')).toBeVisible();            // …with a visible way back
  await page.getByTestId('handover-back').click();
  await expect(page.getByTestId('continue-control')).toBeVisible();
  await page.getByTestId('continue-phones').click();                         // «phones» again: back to the same waiting
  await expect(page.getByTestId('lobby-handover')).toBeVisible();
  await page.getByTestId('handover-back').click();
  await snap(page, 'd1-06-back-to-choice');
  await page.getByTestId('continue-pc').click();                             // this computer takes the heroes back
  await expect(page.getByTestId('solo-screen')).toBeVisible();
  await expect(page.getByTestId('end-turn')).toBeVisible();
  const after = await viewOf(request, pid);
  expect(after.view.heroes.find((h) => h.id === 'h1')!.pos).toEqual(before);   // the same hero where it stood
  expect((await savesOf(request)).length).toBe(savesBefore);
});
