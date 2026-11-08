import { z } from 'zod';
import { parseAmountToCentimes } from '#lib/money.js';

export const goalStatuses = ['ACTIVE', 'COMPLETED', 'ARCHIVED'] as const;

export const goalStatusLabels: Record<(typeof goalStatuses)[number], string> = {
	ACTIVE: 'En cours',
	COMPLETED: 'Atteint',
	ARCHIVED: 'Archivé'
};

export const goalFormSchema = z.object({
	name: z.string().min(1, 'Nom requis'),
	target_amount: z
		.string()
		.min(1, 'Montant requis')
		.refine((v) => {
			const cents = parseAmountToCentimes(v);
			return cents !== null && cents > 0;
		}, 'Montant invalide (ex. 1234,56)'),
	target_date: z.string().optional(),
	status: z.enum(goalStatuses)
});

export type GoalFormSchema = typeof goalFormSchema;
