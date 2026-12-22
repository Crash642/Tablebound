import { expect, test } from '@playwright/test';

/**
 * F11 (independent audit adc84fe) through the real dialogue editor and the real store: the node after a failed check
 * (`fail_next`) can be chosen while the option has a check; removing the check clears it (the server would refuse the
 * save otherwise) and the definition still saves; a new option takes the smallest free id (no collision after a
 * middle option was removed). F03: «отдать предмет» next to a required item adds a remove_item of that item.
 */
test('F11: fail_next is chosen with a check, cleared with it, the save is accepted; new option ids never collide', async ({ page }) => {
  const N = Date.now() % 100000;
  const id = `dialogue.e2e_fail_${N}`;
  const definition = {
    id, kind: 'dialogue', name: `Разговор ${N}`, universal: true, start: 'start',
    nodes: [
      { id: 'start', speaker: 'Страж', text: 'Стой, кто идёт?', options: [
        { id: 'o1', text: 'Убедить', check: { stat: 'intellect', difficulty: 'normal' }, next: 'ok', fail_next: 'angry' },
        { id: 'o3', text: 'Уйти', next: null },   // o2 was removed earlier
      ] },
      { id: 'ok', speaker: 'Страж', text: 'Проходи.', options: [] },
      { id: 'angry', speaker: 'Страж', text: 'Прочь!', options: [] },
    ],
  };
  const r = await page.request.post('/api/v2/library/definitions', { data: { definition } });
  expect(r.status(), await r.text()).toBe(201);

  await page.goto(`/workshop/content/${encodeURIComponent(id)}`);
  await expect(page.getByTestId('edit-card')).toBeVisible();
  const fail = page.getByTestId('fail-next-o1');
  await expect(fail).toHaveValue('angry');            // imported fail_next is visible and editable
  await fail.selectOption('ok');
  await expect(fail).toHaveValue('ok');

  // a new option: the free «o2», not «o3» again
  await page.getByTestId('add-option-start').click();
  await expect(page.getByTestId('dlg-option-id')).toHaveCount(3);
  await expect(page.getByTestId('dlg-option-id').nth(2)).toHaveValue('o2');
  await page.getByTestId('dlg-option').nth(2).getByRole('textbox', { name: /Текст|Text/ }).fill('Промолчать');

  // removing the check clears fail_next (and says so); the definition saves
  await page.getByTestId('dlg-option').first().getByTestId('check-remove').click();
  await expect(page.getByTestId('fail-next-o1')).toHaveCount(0);
  await expect(page.getByTestId('ws-toast')).toContainText('o1');
  await page.getByTestId('save').click();
  await expect(page.getByTestId('card-msg')).toBeVisible();
  await expect(page.getByTestId('card-msg')).not.toHaveClass(/error/);
  const stored = await (await page.request.get(`/api/v2/library/definitions/${encodeURIComponent(id)}`)).json();
  const opts = (stored.definition ?? stored).nodes[0].options as { id: string; check?: unknown; fail_next?: string | null }[];
  expect(opts.map((o) => o.id)).toEqual(['o1', 'o3', 'o2']);
  expect(opts[0].check ?? null).toBeNull();
  expect(opts[0].fail_next ?? null).toBeNull();
});

test('F03: «show» vs «give» — the give toggle next to a required item adds / removes a remove_item op of that item', async ({ page }) => {
  const N = Date.now() % 100000;
  const id = `dialogue.e2e_give_${N}`;
  const POTION = 'consumable.healing_potion.minor';
  const definition = {
    id, kind: 'dialogue', name: `Обмен ${N}`, universal: true, start: 'start',
    nodes: [{ id: 'start', speaker: 'Леший', text: 'Что принёс?', options: [
      { id: 'show', text: 'Показать зелье', condition: { has_item: POTION }, next: null },
    ] }],
  };
  const r = await page.request.post('/api/v2/library/definitions', { data: { definition } });
  expect(r.status(), await r.text()).toBe(201);
  await page.goto(`/workshop/content/${encodeURIComponent(id)}`);
  const give = page.getByTestId('give-show');
  await expect(give).not.toBeChecked();
  await expect(page.getByTestId('opt-give-show')).toContainText(/только показать|only show/i);
  const opRows = page.getByTestId('dlg-option').first().locator('.op-row');
  await expect(opRows).toHaveCount(0);
  await give.check();
  await expect(opRows).toHaveCount(1);
  await expect(opRows.first()).toContainText(/Забрать предмет|Take item/);
  await expect(page.getByTestId('opt-give-show')).toContainText(/переходит собеседнику|hands the item over/i);
  await give.uncheck();
  await expect(opRows).toHaveCount(0);
});

test('0.3.3: another opening line by a condition and a character that falls silent are edited and kept', async ({ page }) => {
  const N = Date.now() % 100000;
  const id = `dialogue.e2e_start_${N}`;
  const definition = {
    id, kind: 'dialogue', name: `Мельник ${N}`, universal: true, start: 'start',
    nodes: [
      { id: 'start', speaker: 'Мельник', text: 'Вы от старосты?', options: [{ id: 'o1', text: 'Да', next: null }] },
      { id: 'later', speaker: 'Мельник', text: 'Я уже всё рассказал.', options: [] },
    ],
  };
  const r = await page.request.post('/api/v2/library/definitions', { data: { definition } });
  expect(r.status(), await r.text()).toBe(201);
  await page.goto(`/workshop/content/${encodeURIComponent(id)}`);
  await expect(page.getByTestId('edit-card')).toBeVisible();

  // a second visit opens with the other line when the story has its flag
  await page.getByTestId('add-start').click();
  await expect(page.getByTestId('dlg-start-node-0')).toHaveValue('later');
  const start = page.getByTestId('dlg-start');
  await start.getByRole('button', { name: /условие|condition/i }).click();
  await start.getByLabel(/^(Флаг установлен|Flag is set)/).fill('miller_told');

  // the answer makes the miller fall silent
  const answer = page.getByTestId('dlg-option').first();
  await answer.locator('select').filter({ has: page.locator('option[value="npc_state"]') }).last().selectOption('npc_state');
  await answer.getByLabel(/код на сцене|code on the scene/).fill('miller');
  await expect(answer.getByLabel(/что делает|what it does/)).toHaveValue('silent');
  await page.getByTestId('save').click();
  await expect(page.getByTestId('card-msg')).toBeVisible();
  await expect(page.getByTestId('card-msg')).not.toHaveClass(/error/);

  await page.reload();
  await expect(page.getByTestId('dlg-start-node-0')).toHaveValue('later');
  const stored = await (await page.request.get(`/api/v2/library/definitions/${encodeURIComponent(id)}`)).json();
  const d = stored.definition ?? stored;
  expect(d.starts).toHaveLength(1);
  expect(d.starts[0]).toMatchObject({ node: 'later', condition: { flag: 'miller_told' } });
  expect(d.nodes[0].options[0].ops).toEqual([expect.objectContaining({ op: 'npc_state', npc: 'miller', state: 'silent' })]);
});
