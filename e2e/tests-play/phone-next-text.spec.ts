import { expect, test } from '@playwright/test';
import { viewOf } from './helpers';
import { phoneGame, tokenOf } from './party';

/** A look at the map from one story text is about that text: the next one opens as a screen of its own again, with its
 * button in sight on a small phone. Phones are Playwright device emulation. */
test('a phone: «to the map» on one story text does not hide the next one', async ({ page: pc, browser, request }) => {
  const s = `next${Date.now() % 1000000}`, id = `next.camp.${s}`;
  const post = async (url: string, data?: unknown) => { const r = await request.post(url, { data }); expect(r.status(), await r.text()).toBe(201); };
  const text = (k: string) => `${k} рассказ. ${'Из-под плит тянет холодом, свеча клонится набок. '.repeat(9)}`;
  const point = (n: string, x: number) => ({ id: n, name: n, area: [{ x, y: 0, w: 1, h: 1 }], who: 'any', n: 1, text_id: `s1.${n}`, repeat: false });
  await post('/api/v2/maps', { map: { id: `next.map.${s}`, name: `Берег ${s}`, grid: { cols: 8, rows: 6, cell_px: 64 }, blocked: Array(6).fill('........'),
    points: [{ id: 'entry1', kind: 'entry', cell: { x: 0, y: 0 } }, { id: 'entry2', kind: 'entry', cell: { x: 0, y: 1 } }, { id: 'exit1', kind: 'exit', cell: { x: 7, y: 5 } }] } });
  await post('/api/v2/campaigns', { campaign: { id, name: `Два рассказа ${s}`, premise: 'Испытание рассказа.',
    party: { min_heroes: 1, max_heroes: 2, allowed_classes: ['class.class.berserker', 'class.class.guardian', 'class.class.envoy'],
      hero_templates: ['hero_template.berserker.raging', 'hero_template.guardian.bulwark', 'hero_template.envoy.skald'] },
    scenes: [{ id: 's1', map_id: `next.map.${s}`, map_version: 1, name: 'Берег', role: 'start', placements: [], narrative: [point('p1', 1), point('p2', 2)] },
      { id: 's2', map_id: `next.map.${s}`, map_version: 1, name: 'Дорога', role: 'terminal', outcome: 'victory' }],
    transitions: [{ id: 't1', from_scene: 's1', from_point: 'exit1', to_scene: 's2', to_point: 'entry1' }],
    start_scene: 's1', start_point: 'entry1', texts: { 's1.p1': text('Первый'), 's1.p2': text('Второй') } } });
  await post(`/api/v2/campaigns/${id}/publish`);
  const { pid, phones } = await phoneGame(browser, pc, id);
  const reader = phones[1].page;
  await reader.setViewportSize({ width: 360, height: 640 });
  const say = async (who: number, type: string, payload: Record<string, unknown> = {}) => {
    const r = await request.post(`/api/v2/play/${pid}/commands`, { headers: { Authorization: `Bearer ${await tokenOf(phones[who].page)}` },
      data: { command_id: `next${Date.now()}${Math.floor(Math.random() * 1e6)}`, type, expected_revision: (await viewOf(request, pid)).revision, payload: { hero: `h${who + 1}`, ...payload } } });
    return (await r.json()).status as string;
  };
  const words = reader.getByTestId('narrative-text');
  if (!(await words.count())) await say(0, 'move', { x: 1, y: 0 });
  await expect(words).toContainText('Первый');
  await reader.getByTestId('pp-event-map').click();
  await expect(reader.getByTestId('pp-event-screen')).toHaveCount(0);
  await pc.getByTestId('pause-skip').click();                       // answered without this phone: it still looks at the map
  await expect(words).toHaveCount(0);
  await expect.poll(async () => {
    if ((await viewOf(request, pid)).view.pause) return true;
    await say(0, 'move', { x: 2, y: 0 });
    for (const h of [0, 1]) await say(h, 'end_turn');
    return false;
  }).toBe(true);
  await expect(words).toContainText('Второй');
  await expect(reader.getByTestId('pp-event-screen'), 'the next text is a screen of its own').toBeVisible();
  await expect(reader.getByTestId('pause-ack')).toBeInViewport({ ratio: 1 });
  for (const p of phones) await p.ctx.close();
});
