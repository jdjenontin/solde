import { z } from 'zod';

export const ruleFields = ['DESCRIPTION', 'PAYEE', 'AMOUNT'] as const;
export type RuleField = (typeof ruleFields)[number];

export const ruleFieldLabels: Record<RuleField, string> = {
	DESCRIPTION: 'Libellé',
	PAYEE: 'Bénéficiaire',
	AMOUNT: 'Montant'
};

export const textOperators = ['CONTAINS', 'EQUALS', 'REGEX'] as const;
export const amountOperators = ['EQUALS', 'RANGE'] as const;
export type RuleOperator = (typeof textOperators)[number] | (typeof amountOperators)[number];

export const ruleOperatorLabels: Record<RuleOperator, string> = {
	CONTAINS: 'contient',
	EQUALS: 'est exactement',
	REGEX: 'correspond à (regex)',
	RANGE: 'est compris entre'
};

/** Which operators a field allows — mirrors the server's validation, so the
 * form can't offer a combination the API would reject. */
export function operatorsFor(field: RuleField): readonly RuleOperator[] {
	return field === 'AMOUNT' ? amountOperators : textOperators;
}

export const ruleFormSchema = z.object({
	name: z.string().optional(),
	priority: z.number().int().min(0).max(9999),
	is_active: z.boolean(),
	set_category_id: z.string(),
	set_payee_id: z.string(),
	add_tag_ids: z.array(z.string()),
	exclude: z.boolean()
});

export type RuleFormSchema = typeof ruleFormSchema;

/** A condition as the form holds it: amounts stay as typed French text until
 * submit, where they become integer centimes. */
export type ConditionDraft = {
	field: RuleField;
	op: RuleOperator;
	value: string;
	amount_min: string;
	amount_max: string;
};

export function emptyCondition(): ConditionDraft {
	return { field: 'DESCRIPTION', op: 'CONTAINS', value: '', amount_min: '', amount_max: '' };
}
