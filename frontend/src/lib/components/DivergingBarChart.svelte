<script module lang="ts">
	export type DivergingBar = {
		key: string;
		/** Axis label, already localised (`Mars 2026`). */
		label: string;
		/** Short form for the axis under the bars (`mars`). */
		shortLabel: string;
		/** Signed integer centimes: `up` >= 0, `down` <= 0. */
		up: number;
		down: number;
	};
</script>

<script lang="ts">
	import Amount from '#lib/components/Amount.svelte';
	import { CHART_PALETTE } from '#lib/components/chart-slices.js';

	let {
		bars,
		upLabel,
		downLabel,
		onSelect
	}: {
		bars: DivergingBar[];
		upLabel: string;
		downLabel: string;
		/** DASH-4: clicking a period drills through to its transactions. */
		onSelect?: (bar: DivergingBar) => void;
	} = $props();

	const labelEvery = $derived(Math.max(1, Math.ceil(bars.length / 12)));

	// Fixed slot order, same as every other chart in the app: slot 1 is the
	// inflow series, slot 2 the outflow — never re-sorted, never cycled.
	const UP_COLOR = CHART_PALETTE[0];
	const DOWN_COLOR = CHART_PALETTE[1];

	let hoveredKey = $state<string | null>(null);
	const active = $derived(bars.find((b) => b.key === hoveredKey) ?? bars[bars.length - 1]);

	// One scale for both halves — an outflow bar and an inflow bar of the same
	// size must be the same height, or the chart lies about the comparison.
	const peak = $derived(Math.max(1, ...bars.flatMap((b) => [b.up, -b.down])));
	const heightPct = (amount: number) => `${(Math.abs(amount) / peak) * 100}%`;
</script>

{#if bars.length === 0}
	<p class="text-muted-foreground text-sm">Pas encore de données.</p>
{:else}
	<div class="flex flex-col gap-3">
		<div class="flex flex-wrap items-baseline gap-x-3 gap-y-1">
			<Amount cents={active.up + active.down} tone="balance" class="text-2xl font-semibold" />
			<span class="text-muted-foreground text-xs">net · {active.label}</span>
		</div>

		<div class="flex h-40 items-stretch gap-1">
			{#each bars as bar (bar.key)}
				<button
					type="button"
					class="group flex min-w-0 flex-1 cursor-pointer flex-col rounded-sm focus-visible:ring-ring focus-visible:ring-2 focus-visible:outline-none"
					aria-label={`${bar.label} : ${upLabel} ${bar.up / 100} €, ${downLabel} ${bar.down / 100} €`}
					onmouseenter={() => (hoveredKey = bar.key)}
					onfocus={() => (hoveredKey = bar.key)}
					onmouseleave={() => (hoveredKey = null)}
					onblur={() => (hoveredKey = null)}
					onclick={() => onSelect?.(bar)}
				>
					<span class="flex flex-1 items-end justify-center">
						<span
							class="w-full max-w-8 rounded-t-sm transition-opacity group-hover:opacity-80"
							style={`height: ${heightPct(bar.up)}; background-color: ${UP_COLOR}`}
						></span>
					</span>
					<span class="bg-border h-px w-full shrink-0"></span>
					<span class="flex flex-1 items-start justify-center">
						<span
							class="w-full max-w-8 rounded-b-sm transition-opacity group-hover:opacity-80"
							style={`height: ${heightPct(bar.down)}; background-color: ${DOWN_COLOR}`}
						></span>
					</span>
				</button>
			{/each}
		</div>

		<!-- Past a dozen bars the labels collide, so only every Nth is written;
		     the slot keeps its width so labels stay under their bars. -->
		<div class="text-muted-foreground flex gap-1 text-[10px]">
			{#each bars as bar, i (bar.key)}
				<span class="min-w-0 flex-1 truncate text-center">
					{i % labelEvery === 0 ? bar.shortLabel : ''}
				</span>
			{/each}
		</div>

		<ul class="flex flex-wrap gap-x-4 gap-y-1 text-xs">
			<li class="flex items-center gap-1.5">
				<span class="size-2 rounded-full" style={`background-color: ${UP_COLOR}`}></span>
				<span>{upLabel}</span>
				<Amount cents={active.up} tone="plain" class="text-muted-foreground text-xs" />
			</li>
			<li class="flex items-center gap-1.5">
				<span class="size-2 rounded-full" style={`background-color: ${DOWN_COLOR}`}></span>
				<span>{downLabel}</span>
				<Amount cents={active.down} tone="plain" class="text-muted-foreground text-xs" />
			</li>
		</ul>
	</div>
{/if}
