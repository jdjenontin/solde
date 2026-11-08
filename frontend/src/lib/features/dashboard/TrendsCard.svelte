<script lang="ts">
	import * as Card from '#lib/components/ui/card/index.js';
	import { Badge } from '#lib/components/ui/badge/index.js';
	import Amount from '#lib/components/Amount.svelte';
	import { monthShortLabel } from '#lib/date.js';
	import type { components } from '#lib/api/schema.js';

	type TrendsRead = components['schemas']['TrendsRead'];
	type TrendGroup = components['schemas']['TrendGroup'];

	// DASH-6 — where the money went, month over month. The top categories by
	// magnitude over the window, each with its last month against the month
	// before and against a year earlier. Percentages compare magnitudes, so a
	// bigger expense reads as "+", like an insight.
	let { report, limit = 6 }: { report: TrendsRead | null; limit?: number } = $props();

	// Envelopes only: an income category "trend" would be a paycheck, and an
	// excluded one is deliberately outside the budget's story.
	const groups = $derived(
		(report?.groups ?? []).filter((g) => g.last <= 0 && g.total < 0 && !g.exclude_from_budget).slice(0, limit)
	);
	const lastPeriod = $derived(report?.periods.at(-1) ?? '');

	function pctLabel(value: number | null | undefined): string {
		if (value === null || value === undefined) return '—';
		return `${value > 0 ? '+' : value < 0 ? '−' : ''}${Math.abs(value)} %`;
	}

	// The money-colour rule: spending *up* is a heads-up (amber), down is
	// neutral good news — never red, which is for money actually in the red.
	function pctTone(value: number | null | undefined): string {
		if (value === null || value === undefined) return 'text-muted-foreground';
		return value > 0 ? 'text-warning' : 'text-positive';
	}

	function peak(group: TrendGroup): number {
		return Math.max(1, ...group.series.map((v) => Math.abs(v)));
	}
</script>

<Card.Root>
	<Card.Header>
		<Card.Title>Tendances</Card.Title>
		<Card.Description>
			Dépenses par catégorie{lastPeriod ? ` — ${monthShortLabel(lastPeriod)} vs le mois précédent et l'an dernier` : ''}
		</Card.Description>
	</Card.Header>
	<Card.Content>
		{#if groups.length === 0}
			<p class="text-muted-foreground text-sm">Pas encore assez d'historique.</p>
		{:else}
			<ul class="flex flex-col gap-3">
				{#each groups as group (group.id)}
					<li class="flex flex-col gap-1">
						<div class="flex items-baseline justify-between gap-3 text-sm">
							<span class="truncate font-medium">{group.name}</span>
							<span class="flex shrink-0 items-baseline gap-3 tabular-nums">
								<Amount cents={group.last} class="font-semibold" />
								<span class="text-xs {pctTone(group.mom_pct)}" title="vs le mois précédent">
									{pctLabel(group.mom_pct)}
								</span>
								<span class="text-xs {pctTone(group.yoy_pct)}" title="vs le même mois l'an dernier">
									{pctLabel(group.yoy_pct)}<span class="text-muted-foreground">&nbsp;a/a</span>
								</span>
							</span>
						</div>
						<!-- A bar per month, scaled to the group's own peak: the shape of
						     the year, not a comparison between categories. -->
						<div class="flex h-4 items-end gap-px" aria-hidden="true">
							{#each group.series as value, index (index)}
								<span
									class="flex-1 rounded-sm {index === group.series.length - 1 ? 'bg-primary' : 'bg-muted-foreground/30'}"
									style="height: {Math.max(2, (Math.abs(value) / peak(group)) * 100)}%"
								></span>
							{/each}
						</div>
					</li>
				{/each}
			</ul>
		{/if}
	</Card.Content>
</Card.Root>
