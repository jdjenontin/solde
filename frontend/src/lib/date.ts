const formatter = new Intl.DateTimeFormat('fr-FR');

const monthFormatter = new Intl.DateTimeFormat('fr-FR', {
	month: 'long',
	year: 'numeric',
	timeZone: 'UTC'
});

const shortMonthFormatter = new Intl.DateTimeFormat('fr-FR', {
	month: 'short',
	timeZone: 'UTC'
});

/** The current budget month as the wire format the API expects (`2026-07`). */
export function currentMonth(): string {
	const now = new Date();
	return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
}

/** Shift a `YYYY-MM` month by `delta` months. */
export function shiftMonth(month: string, delta: number): string {
	const [year, m] = month.split('-').map(Number);
	const shifted = new Date(Date.UTC(year, m - 1 + delta, 1));
	return `${shifted.getUTCFullYear()}-${String(shifted.getUTCMonth() + 1).padStart(2, '0')}`;
}

/** Render a `YYYY-MM` month as `Juillet 2026`. */
export function monthLabel(month: string): string {
	const [year, m] = month.split('-').map(Number);
	const label = monthFormatter.format(new Date(Date.UTC(year, m - 1, 1)));
	return label.charAt(0).toUpperCase() + label.slice(1);
}

/** Render a `YYYY-MM` month as `juil.` — for a chart axis, where a dozen
 * `Juillet 2026`s would collide. */
export function monthShortLabel(month: string): string {
	const [year, m] = month.split('-').map(Number);
	return shortMonthFormatter.format(new Date(Date.UTC(year, m - 1, 1)));
}

/** The calendar bounds of a `YYYY-MM` month as wire dates — what the
 * transaction filters expect when drilling into a period. */
export function monthDateRange(month: string): { from: string; to: string } {
	const [year, m] = month.split('-').map(Number);
	const padded = String(m).padStart(2, '0');
	const lastDay = new Date(Date.UTC(year, m, 0)).getUTCDate();
	return { from: `${year}-${padded}-01`, to: `${year}-${padded}-${String(lastDay).padStart(2, '0')}` };
}

/** Format an ISO date from the wire (`2026-07-30`) as `30/07/2026`.
 * Parsed as a plain calendar date — `new Date('2026-07-30')` would be UTC
 * midnight and could render as the previous day west of Greenwich. */
export function formatDate(iso: string): string {
	const [year, month, day] = iso.slice(0, 10).split('-').map(Number);
	if (!year || !month || !day) return iso;
	return formatter.format(new Date(year, month - 1, day));
}

const dayFormatter = new Intl.DateTimeFormat('fr-FR', {
	weekday: 'short',
	day: 'numeric',
	month: 'short',
	year: 'numeric',
	timeZone: 'UTC'
});

/** Render an ISO date as `lun. 30 juil. 2026` — for stepping through a daily
 * series, where the weekday is what tells two neighbouring points apart. */
export function dayLabel(iso: string): string {
	const [year, month, day] = iso.slice(0, 10).split('-').map(Number);
	return dayFormatter.format(new Date(Date.UTC(year, month - 1, day)));
}

/** DASH-5 — the range presets offered wherever a `DateRangePicker` sits.
 * `all` is the empty range: no bounds sent, the API returns everything. */
export const dateRangePresets = [
	{ id: 'this-month', label: 'Ce mois' },
	{ id: 'last-month', label: 'Mois dernier' },
	{ id: 'quarter', label: 'Ce trimestre' },
	{ id: 'year', label: 'Cette année' },
	{ id: 'all', label: 'Tout' }
] as const;

export type DateRangePresetId = (typeof dateRangePresets)[number]['id'];

function isoDate(year: number, monthIndex: number, day: number): string {
	// Local calendar arithmetic, serialised by hand — `toISOString()` would
	// shift the day west of Greenwich.
	const d = new Date(year, monthIndex, day);
	return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

/** Today as a wire date (`2026-10-25`), local calendar. */
export function todayIso(now: Date = new Date()): string {
	return isoDate(now.getFullYear(), now.getMonth(), now.getDate());
}

/** The wire bounds of a preset, relative to `now` (local calendar). */
export function presetDateRange(
	preset: DateRangePresetId,
	now: Date = new Date()
): { from: string; to: string } {
	const y = now.getFullYear();
	const m = now.getMonth();
	switch (preset) {
		case 'this-month':
			return { from: isoDate(y, m, 1), to: isoDate(y, m + 1, 0) };
		case 'last-month':
			return { from: isoDate(y, m - 1, 1), to: isoDate(y, m, 0) };
		case 'quarter': {
			const start = m - (m % 3);
			return { from: isoDate(y, start, 1), to: isoDate(y, start + 3, 0) };
		}
		case 'year':
			return { from: isoDate(y, 0, 1), to: isoDate(y, 12, 0) };
		case 'all':
			return { from: '', to: '' };
	}
}

/** DASH-5 for the trend reports (`/networth`, `/reports/cash-flow`), whose
 * bounds are `YYYY-MM` months. `from` is `undefined` for the API default
 * (trailing 12 months). */
export const monthRangePresets = [
	{ id: '12m', label: '12 mois' },
	{ id: 'year', label: 'Cette année' },
	{ id: '24m', label: '24 mois' },
	{ id: '5y', label: '5 ans' }
] as const;

export type MonthRangePresetId = (typeof monthRangePresets)[number]['id'];

export function presetMonthRange(preset: MonthRangePresetId): { from?: string; to: string } {
	const to = currentMonth();
	switch (preset) {
		case '12m':
			return { to };
		case 'year':
			return { from: `${to.slice(0, 4)}-01`, to };
		case '24m':
			return { from: shiftMonth(to, -23), to };
		case '5y':
			return { from: shiftMonth(to, -59), to };
	}
}
