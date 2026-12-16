import { expect, test, type Page } from '@playwright/test';

/**
 * U01 — Workshop content through the real UI and the real /api/v2 store:
 * step-by-step creation by kind (no JSON), one edit card, name suggestion + server uniqueness,
 * duplicate, real use (referenced by another definition), where-used and refused delete.
 */
const SHOTS = process.env.UI_EVIDENCE_DIR;
const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: false });
};

async function nextUntil(page: Page, step: string) {
  for (let i = 0; i < 8; i++) {
    if (await page.getByTestId(`step-${step}`).isVisible()) return;
    await page.getByTestId('step-next').click();
  }
  await expect(page.getByTestId(`step-${step}`)).toBeVisible();
}

test('U01: create a weapon step by step, edit in one card, duplicate, use it, delete is refused', async ({ page }) => {
  const N = Date.now() % 100000; // names are unique per run: the store keeps earlier runs' entries
  const BLADE = `Клинок испытателя ${N}`;
  const HERO = `Испытатель ${N}`;
  await page.goto('/');
  await expect(page.getByTestId('menu-workshop')).toBeVisible();
  if (!(await page.request.get('/api/v2/saves').then((r) => r.json())).length) {
    await expect(page.getByTestId('last-save')).toHaveCount(0); // no save -> no empty card
  }
  await shot(page, 'u01-01-main-menu');
  await page.getByTestId('menu-workshop').click();
  await expect(page).toHaveURL(/\/workshop\/campaigns/);
  await page.getByTestId('ws-section-content').click();
  await page.getByTestId('content-create').click();
  await expect(page.getByTestId('kind-picker')).toBeVisible();
  await shot(page, 'u01-02-kind-picker');
  await page.getByTestId('kind-weapon').click();

  // step 1: type
  await expect(page.getByTestId('step-type')).toBeVisible();
  await page.getByTestId('f-category').selectOption('melee');
  await page.getByTestId('step-next').click();
  // step 2: mechanics — typed attack fields, no JSON
  await expect(page.getByTestId('step-mechanics')).toBeVisible();
  await page.getByTestId('f-attack-damage').fill('3');
  await shot(page, 'u01-03-mechanics');
  await page.getByTestId('step-next').click();
  // step 3: autobalance — honest state when the backend has no endpoint
  await expect(page.getByTestId('step-balance')).toBeVisible();
  await expect(page.getByTestId('not-available').or(page.getByTestId('autobalance'))).toBeVisible();
  await page.getByTestId('step-next').click();
  // step 4: description — the system suggests a name
  await expect(page.getByTestId('step-describe')).toBeVisible();
  await expect(page.getByTestId('f-name')).not.toHaveValue('');
  const suggested = await page.getByTestId('f-name').inputValue();
  expect(suggested.length).toBeGreaterThan(0);
  await page.getByTestId('f-name').fill(BLADE);
  await page.getByTestId('f-description').fill('Простой клинок для проверки Мастерской.');
  await nextUntil(page, 'review');
  await shot(page, 'u01-04-review');
  await page.getByTestId('save-new').click();

  // one edit card with all applicable fields
  await expect(page.getByTestId('edit-card')).toBeVisible();
  await expect(page.getByTestId('card-msg')).toBeVisible();
  await expect(page.getByTestId('f-name')).toHaveValue(BLADE);
  await expect(page.getByTestId('f-category')).toBeVisible();
  await expect(page.getByTestId('f-attack-damage')).toHaveValue('3');
  const weaponUrl = page.url();
  await page.getByTestId('f-attack-damage').fill('4');
  await page.getByTestId('save').click();
  await expect(page.getByTestId('card-msg')).toContainText(/Сохранено|Saved/);
  await page.reload();
  await expect(page.getByTestId('f-attack-damage')).toHaveValue('4');
  await shot(page, 'u01-05-edit-card');

  // duplicate: new id, new meaningful unique name
  await page.getByTestId('clone').click();
  await expect(page).not.toHaveURL(weaponUrl);
  await expect(page.getByTestId('edit-card')).toBeVisible();
  const cloneName = await page.getByTestId('f-name').inputValue();
  expect(cloneName).not.toBe(BLADE);
  expect(cloneName).toContain('Клинок испытателя');

  // uniqueness is enforced by the server and shown at the name field
  await page.getByTestId('f-name').fill(`клинок  ИСПЫТАТЕЛЯ ${N}`);
  await page.getByTestId('save').click();
  await expect(page.locator('.field.has-error .field-error')).toContainText(/занят|taken/);
  await shot(page, 'u01-06-name-taken');

  // use it: a class whose starting items reference the weapon
  await page.goto('/workshop/content/new?kind=class');
  await expect(page.getByTestId('step-mechanics')).toBeVisible(); // a class has no type/role step
  await page.getByTestId('f-starting_items').locator('select').selectOption({ label: `${BLADE} · Оружие` });
  await expect(page.getByTestId('f-starting_items')).toContainText(BLADE);
  await nextUntil(page, 'describe');
  await page.getByTestId('f-name').fill(HERO);
  await nextUntil(page, 'review');
  await page.getByTestId('save-new').click();
  await expect(page.getByTestId('edit-card')).toBeVisible();

  // where-used and refused delete on the weapon
  await page.goto(weaponUrl.replace(/\?.*$/, ''));
  await page.getByTestId('where-used').click();
  await expect(page.getByTestId('where-used-list')).toContainText(HERO);
  page.once('dialog', (d) => d.accept());
  await page.getByTestId('delete').click();
  await expect(page.getByTestId('card-msg')).toContainText(/отклонено|refused/);
  await shot(page, 'u01-07-delete-refused');

  // list + filters (kind filter + name search, server-side)
  await page.goto('/workshop/content?kind=weapon');
  await page.getByTestId('content-search').fill(String(N));
  await page.getByTestId('content-search').press('Enter');
  await expect(page.getByTestId('content-items').locator('li')).toHaveCount(2); // the blade and its duplicate
  await expect(page.getByTestId('content-items')).toContainText(BLADE);
  await expect(page.getByTestId('content-items')).not.toContainText(HERO); // the class is filtered out by kind
  await shot(page, 'u01-08-list');
});
