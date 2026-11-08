<script lang="ts">
	import { cn } from '#lib/utils.js';
	import { formatCentimes } from '#lib/money.js';

	type Tone = 'signed' | 'balance' | 'plain';

	let {
		cents,
		tone = 'plain',
		nearLimit = false,
		class: className
	}: {
		cents: number;
		tone?: Tone;
		/** `balance` only: amber the amount because the envelope is running out
		 *  faster than the month. Never overrides the red of a negative. */
		nearLimit?: boolean;
		class?: string;
	} = $props();

	// The money-colour rule (design system §1): normal expenses stay neutral,
	// never red — red is reserved for overspend/negative balances, green for
	// income, amber for nearing a limit. `signed` flags inflow (income) green
	// but leaves outflow neutral; `balance` flags negative (overspend/overdraft)
	// red and an at-risk balance amber, but leaves a healthy one neutral;
	// `plain` never colours.
	const toneClass = $derived(
		tone === 'signed'
			? cents > 0
				? 'text-positive'
				: ''
			: tone === 'balance'
				? cents < 0
					? 'text-negative'
					: nearLimit
						? 'text-warning'
						: ''
				: ''
	);
</script>

<span class={cn('tabular-nums', toneClass, className)}>{formatCentimes(cents)}</span>
