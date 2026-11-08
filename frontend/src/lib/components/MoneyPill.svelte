<script lang="ts">
	import { cn } from '#lib/utils.js';
	import { formatCentimes } from '#lib/money.js';

	let { cents, class: className }: { cents: number; class?: string } = $props();

	// The "Reste" of an envelope: blue when there is money, grey at zero,
	// orange when overspent. Never colour alone — the sign is in the figure.
	const tone = $derived(
		cents > 0 ? 'bg-positive-bg text-positive' : cents < 0 ? 'bg-negative-bg text-negative' : 'bg-muted text-muted-foreground'
	);
</script>

<span class={cn('inline-block min-w-21 rounded-full px-2.5 py-1 text-right text-[13px] font-semibold tabular-nums', tone, className)}
	>{formatCentimes(cents)}</span
>
