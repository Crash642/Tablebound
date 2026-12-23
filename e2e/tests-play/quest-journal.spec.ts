import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { openSection, POTION, shot, tapCell, viewOf } from './helpers';
import { menuSave, phoneGame, tokenOf } from './party';

/**
 * 0.3.3 §3 «Quests and journal» on the real server: the same words are told once on every screen, a finished quest gives
 * no orders, what is technically «optional» is not called so, one hero's motive stays on that hero's phone, and the
 * recap after a break gives nothing away. Phones are Playwright device emulation, not handsets.
 */
const TWIN = 'Слева лодка и колесо, справа жернов. Освободите петли на жернове.';
const flag = (f: string) => ({ op: 'set_flag', flag: f });

async function publishMill(request: APIRequestContext, tag: string) {
  const s = `${tag}${Date.now() % 1000000}`;
  const post = async (url: string, data: unknown) => { const r = await request.post(url, { data }); expect(r.status(), await r.text()).toBe(201); };
  const define = (id: string, kind: string, name: string, rest: object) => post('/api/v2/library/definitions', { definition: { id: `${id}.${s}`, kind, name: `${name} ${s}`, ...rest } });
  const back = [{ id: 'map', text: 'К карте', next: null }];
  await define('qj.dlg', 'dialogue', 'Разговор с мельником', { universal: true, start: 's', nodes: [
    { id: 's', speaker: 'Мельник', text: 'Чего надо?', options: [
      { id: 'cellar', text: 'Закрыть подполье', condition: { flag_absent: 'cellar' }, ops: [flag('cellar'), flag('oath'), { op: 'give_item', item: POTION }], next: 'e' }, ...back] },
    { id: 'e', speaker: 'Мельник', text: 'Дело сделано.', options: back }] });
  await define('qj.npc', 'npc', 'Мельник', { role: 'villager', dialogues: [`qj.dlg.${s}`] });
  const quest = (id: string, name: string, rest: object) => define(`qj.${id}`, 'quest', name, { activation: 'initial', rewards: [], ...rest });
  await quest('mill', 'Мельница у омута', { flavor: TWIN, hint: TWIN.toLowerCase().replace(',', ' —'), objective: { type: 'flag', flag: 'free' } });
  await quest('cellar', 'Подполье', { flavor: 'Не спешите к ларцу.', hint: 'Не спешите к ларцу.', objective: { type: 'flag', flag: 'cellar' } });
  await quest('oath', 'Клятва', { optional: false, flavor: 'Верните слово.', hint: 'Спросите мельника.', done_text: 'Слово возвращено.', objective: { type: 'flag', flag: 'oath' } });
  await quest('stock', 'Запас', { flavor: 'Соберите склянки в дорогу.', objective: { type: 'collect', target: POTION, count: 2 } });
  await quest('motive', 'Тайный долг', { secret: true, flavor: 'Никому не говорите.', objective: { type: 'flag', flag: 'cellar' }, done_text: 'Долг уплачен.' });
  await post('/api/v2/maps', { map: { id: `qj.map.${s}`, name: `Двор ${s}`, grid: { cols: 8, rows: 6, cell_px: 64 }, blocked: Array(6).fill('........'),
    points: [{ id: 'entry1', kind: 'entry', cell: { x: 0, y: 0 } }, { id: 'entry2', kind: 'entry', cell: { x: 0, y: 1 } }, { id: 'exit1', kind: 'exit', cell: { x: 7, y: 5 } }] } });
  const scene = { map_id: `qj.map.${s}`, map_version: 1 };
  await post('/api/v2/campaigns', { campaign: { id: `qj.camp.${s}`, name: `Журнал ${s}`, premise: 'Испытание журнала.',
    party: { min_heroes: 1, max_heroes: 2, allowed_classes: ['class.class.berserker', 'class.class.guardian', 'class.class.envoy'],
      hero_templates: ['hero_template.berserker.raging', 'hero_template.guardian.bulwark', 'hero_template.envoy.skald'] },
    quests: [...['mill', 'cellar', 'oath', 'stock'].map((q) => ({ quest: `qj.${q}.${s}` })), { quest: `qj.motive.${s}`, assigned_to: 'hero_slot', hero_slot: 0 }],
    scenes: [{ ...scene, id: 's1', name: 'Двор мельницы', role: 'start', placements: [{ id: 'miller', ref: `qj.npc.${s}`, cell: { x: 1, y: 1 }, pinned: true }] },
      { ...scene, id: 's2', name: 'Рассвет', role: 'terminal', outcome: 'victory' }],
    transitions: [{ id: 't1', from_scene: 's1', from_point: 'exit1', to_scene: 's2', to_point: 'entry1' }], start_scene: 's1', start_point: 'entry1' } });
  await post(`/api/v2/campaigns/qj.camp.${s}/publish`, {});
  return { id: `qj.camp.${s}`, q: (id: string) => `qj.${id}.${s}` };
}
type Camp = Awaited<ReturnType<typeof publishMill>>;

