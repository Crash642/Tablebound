import { expect, test, type Page } from '@playwright/test';

/**
 * U01 — «Игровой контент» (D4 v3) through the real UI and the real /api/v2 store:
 * the catalogue (categories, server filters), the creation constructor (group → type → ... → server check,
 * nothing preselected, «Далее» blocked with a hint until a conscious choice), properties added one by one,
 * the edit card (quick jumps, save, copy), where-used and a refused delete.
 */
const SHOTS = process.env.UI_EVIDENCE_DIR;
const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: false });
};

/** Presses «Далее» until the wizard shows the given step. */
async function nextUntil(page: Page, step: string) {
  for (let i = 0; i < 12; i++) {
    if (await page.getByTestId(`step-${step}`).isVisible()) return;
    await page.getByTestId('step-next').click();
  }
  await expect(page.getByTestId(`step-${step}`)).toBeVisible();
}

/** Nothing in the visible wizard step is chosen yet and «Далее» explains why it is blocked. */
async function expectNothingChosen(page: Page, step: string) {
  await expect(page.getByTestId(`step-${step}`).locator('[role=radio][aria-checked=true]')).toHaveCount(0);
  await expect(page.getByTestId('step-next')).toBeDisabled();
  await expect(page.getByTestId('next-hint')).toBeVisible();
}

/** Picks the option of a reference <select> labelled «<name> · <kind>» for exactly this name. */
async function selectByName(page: Page, testId: string, name: string) {
  const select = page.getByTestId(testId);
  const option = select.locator('option', { hasText: new RegExp(`^${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')} ·`) });
  await expect(option).toHaveCount(1);
  const value = await option.getAttribute('value');
  await select.selectOption(value!);
}

test('U01a: catalogue categories and filters, an enemy created without any preselection', async ({ page }) => {
  const N = Date.now() % 100000; // names are unique per run: the store keeps earlier runs' entries
  const ENEMY = `Болотный упырь ${N}`;
  await page.goto('/');
  await page.getByTestId('menu-workshop').click();
  await page.getByTestId('ws-section-content').click();
  await expect(page).toHaveURL(/\/workshop\/content/);

  // catalogue: 8 categories with counts, a category narrows the table, the search is server-side
  await expect(page.getByTestId('cat-all')).toBeVisible();
  for (const c of ['items', 'characters', 'world', 'abilities', 'events', 'quests', 'dialogue']) await expect(page.getByTestId(`cat-${c}`)).toBeVisible();
  await expect(page.getByTestId('content-row').first()).toBeVisible();
  await page.getByTestId('cat-characters').click();
  await expect(page).toHaveURL(/cat=characters/);
  await expect(page.getByTestId('result-count')).toBeVisible();
  await shot(page, 'u01-01-catalogue');

  // constructor: group — nothing chosen, «Далее» blocked with a hint
  await page.getByTestId('content-create').click();
  await expect(page).toHaveURL(/\/workshop\/content\/new/);
  await expect(page.getByTestId('create-card')).toBeVisible();
  await expectNothingChosen(page, 'category');
  await page.getByTestId('group-characters').click();
  await expect(page.getByTestId('step-next')).toBeEnabled();
  await page.getByTestId('step-next').click();
  // type — again nothing chosen
  await expectNothingChosen(page, 'type');
  await page.getByTestId('type-enemy').click();
  await page.getByTestId('step-next').click();
  // name and description: a name is required
  await expect(page.getByTestId('step-base')).toBeVisible();
  await expect(page.getByTestId('step-next')).toBeDisabled();
  await page.getByTestId('f-name').fill(ENEMY);
  await page.getByTestId('f-flavor').fill('Сутулая тень из трясины, пахнет тиной.');
  await page.getByTestId('step-next').click();
  // features: the role and the family are both conscious choices; a family of one's own is a slug
  await expectNothingChosen(page, 'meta');
  await expect(page.getByTestId('role-vs-family')).toBeVisible();
  await page.getByTestId('opt-erole-brute').click();
  await expect(page.getByTestId('step-next')).toBeDisabled(); // the family is still open
  await page.getByTestId('esub-own').fill('swamp_ghoul');
  await page.getByTestId('esub-own-use').click();
  await expect(page.getByTestId('esub-own-saved')).toContainText('swamp_ghoul');
  await expect(page.getByTestId('step-next')).toBeEnabled();
  await shot(page, 'u01-02-features');
  await page.getByTestId('step-next').click();
  // properties: the required ones are there from the start
  await expect(page.getByTestId('step-props')).toBeVisible();
  await expect(page.getByTestId('prop-enemy_stats')).toBeVisible();
  await expect(page.getByTestId('prop-enemy_attacks')).toBeVisible();
  await page.getByTestId('step-next').click();
  // autobalance: a server proposal applied to the draft
  await expect(page.getByTestId('step-balance')).toBeVisible();
  await page.getByTestId('ab-propose').click();
  await expect(page.getByTestId('ab-proposal')).toBeVisible();
  await page.getByTestId('apply-balance').click();
  await expect(page.getByTestId('apply-balance')).toBeDisabled();
  await nextUntil(page, 'review');
  // review: the server dry run passes, then it is saved
  await expect(page.getByTestId('review-card')).toContainText(ENEMY);
  await expect(page.getByTestId('review-ok')).toBeVisible();
  await shot(page, 'u01-03-review');
  await page.getByTestId('save-new').click();
  await expect(page.getByTestId('edit-card')).toBeVisible();
  await expect(page).toHaveURL(/\/workshop\/content\/enemy/);
  await page.reload();
  await expect(page.getByTestId('f-name')).toHaveValue(ENEMY);
  await expect(page.getByTestId('def-card')).toBeVisible();
});

