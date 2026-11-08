<script lang="ts">
	import { onMount } from 'svelte';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import { Button } from '#lib/components/ui/button/index.js';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import NetWorthChart from '#lib/features/dashboard/NetWorthChart.svelte';
	import CashFlowChart from '#lib/features/dashboard/CashFlowChart.svelte';
	import SpendingChart from '#lib/features/dashboard/SpendingChart.svelte';
	import TrendsCard from '#lib/features/dashboard/TrendsCard.svelte';
	import BudgetPerformanceCard from '#lib/features/dashboard/BudgetPerformanceCard.svelte';
	import { api } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { currentMonth, monthLabel, monthRangePresets, presetMonthRange, shiftMonth, type MonthRangePresetId } from '#lib/date.js';
	import { cn } from '#lib/utils.js';

	type NetWorthRead = components['schemas']['NetWorthRead'];
	type CashFlowRead = components['schemas']['CashFlowRead'];
	type TrendsRead = components['schemas']['TrendsRead'];
	type BudgetPerformanceRead = components['schemas']['BudgetPerformanceRead'];
	type BudgetMonthRead = components['schemas']['BudgetMonthRead'];

	let preset = $state<MonthRangePresetId>('12m');
	let interval = $state<'month' | 'day'>('month');
	let groupBy = $state<'category' | 'payee'>('category');
	let spendMonth = $state(currentMonth());

	let netWorth = $state<NetWorthRead | null>(null);
	let cashFlow = $state<CashFlowRead | null>(null);
	let trends = $state<TrendsRead | null>(null);
	let performance = $state<BudgetPerformanceRead | null>(null);
	let budget = $state<BudgetMonthRead | null>(null);
	let loading = $state(false);

	async function loadNetWorth() {
		const { data } = await api.GET('/api/v1/reports/net-worth', { params: { query: { ...presetMonthRange(preset), interval } } });
		netWorth = data ?? null;
	}
	async function loadTrends() {
		const range = presetMonthRange(preset);
		const { data } = await api.GET('/api/v1/reports/trends', { params: { query: { group_by: groupBy, ...range } } });
		trends = data ?? null;
	}
	async function loadSpending() {
		const { data } = await api.GET('/api/v1/budget/{month}', { params: { path: { month: spendMonth } } });
		budget = data ?? null;
	}

	// DASH-5: one period drives the trend reads; spending by category is about
	// one month and has its own stepper.
	async function loadPeriod() {
		loading = true;
		const range = presetMonthRange(preset);
		const [c] = await Promise.all([api.GET('/api/v1/reports/cash-flow', { params: { query: range } }), loadNetWorth(), loadTrends()]);
		cashFlow = c.data ?? null;
		loading = false;
	}

	onMount(async () => {
		const [p] = await Promise.all([api.GET('/api/v1/reports/budget-performance', { params: { query: {} } }), loadPeriod(), loadSpending()]);
		performance = p.data ?? null;
	});

	const seg = (on: boolean) => cn('h-8 rounded-lg px-3 text-[13px]', on ? 'bg-card font-semibold shadow-xs' : 'text-subtle-foreground');
</script>

<div class="flex flex-col gap-5">
	<PageHeader title="Rapports">
		{#snippet actions()}
			<div role="group" aria-label="Période" class="bg-secondary flex gap-0.5 rounded-[10px] p-[3px]">
				{#each monthRangePresets as p (p.id)}
					<button type="button" aria-pressed={preset === p.id} disabled={loading} class={seg(preset === p.id)} onclick={() => { if (preset !== p.id) { preset = p.id; loadPeriod(); } }}>{p.label}</button>
				{/each}
			</div>
		{/snippet}
	</PageHeader>

	<div id="net-worth">
		<NetWorthChart report={netWorth} {interval} {loading} onIntervalChange={(i) => { interval = i; loadNetWorth(); }} />
	</div>

	<div class="grid items-start gap-4 lg:grid-cols-2">
		<CashFlowChart report={cashFlow} />
		<div class="flex flex-col gap-2">
			<div class="flex items-center justify-end gap-1">
				<Button variant="outline" size="icon-sm" aria-label="Mois précédent" onclick={() => { spendMonth = shiftMonth(spendMonth, -1); loadSpending(); }}><ChevronLeft class="size-4" /></Button>
				<span class="min-w-32 text-center text-[13px] font-medium">{monthLabel(spendMonth)}</span>
				<Button variant="outline" size="icon-sm" aria-label="Mois suivant" disabled={spendMonth >= currentMonth()} onclick={() => { spendMonth = shiftMonth(spendMonth, 1); loadSpending(); }}><ChevronRight class="size-4" /></Button>
			</div>
			<SpendingChart categories={budget?.categories ?? []} month={spendMonth} />
		</div>
	</div>

	<div class="flex flex-col gap-2">
		<div class="flex justify-end">
			<div role="group" aria-label="Grouper les tendances par" class="bg-secondary flex gap-0.5 rounded-[10px] p-[3px]">
				<button type="button" aria-pressed={groupBy === 'category'} class={seg(groupBy === 'category')} onclick={() => { groupBy = 'category'; loadTrends(); }}>Catégories</button>
				<button type="button" aria-pressed={groupBy === 'payee'} class={seg(groupBy === 'payee')} onclick={() => { groupBy = 'payee'; loadTrends(); }}>Bénéficiaires</button>
			</div>
		</div>
		<div class="grid items-start gap-4 lg:grid-cols-2">
			<TrendsCard report={trends} limit={8} />
			<BudgetPerformanceCard report={performance} limit={8} />
		</div>
	</div>
</div>