/** The four quests of the party after «Закрыть подполье», on any screen that lists them. */
async function cards(page: Page, { q }: Camp) {
  const at = (part: string, id: string) => page.getByTestId(`quest-${part}${q(id)}`);
  await expect(at('hint-', 'mill')).toContainText(/жернове/);
  await expect(at('desc-', 'mill')).toHaveCount(0);                             // the same words once
  await expect(at('', 'mill')).not.toContainText(/обязательное|основное/);     // the way on depends on it, whatever the flag says
  await expect(at('', 'cellar')).toContainText('выполнено');
  await expect(at('hint-', 'cellar')).toHaveCount(0);
  await expect(at('result-', 'cellar')).toHaveCount(0);                         // no outcome was written: none is made up
  await expect(at('past-', 'cellar').locator('p')).toBeHidden();
  await expect(at('result-', 'oath')).toHaveText('Итог: Слово возвращено.');
  await expect(at('', 'oath')).toContainText('основное');
  await expect(at('goal-', 'stock')).toContainText('1/2');
  await at('past-', 'cellar').locator('summary').click();
  await expect(at('past-', 'cellar').locator('p')).toHaveText('Не спешите к ларцу.');
}
const free = (page: Page) => page.getByTestId('recap').innerText();

test('§3: the shared map and the phones tell a quest once, a closed one gives no orders, a motive stays private; so after a break', async ({ page: pc, browser, request }) => {
  test.setTimeout(150_000);
  const camp = await publishMill(request, 'grp');
  const { pid, phones } = await phoneGame(browser, pc, camp.id);
  const [one, two] = phones.map((p) => p.page);
  const npc = ((await viewOf(request, pid)).view.npcs as { id: string; pos: { x: number; y: number } }[])[0];
  await tapCell(one.getByTestId('board'), npc.pos.x, npc.pos.y);
  await one.getByTestId(`act-talk-${npc.id}`).tap();
  await one.getByTestId('dlg-cellar').tap();
  await expect(one.getByTestId('dialogue-text')).toContainText('Дело сделано');
  await one.getByTestId('dlg-map').tap();
  await cards(pc, camp);
  await shot(pc, 'q3-host');
  for (const [i, p] of [one, two].entries()) {
    await openSection(p, 'quests', true);
    // the potion is in the first hero's bag; the count of the party's quest is told to everybody, the bag to nobody
    await cards(p, camp);
    expect((await p.getByTestId(`quest-past-${camp.q('cellar')}`).locator('summary').boundingBox())!.height).toBeGreaterThanOrEqual(44);
    await shot(p, `q3-phone-${i + 1}`);
  }
  await expect(one.getByTestId(`quest-${camp.q('motive')}`)).toContainText('Долг уплачен');
  const secret = async (p: Page, token?: string) => `${await p.locator('body').innerText()}${JSON.stringify((await viewOf(request, pid, token)).view)}`;
  expect(await secret(two, await tokenOf(two))).not.toMatch(/Тайный долг|Долг уплачен|Никому не говорите/);
  expect(await pc.locator('body').innerText()).not.toMatch(/Тайный долг|Долг уплачен|Никому не говорите/);

  // a break: every screen recalls the place, the decision and the goal; no hint, no private motive, nobody's bag
  await menuSave(pc);
  await pc.getByTestId('continue').click();
  await pc.getByTestId('continue-phones').click();
  await expect(pc.getByTestId('host-screen')).toBeVisible();
  for (const p of [pc, one, two]) {
    await expect(p.getByTestId('recap')).toBeVisible();
    await expect(p.getByTestId('recap-last')).toContainText('Закрыть подполье');
    expect(await free(p)).not.toMatch(/Тайный|жернов|склянк|зелье/i);
  }
  await shot(pc, 'q3-host-recap');
  await shot(one, 'q3-phone-recap');
  await cards(pc, camp);
  await Promise.all(phones.map((p) => p.ctx.close()));
});

test('§3: the Game Master reads the same cards; a failed quest keeps its real end and no instructions', async ({ page: pc, browser, request }) => {
  test.setTimeout(150_000);
  const camp = await publishMill(request, 'gm');
  const { pid, phones } = await phoneGame(browser, pc, camp.id, 'gm');
  const one = phones[0].page;
  const npc = ((await viewOf(request, pid)).view.npcs as { id: string; pos: { x: number; y: number } }[])[0];
  await tapCell(one.getByTestId('board'), npc.pos.x, npc.pos.y);
  await one.getByTestId(`act-talk-${npc.id}`).tap();
  await one.getByTestId('dlg-cellar').tap();
  await one.getByTestId('dlg-map').tap();
  await pc.getByTestId('gm-left').getByRole('tab', { name: 'Сюжет' }).click();
  await cards(pc, camp);
  await expect(pc.getByTestId(`quest-${camp.q('motive')}`)).toContainText('секретно');
  await shot(pc, 'q3-gm');
  await pc.getByTestId(`quest-fail-${camp.q('mill')}`).click();
  await pc.getByTestId(`quest-fail-confirm-${camp.q('mill')}`).click();
  await openSection(one, 'quests', true);
  for (const p of [pc, one]) {
    const card = p.getByTestId(`quest-${camp.q('mill')}`);
    await expect(card).toContainText('провалено');
    await expect(card).not.toContainText(/Что делать|Итог/);
    await card.locator('summary').click();
    await expect(card.locator('details p')).toHaveText(TWIN);
  }
  await shot(one, 'q3-phone-failed');
  await Promise.all(phones.map((p) => p.ctx.close()));
});