test('U01b: gear with properties one by one, edit card jumps and save, copy, where-used, refused delete', async ({ page }) => {
  const N = Date.now() % 100000;
  const GEAR = `Амулет испытателя ${N}`;
  const CLASS = `Испытатель ${N}`;
  await page.goto('/workshop/content/new?kind=gear');
  await expectNothingChosen(page, 'type'); // ?kind= narrows the types, it still is not preselected
  await page.getByTestId('type-gear').click();
  await page.getByTestId('step-next').click();
  await page.getByTestId('f-name').fill(GEAR);
  await page.getByTestId('step-next').click();
  await expectNothingChosen(page, 'meta');
  await page.getByTestId('opt-slot-accessory').click();
  await page.getByTestId('step-next').click();

  // properties are added one by one from the picker and can be removed again
  await expect(page.getByTestId('step-props')).toBeVisible();
  // a gear's blank already carries its defence; everything else is added deliberately
  await expect(page.locator('.prop-card')).toHaveCount(1);
  await expect(page.getByTestId('prop-defense')).toBeVisible();
  await page.getByTestId('add-prop').click();
  await expect(page.getByTestId('prop-picker')).toBeVisible();
  await expect(page.getByTestId('add-prop-defense')).toHaveCount(0); // present properties are not offered again
  await page.getByTestId('add-prop-resist').click();
  await expect(page.getByTestId('prop-resist')).toBeVisible();
  await page.getByTestId('add-prop').click();
  await page.getByTestId('add-prop-gear_stats').click();
  await page.getByTestId('add-prop').click();
  await page.getByTestId('add-prop-gear_movement').click();
  await expect(page.locator('.prop-card')).toHaveCount(4);
  await page.getByTestId('prop-remove-gear_stats').click();
  await expect(page.locator('.prop-card')).toHaveCount(3);
  await shot(page, 'u01-04-props');
  await nextUntil(page, 'review');
  await expect(page.getByTestId('review-ok')).toBeVisible();
  await page.getByTestId('save-new').click();

  // edit card: quick jumps, a change saved and kept after a reload
  await expect(page.getByTestId('edit-card')).toBeVisible();
  const gearUrl = page.url().replace(/\?.*$/, '');
  await page.getByTestId('jump-tags').click();
  await expect(page.getByTestId('sec-tags')).toBeInViewport();
  await page.getByTestId('jump-base').click();
  await expect(page.getByTestId('sec-base')).toBeInViewport();
  await page.getByTestId('f-flavor').fill('Тёплый на ощупь амулет на потемневшей цепочке.');
  await page.getByTestId('save').click();
  await expect(page.getByTestId('card-msg')).toBeVisible();
  await expect(page.getByTestId('card-msg')).not.toHaveClass(/error/);
  await page.reload();
  await expect(page.getByTestId('f-flavor')).toHaveValue('Тёплый на ощупь амулет на потемневшей цепочке.');
  await expect(page.getByTestId('def-version')).toBeVisible();
  await shot(page, 'u01-05-edit-card');

  // copy: a new entity with a new unique name
  await page.getByTestId('clone').click();
  await expect(page).not.toHaveURL(gearUrl);
  await expect(page.getByTestId('f-name')).not.toHaveValue(GEAR); // the copy's card replaces the original's
  await expect(page.getByTestId('f-name')).toHaveValue(/Амулет испытателя/);

  // use it: a class whose starting items link the amulet
  await page.goto('/workshop/content/new?kind=class');
  await page.getByTestId('type-class').click();
  await page.getByTestId('step-next').click();
  await page.getByTestId('f-name').fill(CLASS);
  await nextUntil(page, 'links');
  await page.getByTestId('add-link').click();
  await page.getByTestId('link-role').selectOption('starting_item');
  await selectByName(page, 'link-target', GEAR);
  await expect(page.getByTestId('link-row')).toHaveCount(1);
  await nextUntil(page, 'review');
  await expect(page.getByTestId('review-ok')).toBeVisible();
  await page.getByTestId('save-new').click();
  await expect(page.getByTestId('edit-card')).toBeVisible();

  // where-used lists the class; delete is asked in the app and refused with the reason
  await page.goto(gearUrl);
  await expect(page.getByTestId('where-used-list')).toContainText(CLASS);
  await page.getByTestId('delete').click();
  await expect(page.getByTestId('delete-confirm')).toBeVisible();
  await page.getByTestId('delete-yes').click();
  await expect(page.getByTestId('delete-refused')).toBeVisible();
  await shot(page, 'u01-06-delete-refused');

  // catalogue: category + server search find the amulet and its copy, not the class
  await page.goto('/workshop/content?cat=items');
  await page.getByTestId('content-search').fill(String(N));
  await page.getByTestId('content-search').press('Enter');
  await expect(page.getByTestId('content-row')).toHaveCount(2);
  await expect(page.getByTestId('content-items')).toContainText(GEAR);
  await expect(page.getByTestId('content-items')).not.toContainText(CLASS);
  // row actions: «Изменить» opens the edit card
  await page.getByTestId('content-row').filter({ hasText: GEAR }).first().getByTestId('row-edit').click();
  await expect(page.getByTestId('edit-card')).toBeVisible();
});
