/** Envelope display maths, shared by the budget table, the budget month
 *  header and the dashboard snapshot. Everything here is derived from what
 *  `BudgetCategoryRead` already carries — no extra API surface, no money
 *  written. The conservation identity stays the backend's business. */

/** How far past the month's pace an envelope must be before it earns an amber
 *  flag. A little slack, so a single big shop early in the month doesn't cry
 *  wolf. */
const PACE_MARGIN = 0.15;

export type EnvelopeKind = 'ok' | 'pace' | 'spent' | 'over';

/** How far through `month` (`YYYY-MM`) today is, as 0…1 — or `null` when it
 *  isn't the current month. A pace marker on a closed or future month would
 *  compare spending against a date that hasn't happened. */
export function monthPace(month: string, now: Date = new Date()): number | null {
	const [year, m] = month.split('-').map(Number);
	if (year !== now.getFullYear() || m !== now.getMonth() + 1) return null;
	const daysInMonth = new Date(year, m, 0).getDate();
	return now.getDate() / daysInMonth;
}

/** The money that sat in the envelope this month: what's left, plus what went
 *  out. Derived rather than read off `assigned`, which misses any balance
 *  rolled over from last month — a holiday envelope holding 620 € on a 0 €
 *  allocation would otherwise measure as empty. */
export function envelopeFunds(available: number, activity: number): number {
	return available - activity;
}

/** Share of those funds already spent, 0…1 (1 = empty or overspent). */
export function envelopeRatio(available: number, activity: number): number {
	const funds = envelopeFunds(available, activity);
	if (funds <= 0) return available < 0 ? 1 : 0;
	return Math.min(1, Math.max(0, -activity) / funds);
}

/** The envelope's display state.
 *
 *  Amber means "at this rate you run out before the month does" — deliberately
 *  *not* "≥ 80 % spent", which in zero-based budgeting flags success (an
 *  envelope emptied on purpose) and every fixed bill paid on the 1st. An
 *  envelope drawn exactly to zero reads as `spent`, a quiet state, not a
 *  warning. Rollover envelopes never earn `pace`: a savings envelope isn't
 *  drawn down linearly, so month-pace says nothing about it. */
export function envelopeKind(
	available: number,
	activity: number,
	{ pace = null, rolloverEnabled = false }: { pace?: number | null; rolloverEnabled?: boolean } = {}
): EnvelopeKind {
	if (available < 0) return 'over';
	if (available === 0 && activity !== 0) return 'spent';
	if (pace === null || rolloverEnabled) return 'ok';
	return envelopeRatio(available, activity) >= pace + PACE_MARGIN ? 'pace' : 'ok';
}

/** Pill copy for the states worth naming; `ok` stays silent. */
export const ENVELOPE_CHIP: Record<EnvelopeKind, string | null> = {
	ok: null,
	pace: 'Rythme',
	spent: 'Épuisé',
	over: 'Dépassé'
};
