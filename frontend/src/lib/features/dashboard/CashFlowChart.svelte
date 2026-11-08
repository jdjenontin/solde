<script lang="ts">
	import { goto } from '$app/navigation';
	import * as Card from '#lib/components/ui/card/index.js';
	import DivergingBarChart, { type DivergingBar } from '#lib/components/DivergingBarChart.svelte';
	import { monthDateRange, monthLabel, monthShortLabel } from '#lib/date.js';
	import type { components } from '#lib/api/schema.js';

	type CashFlowRead = components['schemas']['CashFlowRead'];

	let { report }: { report: CashFlowRead | null } = $props();

	const bars = $derived<DivergingBar[]>(
		(report?.periods ?? []).map((p) => ({
			key: p.period,
			label: monthLabel(p.period),
			shortLabel: monthShortLabel(p.period),
			up: p.income,
			down: p.expense
		}))
	);

	// DASH-4: a period drills through to the register, pre-filtered to its
	// dates — the same filters the transactions page already exposes.
	function openPeriod(bar: DivergingBar) {
		const { from, to } = monthDateRange(bar.key);
		goto(`/transactions?date_from=${from}&date_to=${to}`);
	}
</script>

<Card.Root>
	<Card.Header>
		<Card.Title>Flux de trésorerie</Card.Title>
		<Card.Description>Revenus et dépenses par mois</Card.Description>
	</Card.Header>
	<Card.Content>
		<DivergingBarChart
			{bars}
			upLabel="Revenus"
			downLabel="Dépenses"
			onSelect={openPeriod}
		/>
	</Card.Content>
</Card.Root>
