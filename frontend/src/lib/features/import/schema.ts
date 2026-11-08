import type { components } from '#lib/api/schema.js';

type CsvMapping = components['schemas']['CsvMapping'];

export const importClassifications = ['NEW', 'DUPLICATE', 'NEEDS_REVIEW'] as const;

export type Classification = (typeof importClassifications)[number];

export const classificationLabels: Record<Classification, string> = {
	NEW: 'Nouvelle',
	DUPLICATE: 'Doublon',
	NEEDS_REVIEW: 'À vérifier'
};

// Status pills (design system §5): tinted, low-contrast chips. `NEW` uses the
// primary tint (informational, not alarming), a duplicate is quiet muted, and
// only "à vérifier" — the one that actually wants attention — takes warning
// amber. Nothing here is red: an expense being imported is not an error.
export const classificationChipClass: Record<Classification, string> = {
	NEW: 'bg-primary/10 text-primary',
	DUPLICATE: 'bg-muted text-muted-foreground',
	NEEDS_REVIEW: 'bg-warning-bg text-warning'
};

// A row's default commit action when the user hasn't touched it — mirrors
// the backend's default (`app/services/imports.py::_DEFAULT_ACTION`): only
// confirmed duplicates are skipped by default.
export const defaultActionForClassification: Record<Classification, 'import' | 'skip'> = {
	NEW: 'import',
	NEEDS_REVIEW: 'import',
	DUPLICATE: 'skip'
};

/** The mapping form's own shape: every field is a string so it can bind
 * directly to inputs/selects. `description_columns` is comma-separated. */
export type MappingForm = {
	date_column: string;
	date_format: string;
	description_columns: string;
	amount_column: string;
	debit_column: string;
	credit_column: string;
	delimiter: string;
};

export const emptyMappingForm: MappingForm = {
	date_column: '',
	date_format: '%d/%m/%Y',
	description_columns: '',
	amount_column: '',
	debit_column: '',
	credit_column: '',
	delimiter: ''
};

/** Turn the backend's auto-detected mapping into the form's string shape. */
export function mappingToForm(mapping: CsvMapping): MappingForm {
	return {
		date_column: mapping.date_column ?? '',
		date_format: mapping.date_format ?? '%d/%m/%Y',
		description_columns: (mapping.description_columns ?? []).join(', '),
		amount_column: mapping.amount_column ?? '',
		debit_column: mapping.debit_column ?? '',
		credit_column: mapping.credit_column ?? '',
		delimiter: mapping.delimiter ?? ''
	};
}

/** Back to the wire shape. A signed amount column and a debit/credit pair are
 * mutually exclusive — sending both would double-count every row. */
export function formToMapping(form: MappingForm): CsvMapping {
	return {
		date_column: form.date_column,
		date_format: form.date_format,
		description_columns: form.description_columns
			.split(',')
			.map((s) => s.trim())
			.filter(Boolean),
		amount_column: form.amount_column || null,
		debit_column: form.amount_column ? null : form.debit_column || null,
		credit_column: form.amount_column ? null : form.credit_column || null,
		delimiter: form.delimiter || null
	};
}

/** Which mapped field each detected header feeds, for the preview table's
 * `Colonne → Champ` annotations. */
export function targetByHeader(form: MappingForm): Record<string, string> {
	const targets: [string, string][] = [
		[form.date_column, 'Date'],
		[form.amount_column, 'Montant'],
		[form.debit_column, 'Débit'],
		[form.credit_column, 'Crédit'],
		...form.description_columns
			.split(',')
			.map((s) => s.trim())
			.filter(Boolean)
			.map((c): [string, string] => [c, 'Libellé'])
	];
	return Object.fromEntries(targets.filter(([header]) => header));
}
