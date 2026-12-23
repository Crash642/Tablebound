import { expect, test } from '@playwright/test';
import { createCampaign, createMap, exported, members, save, shot } from './author';

/**
 * 0.3.3 W15: an enemy's «Группа добычи» and an encounter's «Группа награды» give nothing in the game, so the forms do not
 * offer them. An older card that has one is opened, edited, saved and exported, and loses nothing.
 */
test.use({ actionTimeout: 15_000 });

test('W15: an old enemy and an old encounter keep their groups through the form and the package', async ({ page, request }) => {
  test.setTimeout(150_000);
  const n = Date.now() % 100000;
  const loot = `e2e.loot.${n}`, foe = `e2e.foe.${n}`, fight = `e2e.fight.${n}`, MAP = `Поляна ${n}`;
  const sample = (await (await request.get('/api/v2/library/definitions?kind=enemy&limit=1')).json()).items[0].id as string;
  const { version: _v, ...enemy } = (await (await request.get(`/api/v2/library/definitions/${sample}`)).json()).definition;
  const post = async (definition: Record<string, unknown>) => {
    const r = await request.post('/api/v2/library/definitions', { data: { definition } });
    expect(r.status(), await r.text()).toBe(201);
  };
  await post({ id: loot, kind: 'group', name: `Добыча ${n}`, purpose: 'loot', members: ['consumable.healing_potion.minor'] });
  await post({ ...enemy, id: foe, name: `Старый волк ${n}`, loot_group: loot });
  await post({ id: fight, kind: 'encounter', name: `Старая засада ${n}`, members: [{ ref: foe, count: 1 }], reward_group: loot });
  const cards = [[foe, 'loot_group'], [fight, 'reward_group']] as const;
  const read = async (id: string) => (await (await request.get(`/api/v2/library/definitions/${id}`)).json()).definition as Record<string, unknown>;

  for (const [id, field] of cards) {
    const was = await read(id);
    await page.goto(`/workshop/content/${id}`);
    const note = page.getByTestId('idle-link');
    await expect(note).toHaveAttribute('data-target', loot);
    await expect(note).toContainText(`Добыча ${n}`);
    const add = page.getByTestId('add-link');                                            // and it is not a link that can be made
    if (await add.count() && await add.isEnabled()) {
      await add.click();
      await expect(page.getByTestId('link-role').locator('option').first()).toBeAttached();
      await expect(page.getByTestId('link-role').locator('option', { hasText: /добыч|наград/i })).toHaveCount(0);
      await page.reload();                                                               // the row without a target is nobody's
      await expect(note).toBeVisible();
    }
    await note.scrollIntoViewIfNeeded();
    await shot(page, `w15-${field}`);
    await page.getByTestId('f-flavor').fill('Дописано после открытия.');
    await page.getByTestId('save').click();
    await expect.poll(async () => (await read(id)).flavor).toBe('Дописано после открытия.');
    const now = await read(id);
    expect({ ...now, flavor: was.flavor, version: was.version }).toEqual(was);           // nothing else moved
    expect(now[field]).toBe(loot);
  }

  // and the package of a campaign carries the old fields with the group itself
  await createMap(page, MAP, [0, 2], [7, 2]);
  await createCampaign(page, `Старая история ${n}`, MAP);
  await page.getByTestId('ws-tab-links').click();
  await page.getByTestId('add-trigger').click();
  await page.getByTestId('trigger-ops-add').selectOption('spawn_encounter');
  await page.getByTestId('trigger-ops').locator('select').first().selectOption(fight);
  await save(page);
  const pack = members(await exported(page));
  for (const [id, field] of cards) expect(pack[`definitions/${id}.json`]).toMatchObject({ [field]: loot, flavor: 'Дописано после открытия.' });
  expect(pack[`definitions/${loot}.json`]).toMatchObject({ purpose: 'loot', members: ['consumable.healing_potion.minor'] });
});
