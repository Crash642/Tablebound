import { expect, test } from '@playwright/test';
import { UiPlayer } from '../tests-play/campaign-player';
import { openSection } from '../tests-play/helpers';
import { start } from './play';

/**
 * 0.3.3 E3: «доставить» could be chosen for a quest in the Workshop, the check passed it, and no screen of the game
 * could ever hand the thing over. The hero's list of quests now has «Отдать» with the server's own reason beside it.
 * The campaign is prepared through the API; the game is played by clicks.
 */
test('E3: a thing is delivered from the list of quests, and the list says why not yet', async ({ page, request }) => {
  const n = Date.now() % 100000;
  const cid = `e2e.deliver.camp.${n}`;
  const post = async (url: string, data: unknown) => { const r = await request.post(url, { data }); expect(r.ok(), await r.text()).toBe(true); return r.json(); };
  await post('/api/v2/library/definitions', { definition: { id: `e2e.deliver.letter.${n}`, kind: 'item', name: `Письмо старосте ${n}` } });
  await post('/api/v2/library/definitions', { definition: { id: `quest.deliver.${n}`, kind: 'quest', name: `Письмо под камень ${n}`, activation: 'initial', optional: false,
    objective: { type: 'deliver', target: `e2e.deliver.letter.${n}`, count: 1, area: 'stone' } } });
  await post('/api/v2/maps', { map: { id: `e2e.deliver.map.${n}`, name: `Околица ${n}`, grid: { cols: 8, rows: 5, cell_px: 64 }, blocked: Array(5).fill('........'),
    points: [{ id: 'in', kind: 'entry', cell: { x: 0, y: 2 } }, { id: 'out', kind: 'exit', cell: { x: 7, y: 2 } }],
    regions: [{ id: 'stone', purpose: 'area', rects: [{ x: 4, y: 2, w: 1, h: 1 }] }] } });
  await post('/api/v2/campaigns', { campaign: { id: cid, name: `Почта ${n}`, premise: 'Староста ждёт письма.', party: { min_heroes: 1, max_heroes: 1 },
    scenes: [
      { id: 's1', map_id: `e2e.deliver.map.${n}`, map_version: 1, name: 'Околица', role: 'start', placements: [{ id: 'letter', ref: `e2e.deliver.letter.${n}`, cell: { x: 1, y: 2 }, pinned: true }] },
      { id: 's2', map_id: `e2e.deliver.map.${n}`, map_version: 1, name: 'Дорога', role: 'terminal', outcome: 'victory' }],
    transitions: [{ id: 't1', from_scene: 's1', from_point: 'out', to_scene: 's2', to_point: 'in', activation: 'confirm' }],
    quests: [{ quest: `quest.deliver.${n}` }], start_scene: 's1', start_point: 'in' } });
  await post(`/api/v2/campaigns/${cid}/publish`, {});

  const player = new UiPlayer(page, page.request, await start(page, `Почта ${n}`, null, 'Марко'), { board: 'field', tag: 'deliver', dice: () => 'ok' });
  const run = async (cmd: Record<string, unknown> & { type: string }) => {
    const r = await player.perform(cmd, await player.settle());
    expect(r.ok, `${cmd.type}: ${r.code} ${player.uiMisses.join('; ')}`).toBe(true);
    await player.settle();
  };
  const give = page.getByTestId(`quest-deliver-quest.deliver.${n}`);
  const quests = async (reason: string) => {
    await openSection(page, 'quests');
    await expect(give).toHaveAttribute('data-reason', reason);
  };
  const map = () => page.getByTestId('ptab-map').click();
  await quests('no_item');
  await expect(give).toBeDisabled();
  await map();
  await run({ type: 'take_item', hero: 'h1', object: 'letter', item: `e2e.deliver.letter.${n}` });
  await quests('too_far');
  await expect(give).toBeDisabled();
  await page.screenshot({ path: test.info().outputPath('too-far.png') });
  await map();
  await run({ type: 'move', hero: 'h1', x: 4, y: 2 });
  await quests('');
  await expect(give).toBeEnabled();
  await page.screenshot({ path: test.info().outputPath('here.png') });
  await give.click();
  await expect(give).toHaveCount(0);
  const view = await player.settle();
  expect(view.quests.map((q) => q.status)).toEqual(['done']);
  await page.screenshot({ path: test.info().outputPath('done.png') });
});
