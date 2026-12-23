import { expect, test, type APIRequestContext, type Page } from '@playwright/test';

/**
 * 0.3.3 W23, A09, A14: what «Проверка» tells an author about ways that end — a required quest that can be failed (with an
 * ending for those who failed and without one), a character who leaves on entry with the only key, a number of visits the
 * game never counts to. Both languages; every remark names the thing it is about; the last one is put right from the check.
 */
const SHOTS = process.env.UI_EVIDENCE_DIR;
const shot = async (page: Page, name: string) => { if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` }); };
const sfx = Date.now().toString(36);
const id = (kind: string, x: string) => `${kind}.ends_${x}_${sfx}`;

async function language(request: APIRequestContext, lang: 'ru' | 'en') {
  const s = await (await request.get('/api/settings')).json();
  expect((await request.put('/api/settings', { data: { ...s, language: lang } })).status()).toBe(200);
}

async function create(request: APIRequestContext) {
  const post = async (url: string, data: unknown) => { const r = await request.post(url, { data }); expect(r.status(), await r.text()).toBe(201); };
  const def = (definition: Record<string, unknown>) => post('/api/v2/library/definitions', { definition });
  await post('/api/v2/maps', { map: { id: id('map', 'hall'), name: `Зал ${sfx}`, grid: { cols: 8, rows: 5, cell_px: 64 }, blocked: Array(5).fill('........'),
    points: [{ id: 'in', kind: 'entry', cell: { x: 0, y: 2 } }, { id: 'out', kind: 'exit', cell: { x: 7, y: 2 } }] } });
  await def({ id: id('item', 'key'), kind: 'item', name: `Ключ от ворот ${sfx}` });
  const talk = (x: string, option: Record<string, unknown>) => ({ id: id('dialogue', x), kind: 'dialogue', name: `Разговор ${x} ${sfx}`, universal: false, start: 'a',
    nodes: [{ id: 'a', speaker: 'Староста', text: 'Чего вам?', options: [{ id: 'ask', text: 'Спросить', ...option }, { id: 'bye', text: 'Уйти' }] }] });
  await def(talk('trust', { check: { stat: 'strength', difficulty: 'normal' }, ops: [{ op: 'set_flag', flag: 'won' }] }));
  await def(talk('gate', { ops: [{ op: 'give_item', item: id('item', 'key') }] }));
  await def({ id: id('npc', 'trust'), kind: 'npc', name: `Староста ${sfx}`, role: 'villager', dialogues: [id('dialogue', 'trust')] });
  await def({ id: id('npc', 'gate'), kind: 'npc', name: `Привратник ${sfx}`, role: 'guard', dialogues: [id('dialogue', 'gate')] });
  await def({ id: id('quest', 'trust'), kind: 'quest', name: `Доверие старосты ${sfx}`, activation: 'initial', optional: false, objective: { type: 'flag', flag: 'won' } });
  await def({ id: id('quest', 'well'), kind: 'quest', name: `Дважды к колодцу ${sfx}`, activation: 'initial', optional: false, objective: { type: 'visit', count: 2 } });
  const scene = (x: string, name: string, more: Record<string, unknown> = {}) => ({ id: x, map_id: id('map', 'hall'), map_version: 1, name, ...more });
  const way = (x: string, from_scene: string, to_scene: string, condition: Record<string, unknown> = {}) => ({ id: x, from_scene, from_point: 'out', to_scene, to_point: 'in', two_way: false, condition });
  const campaign = (x: string, more: Record<string, unknown>) => post('/api/v2/campaigns', { campaign: { id: id('camp', x), name: `Проверка ${x} ${sfx}`, premise: 'Проверка концов.',
    start_scene: 'start', start_point: 'in', ...more } });
  const trust = { id: 'p1', ref: id('npc', 'trust'), cell: { x: 3, y: 1 } };
  const dawn = scene('dawn', 'Рассвет', { role: 'terminal', outcome: 'victory' });
  const night = scene('night', 'Долгая ночь', { role: 'terminal', outcome: 'defeat' });
  const quests = [{ quest: id('quest', 'trust') }];
  const win = way('t1', 'start', 'dawn', { quest_done: id('quest', 'trust') });
  await campaign('good', { quests, scenes: [scene('start', 'Площадь', { placements: [trust] }), dawn, night], transitions: [win, way('t2', 'start', 'night')] });
  await campaign('dead', { quests, scenes: [scene('start', 'Площадь', { placements: [trust] }), dawn], transitions: [win] });
  await campaign('gone', { scenes: [scene('start', 'Ворота', { placements: [{ id: 'p1', ref: id('npc', 'gate'), cell: { x: 3, y: 1 } }],
    triggers: [{ id: 'e1', source: 'scene_enter', ops: [{ op: 'npc_state', npc: 'p1', state: 'gone' }] }] }), dawn], transitions: [way('t1', 'start', 'dawn', { has_item: id('item', 'key') })] });
  await campaign('twice', { quests: [{ quest: id('quest', 'well'), scene: 'start' }], scenes: [scene('start', 'Колодец'), dawn], transitions: [way('t1', 'start', 'dawn')] });
}

/** Runs the check of one campaign and returns its rows. */
async function check(page: Page, x: string) {
  await page.goto(`/workshop/campaigns/${encodeURIComponent(id('camp', x))}?tab=check`);
  await page.getByTestId('validate').click();
  await expect(page.getByTestId('check-summary')).toBeVisible();
  return page.getByTestId('issue');
}

test('the check tells a lost quest with an ending from a dead end, and says what to do, in both languages', async ({ page, request }) => {
  test.setTimeout(150_000);                   // eight checks, two languages
  await create(request);
  const said: Record<'ru' | 'en', Record<string, RegExp[]>> = {
    ru: { good: [/«Доверие старосты.*можно провалить навсегда.*Финал и тогда достижим/],
      dead: [/Обязательное задание «Доверие старосты.*застрянет.*Дайте второй способ/, /Любой путь к финалу.*отдельный финал/],
      gone: [/«Ворота → Рассвет».*предмет даёт только персонаж, который уходит/, /«Привратник.*никто не поговорит/],
      twice: [/Задание «Дважды к колодцу.*не закончить.*уменьшите число/] },
    en: { good: [/Доверие старосты.*can be failed for good.*An ending can still be reached/],
      dead: [/Доверие старосты.*stuck for good.*add another way/, /every way to an ending.*an ending for those who failed/],
      gone: [/«Ворота → Рассвет».*Ключ от ворот.*the only one who gives it.*Привратник/, /Привратник.*nobody can talk to them/],
      twice: [/Дважды к колодцу.*asks for 2.*set the number to 1/] },
  };
  try {
    for (const lang of ['ru', 'en'] as const) {
      await language(request, lang);
      for (const [x, texts] of Object.entries(said[lang])) {
        const rows = await check(page, x);
        for (const text of texts) await expect(rows.filter({ hasText: text })).toHaveCount(1);
        // no bare code of a card or a passage reaches the author
        for (const row of await rows.allInnerTexts()) expect(row).not.toMatch(/ends_|\bt1\b/);
        await expect(page.getByTestId('publish')).toBeEnabled({ enabled: x === 'good' });
        await shot(page, `check-${x}-${lang}`);
      }
    }
  } finally {
    await language(request, 'ru');
  }
});

test('a number of visits the game never counts to is put right from the check', async ({ page }) => {
  const row = (await check(page, 'twice')).filter({ hasText: 'Дважды к колодцу' });
  await row.getByTestId('issue-open').click();
  await expect(page.getByTestId('edit-card')).toBeVisible();
  const note = page.getByTestId('objective-count-note');
  await expect(note).toContainText('одно место засчитывается один раз');
  await note.scrollIntoViewIfNeeded();
  await shot(page, 'twice-card');
  await page.getByTestId('objective-count-fix').click();
  await expect(note).toHaveCount(0);
  await page.getByTestId('save').click();
  await expect(page.getByTestId('def-version')).toContainText('изменений нет');
  await check(page, 'twice');
  await expect(page.getByTestId('publish')).toBeEnabled();
  await expect(page.getByTestId('issue').filter({ hasText: 'Дважды к колодцу' })).toHaveCount(0);
});
