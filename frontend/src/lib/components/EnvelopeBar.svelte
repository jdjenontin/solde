<script lang="ts">
	import { cn } from '#lib/utils.js';
	import { envelopeFunds, envelopeKind, envelopeRatio } from '#lib/envelope.js';

	let {
		available,
		activity,
		pace = null,
		rolloverEnabled = false,
		class: className
	}: {
		available: number;
		activity: number;
		/** How far through the month today is (0…1), or `null` to hide the pace
		 *  marker — a closed or future month has no "today" to compare against. */
		pace?: number | null;
		rolloverEnabled?: boolean;
		class?: string;
	} = $props();

	// Measured against the money that was *in* the envelope (`available -
	// activity`), not against `assigned` — otherwise an envelope living off a
	// rolled-over balance reads as empty on a 0 € allocation.
	const kind = $derived(envelopeKind(available, activity, { pace, rolloverEnabled }));
	const percent = $derived(envelopeRatio(available, activity) * 100);
	// An envelope with nothing in it and nothing spent has no pace to keep, and
	// a tick on every untouched row is noise — the empty track already says it.
	const showPace = $derived(
		pace !== null && !rolloverEnabled && (envelopeFunds(available, activity) > 0 || activity !== 0)
	);
</script>

<div class={cn('relative', className)}>
	<div class="bg-track h-2 w-full overflow-hidden rounded-full">
		<div
			class={cn(
				'h-full rounded-full',
				kind === 'over' ? 'bg-negative-strong' : kind === 'spent' ? 'bg-neutral-bar' : 'bg-primary',
				rolloverEnabled && kind !== 'over' && 'opacity-55'
			)}
			style={`width: ${percent}%`}
		></div>
	</div>
	{#if showPace}
		<!-- "Today": fill past this tick means the envelope is draining faster
		     than the month is passing. -->
		<span
			class="bg-foreground pointer-events-none absolute -top-1 h-4 w-0.5 rounded-full"
			style={`left: ${((pace ?? 0) * 100).toFixed(1)}%`}
		></span>
	{/if}
</div>
