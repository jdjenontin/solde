<script lang="ts">
	import Clock from '@lucide/svelte/icons/clock';
	import Check from '@lucide/svelte/icons/check';
	import Lock from '@lucide/svelte/icons/lock';
	import { cn } from '#lib/utils.js';
	import { transactionStatusLabels, type transactionStatuses } from '#lib/features/transactions/schema.js';

	let {
		status,
		class: className
	}: {
		status: (typeof transactionStatuses)[number];
		class?: string;
	} = $props();

	// Three shapes, not three colours: dashed = not yet on the statement,
	// outlined + check = seen on the account, filled + lock = proven by a
	// statement close.
	const tones = {
		PENDING: 'border border-dashed border-muted-foreground/60 text-status-pending',
		CLEARED: 'border border-input text-status-cleared',
		RECONCILED: 'bg-muted text-status-reconciled'
	};
	const icons = { PENDING: Clock, CLEARED: Check, RECONCILED: Lock };
	const tone = $derived(tones[status]);
	const Icon = $derived(icons[status]);
</script>

<span
	class={cn(
		'inline-flex h-6 w-fit shrink-0 items-center gap-1 rounded-full px-2 text-xs font-medium whitespace-nowrap',
		tone,
		className
	)}
>
	<Icon class="size-3" aria-hidden="true" />{transactionStatusLabels[status]}
</span>
