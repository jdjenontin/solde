import { z } from 'zod';

export const frequencies = ['DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY'] as const;
export type Frequency = (typeof frequencies)[number];

export const frequencyLabels: Record<Frequency, string> = {
	DAILY: 'Chaque jour',
	WEEKLY: 'Chaque semaine',
	MONTHLY: 'Chaque mois',
	YEARLY: 'Chaque année'
};

export const monthlyModes = ['DAY_OF_MONTH', 'LAST_DAY'] as const;
export type MonthlyMode = (typeof monthlyModes)[number];

export const endModes = ['NEVER', 'COUNT', 'UNTIL'] as const;
export type EndMode = (typeof endModes)[number];

export const scheduleFormSchema = z.object({
	account_id: z.string().min(1, 'Compte requis'),
	type: z.enum(['INCOME', 'EXPENSE']),
	amount: z.string().min(1, 'Montant requis'),
	category_id: z.string(),
	payee_name: z.string().optional(),
	description: z.string().optional(),
	dtstart: z.string().min(1, 'Date de début requise'),
	frequency: z.enum(frequencies),
	interval: z.number().int().min(1).max(99),
	monthly_mode: z.enum(monthlyModes),
	end_mode: z.enum(endModes),
	end_count: z.number().int().min(1).max(999),
	end_until: z.string(),
	auto_post: z.boolean()
});

export type ScheduleFormSchema = typeof scheduleFormSchema;

/** Build an RFC 5545 RRULE from the form's plain-language fields.
 *
 * `DTSTART` is deliberately **not** included — the API keeps the start date in
 * its own `dtstart` column and rejects a rule that carries one, so the two can
 * never disagree about when the series begins. */
export function buildRrule(input: {
	frequency: Frequency;
	interval: number;
	monthly_mode: MonthlyMode;
	dtstart: string;
	end_mode: EndMode;
	end_count: number;
	end_until: string;
}): string {
	const parts = [`FREQ=${input.frequency}`];
	if (input.interval > 1) parts.push(`INTERVAL=${input.interval}`);

	if (input.frequency === 'MONTHLY') {
		// "The end of the month" has to be BYMONTHDAY=-1: a rule pinned to the
		// 31st has no occurrence at all in a 30-day month (RFC 5545 skips it),
		// which is never what someone scheduling rent means.
		if (input.monthly_mode === 'LAST_DAY') {
			parts.push('BYMONTHDAY=-1');
		} else if (input.dtstart) {
			parts.push(`BYMONTHDAY=${Number(input.dtstart.slice(8, 10))}`);
		}
	}

	if (input.end_mode === 'COUNT') {
		parts.push(`COUNT=${input.end_count}`);
	} else if (input.end_mode === 'UNTIL' && input.end_until) {
		parts.push(`UNTIL=${input.end_until.replaceAll('-', '')}T000000Z`);
	}

	return `RRULE:${parts.join(';')}`;
}

/** Read an existing rule back into the form's fields, so editing a schedule
 * doesn't force the user to rebuild it. Anything the builder can't express
 * round-trips as-is via `raw`. */
export function parseRrule(rrule: string): {
	frequency: Frequency;
	interval: number;
	monthly_mode: MonthlyMode;
	end_mode: EndMode;
	end_count: number;
	end_until: string;
	supported: boolean;
} {
	const parts = new Map(
		rrule
			.replace(/^RRULE:/i, '')
			.split(';')
			.filter((piece) => piece.includes('='))
			.map((piece) => piece.split('=', 2) as [string, string])
	);

	const freq = parts.get('FREQ') as Frequency | undefined;
	const until = parts.get('UNTIL') ?? '';
	const count = parts.get('COUNT');
	const byMonthDay = parts.get('BYMONTHDAY');

	return {
		frequency: freq && frequencies.includes(freq) ? freq : 'MONTHLY',
		interval: Number(parts.get('INTERVAL') ?? '1'),
		monthly_mode: byMonthDay === '-1' ? 'LAST_DAY' : 'DAY_OF_MONTH',
		end_mode: count ? 'COUNT' : until ? 'UNTIL' : 'NEVER',
		end_count: Number(count ?? '12'),
		end_until: until ? `${until.slice(0, 4)}-${until.slice(4, 6)}-${until.slice(6, 8)}` : '',
		// BYDAY, BYSETPOS and friends have no control in the form; flagging it
		// lets the UI warn instead of silently rewriting the user's rule.
		supported: !parts.has('BYDAY') && !parts.has('BYSETPOS') && !parts.has('BYMONTH')
	};
}
