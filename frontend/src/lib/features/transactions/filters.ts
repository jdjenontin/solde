import type { components, operations } from '#lib/api/schema.js';

/** The register's filters are exactly `GET /transactions`'s query params —
 *  the same object a saved search stores (`SavedSearchWrite.filters`, which
 *  the server validates against that query model), and what the URL carries,
 *  so a link, a saved search and the ⌘K palette all land on the same view. */
export type TxnFilters = Omit<
	NonNullable<operations['list_transactions_api_v1_transactions_get']['parameters']['query']>,
	'limit' | 'cursor'
>;

const STRING_KEYS = ['account_id', 'category_id', 'payee_id', 'tag_id', 'status', 'type', 'date_from', 'date_to', 'q'] as const;
const NUMBER_KEYS = ['amount_min', 'amount_max'] as const;

/** What a row counts for in `categoryId`: a split transaction matches the
 *  category filter through its lines, and only those lines are that category's
 *  money — the figure the envelope's activity adds up. With no category it is
 *  the row's own amount. */
export function amountInCategory(t: components['schemas']['TransactionRead'], categoryId?: string | null): number {
	if (!categoryId || !t.is_split) return t.amount;
	return t.splits.reduce((sum, line) => (line.category_id === categoryId ? sum + line.amount : sum), 0);
}

export function filtersFromUrl(params: { get(name: string): string | null }): TxnFilters {
	const out: Record<string, unknown> = {};
	for (const k of STRING_KEYS) {
		const v = params.get(k);
		if (v) out[k] = v;
	}
	for (const k of NUMBER_KEYS) {
		const v = params.get(k);
		if (v !== null && v !== '' && Number.isFinite(Number(v))) out[k] = Number(v);
	}
	if (params.get('has_split') === 'true') out.has_split = true;
	return out as TxnFilters;
}

export function filtersToSearch(filters: TxnFilters): string {
	const params = new URLSearchParams();
	for (const [k, v] of Object.entries(clean(filters))) params.set(k, String(v));
	const s = params.toString();
	return s ? `?${s}` : '';
}

/** Drop empty values, so `{}` means "everything" and two equal views compare equal. */
export function clean(filters: TxnFilters): TxnFilters {
	return Object.fromEntries(
		Object.entries(filters).filter(([, v]) => v !== undefined && v !== null && v !== '' && v !== false)
	) as TxnFilters;
}

export function sameFilters(a: TxnFilters, b: TxnFilters): boolean {
	const x = clean(a);
	const y = clean(b);
	const keys = new Set([...Object.keys(x), ...Object.keys(y)]);
	return [...keys].every((k) => String((x as Record<string, unknown>)[k]) === String((y as Record<string, unknown>)[k]));
}
