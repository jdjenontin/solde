import { expect, test, type Locator, type Page } from '@playwright/test';
import path from 'node:path';

// The v3.0 smoke: one pass over the core loop against the built SPA and a
// freshly seeded database — login → first account (welcome) → add expense → import an
// OFX → assign budget — then the budget conservation identity is asserted
// through the API, not the DOM.
//
// All money is integer centimes on the wire; the UI is fr-FR (comma decimal).

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? 'admin@example.com';
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? 'change-me';
const ACCOUNT_NAME = 'Compte courant E2E';

// The seeded month the import fixture's rows fall in; the budget is assigned
// for the current month, which is where the manual expense lands.
const CURRENT_MONTH = new Date().toISOString().slice(0, 7);

type AccountRead = { id: string; name: string; on_budget: boolean; balance: number };
type BudgetMonthRead = {
	ready_to_assign: number;
	categories: { category_id: string; available: number }[];
};

// A shadcn-svelte Select: the trigger is a `combobox` named by its label,
// the options are `role="option"` in a portal outside the dialog.
async function pickOption(page: Page, trigger: Locator, option: string) {
	await trigger.click();
	await page.getByRole('option', { name: option, exact: true }).click();
}

test.describe.configure({ mode: 'serial' });

test('login → welcome → expense → import → budget → conservation holds', async ({ page }) => {
	// ── Login: a fresh instance has no account, so setup comes first ─────
	await page.goto('/login');
	await page.getByLabel('Email').fill(ADMIN_EMAIL);
	await page.getByLabel('Mot de passe').fill(ADMIN_PASSWORD);
	await page.getByRole('button', { name: /se connecter/i }).click();
	await expect(page).toHaveURL(/\/welcome/);

	// ── First on-budget account, with today's balance ────────────────────
	await page.getByRole('radio', { name: /Compte courant/ }).click();
	await page.getByLabel('Nom').fill(ACCOUNT_NAME);
	await page.getByLabel('Solde aujourd’hui').fill('1000,00');
	await page.getByRole('button', { name: 'Créer le compte' }).click();
	const created = page.getByRole('region', { name: 'Comptes créés' });
	await expect(created.getByText(ACCOUNT_NAME)).toBeVisible();
	await expect(created.getByText('1 000,00 €').last()).toBeVisible();

	// ── Enter an expense by hand ─────────────────────────────────────────
	await page.goto('/transactions?new=1');
	const sheet = page.getByRole('dialog', { name: 'Nouvelle transaction' });
	await pickOption(page, sheet.locator('#transaction-account'), ACCOUNT_NAME);
	await sheet.getByLabel('Montant').fill('12,34');
	await pickOption(page, sheet.locator('#transaction-category'), 'Courses');
	await sheet.getByLabel('Bénéficiaire (optionnel)').fill('Boulangerie E2E');
	await sheet.getByRole('button', { name: 'Enregistrer' }).click();
	await expect(sheet).toBeHidden();
	// The register renders rows (desktop) and day-grouped cards (mobile);
	// only one of the two is visible at a given width.
	await expect(page.getByText('Boulangerie E2E').filter({ visible: true }).first()).toBeVisible();

	// ── Import an OFX statement: review, then confirm ────────────────────
	await page.goto('/import');
	await pickOption(page, page.locator('#import-account'), ACCOUNT_NAME);
	await page
		.locator('input[type="file"]')
		.setInputFiles(path.join(import.meta.dirname, 'fixtures', 'statement.ofx'));
	await page.getByRole('button', { name: /Analyser le fichier/ }).click();
	await page.getByRole('button', { name: 'Confirmer l’import (2)' }).click();
	await expect(page.getByRole('button', { name: 'Importer un autre fichier' })).toBeVisible();

	// Both rows landed, once each — FITID is the strong key.
	const ledger = (await (
		await page.request.get('/api/v1/transactions', { params: { limit: 50 } })
	).json()) as { data: { amount: number }[] };
	expect(ledger.data.filter((t) => t.amount === -4560)).toHaveLength(1);
	expect(ledger.data.filter((t) => t.amount === 120_000)).toHaveLength(1);

	// ── Assign money to the envelope the expense hit ─────────────────────
	await page.goto('/budget');
	const assignedInput = page.getByRole('textbox', { name: 'Montant affecté à Courses' });
	await expect(assignedInput).toBeVisible();
	await assignedInput.fill('50,00');
	await assignedInput.blur();
	await expect(page.getByText('37,66 €').filter({ visible: true }).first()).toBeVisible();

	// ── Conservation: ready_to_assign + Σ available = Σ on-budget balances ─
	// Read through the same session the browser holds; a GET needs no CSRF.
	const accounts = (await (await page.request.get('/api/v1/accounts')).json()) as AccountRead[];
	const budget = (await (
		await page.request.get(`/api/v1/budget/${CURRENT_MONTH}`)
	).json()) as BudgetMonthRead;

	const onBudgetBalance = accounts
		.filter((a) => a.on_budget)
		.reduce((sum, a) => sum + a.balance, 0);
	const envelopes = budget.categories.reduce((sum, c) => sum + c.available, 0);

	// 1 000,00 − 12,34 − 45,60 + 1 200,00 = 2 142,06 on the new account.
	const e2eAccount = accounts.find((a) => a.name === ACCOUNT_NAME);
	expect(e2eAccount?.balance).toBe(214_206);
	expect(budget.ready_to_assign + envelopes).toBe(onBudgetBalance);
});
