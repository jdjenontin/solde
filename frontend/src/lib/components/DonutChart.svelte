<script module lang="ts">
	export type { ChartSlice as DonutSlice } from '#lib/components/chart-slices.js';
</script>

<script lang="ts">
	import Amount from '#lib/components/Amount.svelte';
	import { foldSlices, type ChartSlice } from '#lib/components/chart-slices.js';

	let {
		slices,
		holeLabel = 'total',
		maxSlices = 7,
		onSelect
	}: {
		/** Positive integer-centime amounts. Ordering is the caller's — slots
		 *  are assigned in the order given. */
		slices: ChartSlice[];
		holeLabel?: string;
		maxSlices?: number;
		/** When given, each legend row becomes a drill-down target. The folded
		 *  "Autres" row is never selectable — it isn't one entity. */
		onSelect?: (slice: ChartSlice) => void;
	} = $props();

	const folded = $derived(foldSlices(slices, maxSlices));

	const segments = $derived.by(() => {
		let cumulative = 0;
		return folded.rows.map((row) => {
			const from = cumulative;
			cumulative += row.pct;
			return { ...row, from, to: cumulative };
		});
	});

	// A hairline of the card surface between slices, so adjacent fills read as
	// separate marks instead of one blended band (~2px at this diameter).
	const GAP = 0.5;
	const donutGradient = $derived.by(() => {
		if (segments.length === 0) return 'transparent';
		if (segments.length === 1) return segments[0].color;
		const stops = segments.map((s) => {
			const end = Math.max(s.from, s.to - GAP);
			return `${s.color} ${s.from.toFixed(2)}% ${end.toFixed(2)}%, var(--card) ${end.toFixed(2)}% ${s.to.toFixed(2)}%`;
		});
		return `conic-gradient(${stops.join(', ')})`;
	});
</script>

{#if segments.length === 0}
	<p class="text-muted-foreground text-sm">Rien à afficher pour ce mois.</p>
{:else}
	<div class="flex flex-wrap items-center gap-6">
		<div class="relative size-32 shrink-0 rounded-full" style={`background: ${donutGradient}`}>
			<div class="bg-card absolute inset-5 flex flex-col items-center justify-center rounded-full">
				<span class="text-base font-semibold"><Amount cents={folded.total} tone="plain" /></span>
				<span class="text-muted-foreground text-[10px]">{holeLabel}</span>
			</div>
		</div>
		<ul class="flex min-w-0 flex-1 flex-col gap-2">
			{#each segments as segment (segment.key)}
				{@const selectable = onSelect !== undefined && segment.key !== '__rest__'}
				<li>
					<svelte:element
						this={selectable ? 'button' : 'div'}
						type={selectable ? 'button' : undefined}
						role={selectable ? 'button' : undefined}
						tabindex={selectable ? 0 : undefined}
						class={[
							'flex w-full items-center gap-2 text-left text-xs',
							selectable &&
								'focus-visible:ring-ring cursor-pointer rounded-sm hover:underline focus-visible:ring-2 focus-visible:outline-none'
						]}
						onclick={selectable ? () => onSelect?.(segment) : undefined}
					>
						<span class="size-2 shrink-0 rounded-full" style={`background-color: ${segment.color}`}></span>
						<span class="min-w-0 flex-1 truncate">{segment.name}</span>
						<Amount cents={segment.amount} tone="plain" class="shrink-0 text-xs" />
						<span class="text-muted-foreground w-9 shrink-0 text-right">{segment.pct.toFixed(0)} %</span>
					</svelte:element>
				</li>
			{/each}
		</ul>
	</div>
{/if}
