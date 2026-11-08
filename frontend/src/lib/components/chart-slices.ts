export type ChartSlice = { key: string; name: string; amount: number };

/** Design system §2 categorical palette, read from the tokens so light and
 *  dark each get their own validated steps. The slot order is fixed — slot N
 *  means "series N", never re-sorted, never cycled. */
export const CHART_PALETTE = Array.from({ length: 8 }, (_, i) => `var(--chart-cat-${i + 1})`);

export type FoldedSlice = ChartSlice & { color: string; pct: number };

/** Assign palette slots in the order given, folding the tail into "Autres"
 *  past `maxSlices` rather than reusing a hue. Shared by every chart so that
 *  invariant lives in one place. */
export function foldSlices(
	slices: ChartSlice[],
	maxSlices = 7
): { rows: FoldedSlice[]; total: number } {
	const visible = slices.slice(0, maxSlices);
	const rest = slices.slice(maxSlices).reduce((sum, s) => sum + s.amount, 0);
	const kept: ChartSlice[] = rest > 0 ? [...visible, { key: '__rest__', name: 'Autres', amount: rest }] : visible;
	const total = kept.reduce((sum, r) => sum + r.amount, 0);
	return {
		rows: kept.map((row, i) => ({
			...row,
			color: CHART_PALETTE[i],
			pct: total > 0 ? (row.amount / total) * 100 : 0
		})),
		total
	};
}
