import { expect, test } from '@playwright/test';
import { publishCampaign, shot, viewOf } from './helpers';

/**
 * Workshop «Тест» playthroughs (POST /api/v2/playthroughs/test-from-draft, test=true, GM view, no lobby):
 * - with heroes the playthrough is started: `/game?playthrough=` opens the GM screen straight away
 *   (lobby 404 = no lobby, not an endless «Загрузка…»), names from `view.names` ({name, icon} objects)
 *   render as text, and nothing throws (React error #31 regression);
 * - without heroes it is not started and has no lobby: a clear error instead of a spinner;
 * - the table display with projector correction on either warps with a calibration profile or says it
 *   has none and shows the plain board.
 */
test('Workshop test playthrough: GM screen renders (no lobby, names as objects)', async ({ page, request }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const camp = await publishCampaign(request, 'wst', { enemy: true, maxHeroes: 1 });
  const r = await request.post('/api/v2/playthroughs/test-from-draft', {
    data: { campaign_id: camp.id, heroes: [{ id: 'h1', name: 'Тестер', template_id: 'hero_template.berserker.hillman' }] },
  });
  expect(r.status(), await r.text()).toBe(201);
  const body = await r.json();
  const pid = body.id as string;
  expect(body.start?.status, JSON.stringify(body.start)).toBe('committed');
  expect((await request.get(`/api/v2/play/${pid}/lobby`)).status()).toBe(404);

  const v = (await viewOf(request, pid)).view;
  const someName = Object.values(v.names ?? {})[0] as { name: string } | undefined;
  expect(someName && typeof someName === 'object' && typeof someName.name === 'string').toBe(true);
  expect(v.enemies[0]?.attacks?.length ?? 0).toBeGreaterThan(0);

  await page.goto(`/game?playthrough=${pid}`);
  await expect(page.getByTestId('gm-screen')).toBeVisible();
  await expect(page.getByTestId('gm-scene')).toHaveText('Зал');
  await expect(page.locator('body')).not.toContainText('[object Object]');
  // a hero class name from view.names is shown as text in the party panel
  const cls = v.heroes[0].class_id as string;
  await expect(page.getByTestId('gm-screen')).toContainText((v.names[cls] as { name: string }).name);
  await shot(page, 'wst-01-gm-screen');

  // manual enemies: the attack list comes from gm_view enemies[i].attacks
  await page.getByTestId('gm-enemy-manual').click();
  await expect.poll(async () => {
    const w = (await viewOf(request, pid)).view;
    return w.enemy_control === 'manual' || w.enemy_control_requested === 'manual';
  }).toBe(true);
  await expect(page.getByTestId('command-error')).toHaveCount(0);
  expect(errors, errors.join('\n')).toEqual([]);
});

test('Workshop test playthrough without heroes: clear error, not an endless spinner', async ({ page, request }) => {
  const camp = await publishCampaign(request, 'wsn', { maxHeroes: 1 });
  const r = await request.post('/api/v2/playthroughs/test-from-draft', { data: { campaign_id: camp.id } });
  expect(r.status(), await r.text()).toBe(201);
  const pid = (await r.json()).id as string;
  await page.goto(`/game?playthrough=${pid}`);
  await expect(page.getByTestId('game-error')).toBeVisible();
  await expect(page.getByTestId('game-error')).toContainText('нет лобби');
  await shot(page, 'wst-02-no-lobby');
});

test('Table display with projector correction: warps with a profile or falls back with a note', async ({ page, request }) => {
  // an editor test is PC-only (the display socket is refused with 4403), so a regular playthrough without a
  // lobby is used: POST /api/v2/playthroughs + the engine `start` command
  const camp = await publishCampaign(request, 'wsc', { maxHeroes: 1 });
  const c = await request.post('/api/v2/playthroughs', { data: { campaign_id: camp.id, version: 1, mode: 'gm' } });
  expect(c.status(), await c.text()).toBe(201);
  const pid = (await c.json()).id as string;
  const st = await request.post(`/api/v2/playthroughs/${pid}/commands`, { data: {
    command_id: `start${Date.now()}`, type: 'start', expected_revision: 0,
    payload: { heroes: [{ id: 'h1', name: 'Тестер', template_id: 'hero_template.guardian.bulwark' }] },
  } });
  expect(st.status(), await st.text()).toBe(200);
  expect((await st.json()).status).toBe('committed');
  await page.goto('/');
  // D22: projector correction is the computer's shared saved setting, not a per-window checkbox
  const cur = await (await request.get('/api/settings')).json();
  const put = await request.put('/api/settings', { data: { ...cur, gameplay: { ...(cur.gameplay ?? {}), projector_correction: true } } });
  expect(put.status(), await put.text()).toBe(200);
  await page.goto(`/table/${pid}`);
  const cal = page.getByTestId('table-calibration');
  await expect(cal).toHaveAttribute('data-state', /calibrated|no_profile/, { timeout: 15_000 });
  if ((await cal.getAttribute('data-state')) === 'calibrated') {
    await expect(page.getByTestId('table-warp')).toBeVisible();
  } else {
    await expect(page.getByTestId('table-board')).toBeVisible();
  }
  await shot(page, `wst-03-table-${await cal.getAttribute('data-state')}`);

  // the same playthrough on the GM screen (no lobby, started): straight to the game, not «Загрузка…»
  await page.goto(`/game?playthrough=${pid}`);
  await expect(page.getByTestId('gm-screen')).toBeVisible();
});
