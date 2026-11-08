<script lang="ts">
	import * as Card from '#lib/components/ui/card/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import DatePicker from '#lib/components/DatePicker.svelte';
	import Amount from '#lib/components/Amount.svelte';
	import TrendChart, { type TrendPoint } from '#lib/components/TrendChart.svelte';
	import { dayLabel, formatDate, monthLabel, todayIso } from '#lib/date.js';
	import { api } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';

	type NetWorthRead = components['schemas']['NetWorthRead'];
	type NetWorthCompareRead = components['schemas']['NetWorthCompareRead'];
	type Interval = 'month' | 'day';
	type Series = 'net' | 'real';

	let {
		report,
		interval,
		loading = false,
		onIntervalChange
	}: {
		report: NetWorthRead | null;
		interval: Interval;
		loading?: boolean;
		onIntervalChange: (interval: Interval) => void;
	} = $props();

	const intervals: { id: Interval; label: string }[] = [
		{ id: 'month', label: 'Mois' },
		{ id: 'day', label: 'Jour' }
	];
	const seriesOptions: { id: Series; label: string }[] = [
		{ id: 'net', label: 'Valeur nette' },
		{ id: 'real', label: 'Argent réel' }
	];

	let series = $state<Series>('net');
	const caption = $derived(series === 'net' ? 'valeur nette' : 'argent réel');

	// Keyed by the cut-off date in both intervals, so a compare date can be
	// matched against a point whatever the granularity.
	const points = $derived<TrendPoint[]>(
		(report?.points ?? []).map((p) => ({
			key: p.as_of,
			label: interval === 'day' ? dayLabel(p.as_of) : monthLabel(p.period),
			value: series === 'net' ? p.net_worth : p.net_worth - p.receivables
		}))
	);

	// --- Compare two dates ---------------------------------------------------
	let dateA = $state('');
	let dateB = $state('');
	let nextPick = $state<'A' | 'B'>('A');
	let comparison = $state<NetWorthCompareRead | null>(null);
	let compareRequest = 0;

	// Start on the chart's first point and today (a monthly chart's last point
	// is the month's end, still ahead); the user's picks then stick across
	// range and interval changes.
	$effect(() => {
		if (!dateA && points.length > 0) dateA = points[0].key;
		if (!dateB) dateB = todayIso();
	});

	$effect(() => {
		const [a, b] = [dateA, dateB];
		if (!a || !b) return;
		const request = ++compareRequest;
		api
			.GET('/api/v1/reports/net-worth/compare', { params: { query: { date_a: a, date_b: b } } })
			.then(({ data }) => {
				// A slower earlier response must not overwrite a newer pick.
				if (request === compareRequest) comparison = data ?? null;
			});
	});

	function pick(point: TrendPoint) {
		if (nextPick === 'A') dateA = point.key;
		else dateB = point.key;
		nextPick = nextPick === 'A' ? 'B' : 'A';
	}

	// A date lands on the first point at or after it: the day itself, or the
	// month it falls in.
	function markerKey(iso: string): string | undefined {
		return points.find((p) => p.key >= iso)?.key;
	}
	const markers = $derived(
		[
			{ key: markerKey(dateA), label: 'A' },
			{ key: markerKey(dateB), label: 'B' }
		].filter((m): m is { key: string; label: string } => m.key !== undefined)
	);

	const totalA = $derived(
		comparison
			? comparison.net_worth_a - (series === 'real' ? comparison.receivables_a : 0)
			: 0
	);
	const totalB = $derived(
		comparison
			? comparison.net_worth_b - (series === 'real' ? comparison.receivables_b : 0)
			: 0
	);
	const delta = $derived(totalB - totalA);

	const percentFormatter = new Intl.NumberFormat('fr-FR', {
		style: 'percent',
		maximumFractionDigits: 1,
		signDisplay: 'exceptZero'
	});
	const percent = $derived(totalA === 0 ? null : percentFormatter.format(delta / Math.abs(totalA)));

	// Only the accounts that moved, the biggest movers first. "Argent réel"
	// leaves receivables out, so their rows go too.
	const movers = $derived(
		(comparison?.rows ?? [])
			.filter((r) => r.delta !== 0 && (series === 'net' || r.type !== 'RECEIVABLE'))
			.sort((x, y) => Math.abs(y.delta) - Math.abs(x.delta))
	);
