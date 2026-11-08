const formatter = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR' });

/** Format signed integer centimes for display. Never accepts a float amount
 * from the wire — the API always sends integer centimes. */
export function formatCentimes(cents: number): string {
	return formatter.format(cents / 100);
}

const THOUSANDS_AND_CURRENCY_RE = /[   €]/g;

/** Parse a French-formatted amount input (`"12,34"`, `"-5"`, `"1 234,56"`)
 * into signed integer centimes for the wire. Returns `null` if unparseable —
 * the caller (form validation) is responsible for surfacing that. */
export function parseAmountToCentimes(value: string): number | null {
	const text = value.trim().replace(THOUSANDS_AND_CURRENCY_RE, '');
	if (!text) return null;

	const match = /^([+-]?)(\d+)(?:[.,](\d{1,2}))?$/.exec(text);
	if (!match) return null;

	const [, sign, integerPart, fractionPart = ''] = match;
	const cents = Number(integerPart) * 100 + Number((fractionPart + '00').slice(0, 2));
	return sign === '-' ? -cents : cents;
}
