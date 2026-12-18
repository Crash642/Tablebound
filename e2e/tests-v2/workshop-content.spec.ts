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
  // step 3: autobalance — live assessment of the draft, then a request in human terms → server proposal
  await expect(page.getByTestId('step-balance')).toBeVisible();
  await expect(page.getByTestId('ab-verdict')).toBeVisible();
  // a fake drawback is refused by the server: two real counterweights asked for a much stronger blade
  await page.getByTestId('ab-tier').selectOption('fine');
  await page.getByTestId('ab-properties-damage').fill('8');
  await page.getByTestId('ab-propose').click();
  await expect(page.getByTestId('ab-proposal')).toBeVisible();
  await shot(page, 'u01-03b-autobalance-request');
  await page.getByTestId('ab-properties-damage').fill('1');
  await page.getByTestId('ab-counterweights-two_handed').check();
  await page.getByTestId('ab-propose').click();
  await expect(page.getByTestId('ab-proposal')).toHaveClass(/ok/);
  await expect(page.getByTestId('ab-proposal')).toContainText(/Противовес|двуруч/i);
  await page.getByTestId('apply-balance').click();
  await expect(page.getByTestId('ab-verdict')).toHaveAttribute('data-verdict', /^(ok|weak|strong)$/);
  await shot(page, 'u01-03c-autobalance-applied');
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
  const proposedDamage = await page.getByTestId('f-attack-damage').inputValue(); // the applied proposal
  expect(Number(proposedDamage)).toBeGreaterThan(0);
  const weaponUrl = page.url();
  const edited = String(Math.max(1, Number(proposedDamage) - 1));
  await page.getByTestId('f-attack-damage').fill(edited);
  await expect(page.getByTestId('ab-verdict')).toBeVisible(); // live assessment in the edit card
  await page.getByTestId('save').click();
  await expect(page.getByTestId('card-msg')).toContainText(/Сохранено|Saved/);
  await page.reload();
  await expect(page.getByTestId('f-attack-damage')).toHaveValue(edited);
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

  // validate before save while creating: the dry run finds the taken name, nothing is written
  await page.goto('/workshop/content/new?kind=weapon');
  await nextUntil(page, 'describe');
  await page.getByTestId('f-name').fill(BLADE);
  await nextUntil(page, 'review');
  await page.getByTestId('save-new').click();
  await expect(page.getByTestId('def-report')).toBeVisible();
  await expect(page.getByTestId('def-report')).toContainText(/name_taken/);
  await expect(page.getByTestId('save-error')).toBeVisible();
  await expect(page).toHaveURL(/content\/new/);
  await shot(page, 'u01-06b-validate-before-save');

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
  await page.getByTestId('delete').click();
  await expect(page.getByTestId('delete-confirm')).toBeVisible();   // asked inside the app, no native confirm
  await page.getByTestId('delete-yes').click();
  await expect(page.getByTestId('card-msg')).toContainText(/отклонено|refused/);
  await shot(page, 'u01-07-delete-refused');

  // list + filters (kind filter + name search, server-side)
  await page.goto('/workshop/content?kind=weapon');
  await page.getByTestId('content-search').fill(String(N));
  await page.getByTestId('content-search').press('Enter');
  await expect(page.getByTestId('content-row')).toHaveCount(2); // the blade and its duplicate
  await expect(page.getByTestId('content-items')).toContainText(BLADE);
  await expect(page.getByTestId('content-items')).not.toContainText(HERO); // the class is filtered out by kind
  await shot(page, 'u01-08-list');
});
