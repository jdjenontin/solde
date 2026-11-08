<script lang="ts">
	import { goto } from '$app/navigation';
	import * as Card from '#lib/components/ui/card/index.js';
	import DonutChart, { type DonutSlice } from '#lib/components/DonutChart.svelte';
	import { monthDateRange } from '#lib/date.js';
	import type { components } from '#lib/api/schema.js';

	type BudgetCategoryRead = components['schemas']['BudgetCategoryRead'];

	let {
		categories,
		month
	}: {
		categories: BudgetCategoryRead[];
		/** `YYYY-MM` — the period the drill-down filters the register to. */
		month: string;
	} = $props();

	const slices = $derived<DonutSlice[]>(
		categories
			.filter((c) => c.parent_id !== null && c.activity < 0)
			.map((c) => ({ key: c.category_id, name: c.name, amount: -c.activity }))
			.sort((a, b) => b.amount - a.amount)
	);

	// DASH-4: the chart answers "where did it go"; the drill-down answers
	// "on what" by handing the same question to the register's own filters.
	function openCategory(slice: DonutSlice) {
		const { from, to } = monthDateRange(month);
		goto(`/transactions?category_id=${slice.key}&date_from=${from}&date_to=${to}`);
	}
</script>

<Card.Root>
	<Card.Header>
		<Card.Title>Dépenses par catégorie</Card.Title>
		<Card.Description>Cliquez une catégorie pour voir les transactions</Card.Description>
	</Card.Header>
	<Card.Content>
		{#if slices.length === 0}
			<p class="text-muted-foreground text-sm">Aucune dépense ce mois-ci.</p>
		{:else}
			<DonutChart {slices} holeLabel="dépensé" onSelect={openCategory} />
		{/if}
	</Card.Content>
</Card.Root>
