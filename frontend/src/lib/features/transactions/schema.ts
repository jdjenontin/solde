import { z } from 'zod';
import { parseAmountToCentimes } from '#lib/money.js';

export const ALL = '__all__';

export const transactionTypes = ['INCOME', 'EXPENSE'] as const;

export const transactionTypeLabels: Record<(typeof transactionTypes)[number], string> = {
	INCOME: 'Revenu',
	EXPENSE: 'Dépense'
};

export const transactionStatuses = ['PENDING', 'CLEARED', 'RECONCILED'] as const;

export const transactionStatusLabels: Record<(typeof transactionStatuses)[number], string> = {
	PENDING: 'En attente',
	CLEARED: 'Pointée',
	RECONCILED: 'Rapprochée'
};

// Clicking a status badge cycles to the next state in this order.
export const nextStatus: Record<(typeof transactionStatuses)[number], (typeof transactionStatuses)[number]> = {
	PENDING: 'CLEARED',
	CLEARED: 'RECONCILED',
	RECONCILED: 'PENDING'
};

const splitLineSchema = z.object({
	category_id: z.string().min(1, 'Catégorie requise'),
	amount: z
		.string()
		.min(1, 'Montant requis')
		.refine((v) => parseAmountToCentimes(v) !== null, 'Montant invalide (ex. 12,34)')
});

export const transactionFormSchema = z
	.object({
		account_id: z.string().min(1, 'Compte requis'),
		type: z.enum(transactionTypes),
		date: z.string().min(1, 'Date requise'),
		amount: z
			.string()
			.min(1, 'Montant requis')
			.refine((v) => parseAmountToCentimes(v) !== null, 'Montant invalide (ex. 12,34)'),
		is_split: z.boolean(),
		category_id: z.string(),
		splits: z.array(splitLineSchema),
		payee_name: z.string().optional(),
		note: z.string().optional(),
		tag_ids: z.array(z.string())
	})
	.superRefine((data, ctx) => {
		if (data.is_split) {
			if (data.splits.length < 2) {
				ctx.addIssue({
					code: 'custom',
					path: ['splits'],
					message: 'Ajoutez au moins deux lignes pour diviser la transaction.'
				});
			}
		} else if (data.type === 'EXPENSE' && !data.category_id) {
			ctx.addIssue({
				code: 'custom',
				path: ['category_id'],
				message: 'Catégorie requise pour une dépense.'
			});
		}
	});

export type TransactionFormSchema = typeof transactionFormSchema;

export const transferFormSchema = z
	.object({
		from_account_id: z.string().min(1, 'Compte source requis'),
		to_account_id: z.string().min(1, 'Compte destination requis'),
		amount: z
			.string()
			.min(1, 'Montant requis')
			.refine((v) => parseAmountToCentimes(v) !== null, 'Montant invalide (ex. 12,34)'),
		date: z.string().min(1, 'Date requise'),
		note: z.string().optional()
	})
	.refine((data) => data.from_account_id !== data.to_account_id, {
		message: 'Choisissez deux comptes différents.',
		path: ['to_account_id']
	});

export type TransferFormSchema = typeof transferFormSchema;
