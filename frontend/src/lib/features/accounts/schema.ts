import { z } from 'zod';
import { parseAmountToCentimes } from '#lib/money.js';

export const accountTypes = [
	'CASH',
	'CHECKING',
	'SAVINGS',
	'CREDIT_CARD',
	'LOAN',
	'INVESTMENT',
	'RECEIVABLE',
	'OTHER'
] as const;

export const accountTypeLabels: Record<(typeof accountTypes)[number], string> = {
	CASH: 'Espèces',
	CHECKING: 'Compte courant',
	SAVINGS: 'Épargne',
	CREDIT_CARD: 'Carte de crédit',
	LOAN: 'Prêt',
	INVESTMENT: 'Investissement',
	RECEIVABLE: 'Créance',
	OTHER: 'Autre'
};

export const accountFormSchema = z.object({
	name: z.string().min(1, 'Nom requis'),
	type: z.enum(accountTypes),
	opening_balance: z
		.string()
		.min(1, 'Montant requis')
		.refine((v) => parseAmountToCentimes(v) !== null, 'Montant invalide (ex. 1234,56)'),
	opening_date: z.string().min(1, 'Date requise'),
	on_budget: z.boolean(),
	is_liability: z.boolean(),
	description: z.string().optional()
});

export type AccountFormSchema = typeof accountFormSchema;
