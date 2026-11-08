import { z } from 'zod';

export const categoryTypes = ['INCOME', 'EXPENSE'] as const;

export const categoryTypeLabels: Record<(typeof categoryTypes)[number], string> = {
	INCOME: 'Revenu',
	EXPENSE: 'Dépense'
};

export const categoryFormSchema = z.object({
	name: z.string().min(1, 'Nom requis'),
	type: z.enum(categoryTypes),
	// `"__none__"` (see NO_PARENT in CategoryFormDialog) stands in for "no
	// parent" — Select's `value` binding needs a plain string, never null.
	parent_id: z.string(),
	rollover_enabled: z.boolean(),
	// CAT-7 — kept out of the envelope budget entirely; its spending flows
	// through Ready-to-Assign instead of an envelope's activity.
	exclude_from_budget: z.boolean(),
	icon: z.string().optional(),
	color: z.string().optional()
});

export type CategoryFormSchema = typeof categoryFormSchema;