</script>

<Card.Root>
	<Card.Header>
		<Card.Title>{series === 'net' ? 'Valeur nette' : 'Argent réel'}</Card.Title>
		<Card.Description>
			Comptes actifs{series === 'real' ? ', hors créances' : ''} —
			{interval === 'day' ? 'jour par jour' : `sur ${points.length || 12} mois`}
		</Card.Description>
		<div class="flex flex-wrap gap-2 pt-1">
			<div class="bg-card flex items-center gap-0.5 rounded-lg border p-0.5">
				{#each seriesOptions as option (option.id)}
					<Button
						variant={series === option.id ? 'secondary' : 'ghost'}
						size="sm"
						class="h-7 px-2 text-xs"
						aria-pressed={series === option.id}
						onclick={() => (series = option.id)}
					>
						{option.label}
					</Button>
				{/each}
			</div>
			<div class="bg-card flex items-center gap-0.5 rounded-lg border p-0.5">
				{#each intervals as option (option.id)}
					<Button
						variant={interval === option.id ? 'secondary' : 'ghost'}
						size="sm"
						class="h-7 px-2 text-xs"
						disabled={loading}
						aria-pressed={interval === option.id}
						onclick={() => interval !== option.id && onIntervalChange(option.id)}
					>
						{option.label}
					</Button>
				{/each}
			</div>
		</div>
	</Card.Header>
	<Card.Content class="flex flex-col gap-4">
		<TrendChart {points} {caption} navigable {markers} onpick={pick} />

		<div class="flex flex-col gap-3 border-t pt-4">
			<div class="flex flex-wrap items-end gap-3">
				<div class="flex flex-col gap-1">
					<span class="text-muted-foreground text-xs">Date A</span>
					<DatePicker bind:value={dateA} class="w-36" />
				</div>
				<div class="flex flex-col gap-1">
					<span class="text-muted-foreground text-xs">Date B</span>
					<DatePicker bind:value={dateB} class="w-36" />
				</div>
				<p class="text-muted-foreground pb-2 text-xs">
					Ou cliquez sur le graphique pour placer {nextPick}.
				</p>
			</div>

			{#if comparison}
				<div class="grid grid-cols-3 gap-3">
					<div>
						<p class="text-muted-foreground text-xs">A · {formatDate(comparison.date_a)}</p>
						<Amount cents={totalA} tone="balance" class="font-semibold tabular-nums" />
					</div>
					<div>
						<p class="text-muted-foreground text-xs">B · {formatDate(comparison.date_b)}</p>
						<Amount cents={totalB} tone="balance" class="font-semibold tabular-nums" />
					</div>
					<div>
						<p class="text-muted-foreground text-xs">Évolution</p>
						<p class="font-semibold tabular-nums">
							{delta > 0 ? '+' : ''}<Amount cents={delta} tone="signed" />
							{#if percent}
								<span class="text-muted-foreground text-xs font-normal">({percent})</span>
							{/if}
						</p>
					</div>
				</div>

				{#if movers.length > 0}
					<ul class="flex flex-col text-sm">
						{#each movers as row (row.account_id)}
							<li class="flex items-baseline justify-between gap-3 border-t py-1.5 first:border-t-0">
								<span class="min-w-0 flex-1 truncate">{row.name}</span>
								<!-- The A → B balances are the detail; on a phone the name and
								     the change are what fit. -->
								<span class="text-muted-foreground hidden shrink-0 text-xs tabular-nums sm:inline">
									<Amount cents={row.balance_a} /> → <Amount cents={row.balance_b} />
								</span>
								<span class="shrink-0 text-right tabular-nums sm:w-28">
									{row.delta > 0 ? '+' : ''}<Amount cents={row.delta} tone="signed" />
								</span>
							</li>
						{/each}
					</ul>
				{:else}
					<p class="text-muted-foreground text-sm">Aucun compte n'a bougé entre ces deux dates.</p>
				{/if}
			{/if}
		</div>
	</Card.Content>
</Card.Root>
