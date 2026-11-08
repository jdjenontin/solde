<script lang="ts">
	import { onMount } from 'svelte';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import ListChecks from '@lucide/svelte/icons/list-checks';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import Sparkles from '@lucide/svelte/icons/sparkles';
	import { Button } from '#lib/components/ui/button/index.js';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import TrendChart, { type TrendPoint } from '#lib/components/TrendChart.svelte';
	import Amount from '#lib/components/Amount.svelte';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { currentMonth, formatDate, todayIso } from '#lib/date.js';
	import { formatCentimes } from '#lib/money.js';
	import { insightMessage } from '#lib/insights.js';
	import { shell } from '#lib/state/shell.svelte.js';
	import { cn } from '#lib/utils.js';

	type ForecastRead = components['schemas']['ForecastRead'];
	type BudgetMonthRead = components['schemas']['BudgetMonthRead'];
	type UpcomingRead = components['schemas']['UpcomingRead'];
	type InsightsRead = components['schemas']['InsightsRead'];
	type TransactionRead = components['schemas']['TransactionRead'];
	type CategoryRead = components['schemas']['CategoryRead'];
	type PayeeRead = components['schemas']['PayeeRead'];
	type NetWorthRead = components['schemas']['NetWorthRead'];

	let forecast = $state<ForecastRead | null>(null);
	let budget = $state<BudgetMonthRead | null>(null);
	let upcoming = $state<UpcomingRead | null>(null);
	let insights = $state<InsightsRead | null>(null);
	let recent = $state<TransactionRead[]>([]);
	let categories = $state<CategoryRead[]>([]);
	let payees = $state<PayeeRead[]>([]);
	let netWorth = $state<NetWorthRead | null>(null);
	let error = $state<string | null>(null);
	let loading = $state(true);

	const today = new Date();
	const dateLine = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).format(today);

	const safe = $derived(forecast?.safe_to_spend ?? null);
	const categoryName = $derived(new Map(categories.map((c) => [c.id, c.name])));
	const payeeName = $derived(new Map(payees.map((p) => [p.id, p.name])));

	// "Dont … pour le quotidien": what sits in the envelopes you spend from day
	// to day — leaf envelopes that don't roll over (savings and goals do).
	const everyday = $derived.by(() => {
		if (!budget) return 0;
		const parents = new Set(budget.categories.map((c) => c.parent_id).filter(Boolean));
		return budget.categories
			.filter((c) => !parents.has(c.category_id) && !c.rollover_enabled && c.available > 0)
			.reduce((sum, c) => sum + c.available, 0);
	});
	const overspent = $derived(
		(budget?.categories ?? []).filter(
			(c) => c.available < 0 && !budget!.categories.some((x) => x.parent_id === c.category_id)
		)
	);
	const staleAccounts = $derived(
		shell.accounts.filter((a) => {
			if (!a.on_budget || a.type === 'CASH') return false;
			if (!a.last_reconciled_on) return true;
			return (today.getTime() - new Date(a.last_reconciled_on).getTime()) / 86_400_000 > 31;
		})
	);
	const billsSoon = $derived(
		(upcoming?.occurrences ?? []).filter((o) => !o.auto_post && !o.is_posted && !o.is_skipped && o.date <= isoIn(7))
	);

	const net = $derived(shell.accounts.reduce((s, a) => s + a.balance, 0));
	const receivables = $derived(shell.accounts.filter((a) => a.type === 'RECEIVABLE').reduce((s, a) => s + a.balance, 0));
	const netChange = $derived.by(() => {
		// From the first month that had any money in it: before the accounts
		// were opened the series is zero, and "+everything" is not a change.
		const pts = (netWorth?.points ?? []).filter((p) => p.net_worth !== 0);
		return pts.length > 1 ? pts[pts.length - 1].net_worth - pts[0].net_worth : null;
	});

	const forecastPoints = $derived<TrendPoint[]>(
		(forecast?.points ?? []).map((p) => ({ key: p.date, label: formatDate(p.date), value: p.balance }))
	);

	function isoIn(days: number): string {
		const d = new Date();
		d.setDate(d.getDate() + days);
		return todayIso(d);
	}

	function dayMonth(iso: string): { day: string; month: string } {
		const [y, m, d] = iso.split('-').map(Number);
		const date = new Date(y, m - 1, d);
		return { day: String(d), month: new Intl.DateTimeFormat('fr-FR', { month: 'short' }).format(date) };
	}

	async function dismissInsight(id: string) {
		await api.POST('/api/v1/reports/insights/{insight_id}/dismiss', { params: { path: { insight_id: id } } });
		if (insights) insights = { ...insights, insights: insights.insights.filter((i) => i.id !== id) };
		shell.refreshUnread();
	}

	onMount(async () => {
		const [f, b, u, i, r, c, p, n] = await Promise.all([
			api.GET('/api/v1/reports/forecast', { params: { query: {} } }),
			api.GET('/api/v1/budget/{month}', { params: { path: { month: currentMonth() } } }),
			api.GET('/api/v1/schedules/upcoming', { params: { query: { until: isoIn(31) } } }),
			api.GET('/api/v1/reports/insights'),
			api.GET('/api/v1/transactions', { params: { query: { limit: 6 } } }),
			api.GET('/api/v1/categories', { params: { query: { include_archived: true } } }),
			api.GET('/api/v1/payees', { params: { query: {} } }),
			api.GET('/api/v1/reports/net-worth', { params: { query: {} } })
		]);
		if (f.error || b.error) error = errorMessage(f.error ?? b.error, 'Impossible de charger l’accueil.');
		forecast = f.data ?? null;
		budget = b.data ?? null;
		upcoming = u.data ?? null;
		insights = i.data ?? null;
		recent = r.data?.data ?? [];
		categories = c.data ?? [];
		payees = p.data ?? [];
		netWorth = n.data ?? null;
		loading = false;
	});

	const capitalised = dateLine.charAt(0).toUpperCase() + dateLine.slice(1);
</script>

<div class="flex flex-col gap-5">
	<PageHeader title="Accueil" eyebrow={capitalised}>
		{#snippet actions()}
			<Button variant="outline" href="/import">Importer un relevé</Button>
			<Button href="/transactions?new=1">
				Nouvelle transaction<kbd class="ml-1 rounded bg-white/20 px-1.5 font-mono text-[11px]">N</kbd>
			</Button>
		{/snippet}
	</PageHeader>

	{#if error}<p role="alert" class="text-destructive text-sm">{error}</p>{/if}

	{#if loading}
		<div class="grid gap-4 lg:grid-cols-3" aria-hidden="true">
			{#each [0, 1, 2] as n (n)}<div class="bg-card h-56 animate-pulse rounded-2xl border"></div>{/each}
		</div>
	{:else}
		<div class="flex flex-wrap gap-4">
			<!-- BUD-9 — the headline. What the API calls safe-to-spend: every
			     budgeted euro minus the bills still due this month. -->
			<section aria-label="Reste à dépenser" class="bg-inverse text-inverse-foreground flex flex-[1.3_1_340px] flex-col gap-4 rounded-2xl p-6">
				<div>
					<div class="text-inverse-muted text-[13px]">Reste à dépenser ce mois-ci</div>
					<div class="mt-1 text-[44px] leading-none font-semibold tracking-tight">{formatCentimes(safe?.safe_to_spend ?? 0)}</div>
					<p class="mt-2 text-sm opacity-85">
						dont <strong class="font-semibold">{formatCentimes(everyday)} pour le quotidien</strong>
						{#if safe && safe.days_remaining > 0}
							— {formatCentimes(Math.floor(everyday / safe.days_remaining))} par jour sur {safe.days_remaining}
							{safe.days_remaining > 1 ? 'jours' : 'jour'}
						{/if}
					</p>
				</div>
				{#if safe}
					<dl class="border-inverse-border text-inverse-muted grid grid-cols-[1fr_auto] gap-x-4 gap-y-1.5 border-t pt-3.5 text-[13px]">
						<dt>Comptes budgétés</dt><dd class="text-inverse-foreground text-right">{formatCentimes(safe.on_budget_balance)}</dd>
						<dt>Factures d’ici la fin du mois</dt><dd class="text-inverse-foreground text-right">{formatCentimes(safe.upcoming_bills)}</dd>
						<dt>Revenus attendus (non comptés)</dt><dd class="text-right">{formatCentimes(safe.upcoming_income)}</dd>
					</dl>
				{/if}
			</section>

			<section aria-label="À traiter" class="bg-card flex flex-[1_1_300px] flex-col gap-2 rounded-2xl border p-4.5">
				<h2 class="mb-1 text-[15px] font-semibold">À traiter</h2>
				{#if shell.importDraft}
					<a href={`/import?batch=${shell.importDraft.batchId}`} class="bg-muted flex items-center gap-3 rounded-xl px-3 py-2.5">
						<span class="bg-primary text-primary-foreground grid size-8 shrink-0 place-items-center rounded-lg text-[13px] font-bold">{shell.importDraft.rows}</span>
						<span class="min-w-0 flex-1"><span class="block text-sm font-semibold">Lignes à valider</span><span class="text-muted-foreground block text-xs">Import {shell.importDraft.accountName} en attente</span></span>
						<ChevronRight class="text-muted-foreground size-4" />
					</a>
				{/if}
				{#each overspent.slice(0, 2) as env (env.category_id)}
					<a href={`/budget?category=${env.category_id}`} class="bg-warning-bg text-warning-foreground flex items-center gap-3 rounded-xl px-3 py-2.5">
						<CircleAlert class="text-negative mx-1.5 size-5 shrink-0" />
						<span class="min-w-0 flex-1"><span class="block text-sm font-semibold">{env.name} dépasse de {formatCentimes(-env.available)}</span><span class="block text-xs">À couvrir depuis une autre enveloppe</span></span>
					</a>
				{/each}
				{#each billsSoon.slice(0, 2) as bill (bill.schedule_id + bill.date)}
					<a href="/schedules" class="bg-muted flex items-center gap-3 rounded-xl px-3 py-2.5">
						<ListChecks class="text-subtle-foreground mx-1.5 size-5 shrink-0" />
						<span class="min-w-0 flex-1"><span class="block text-sm font-semibold">{bill.description ?? 'Échéance'} · {formatCentimes(Math.abs(bill.amount))}</span><span class="text-muted-foreground block text-xs">{bill.is_overdue ? 'En retard' : `Le ${formatDate(bill.date)}`} · à confirmer</span></span>
					</a>
				{/each}
				{#each staleAccounts.slice(0, 2) as account (account.id)}
					<a href={`/accounts/${account.id}/reconcile`} class="bg-muted flex items-center gap-3 rounded-xl px-3 py-2.5">
						<ListChecks class="text-subtle-foreground mx-1.5 size-5 shrink-0" />
						<span class="min-w-0 flex-1"><span class="block text-sm font-semibold">Rapprocher {account.name}</span><span class="text-muted-foreground block text-xs">{account.last_reconciled_on ? `Dernier relevé le ${formatDate(account.last_reconciled_on)}` : 'Jamais rapproché'}</span></span>
					</a>
				{/each}
				{#if !shell.importDraft && overspent.length === 0 && billsSoon.length === 0 && staleAccounts.length === 0}
					<p class="text-muted-foreground flex items-center gap-2 py-4 text-sm"><Sparkles class="size-4" />Rien ne demande votre attention.</p>
				{/if}
			</section>

			<section aria-label="Patrimoine" class="bg-card flex flex-[1_1_260px] flex-col gap-3 rounded-2xl border p-4.5">
				<h2 class="text-[15px] font-semibold">Patrimoine</h2>
				<div>
					<div class="text-muted-foreground text-xs">Valeur nette</div>
					<div class="text-[26px] font-semibold tracking-tight"><Amount cents={net} tone="balance" /></div>
					{#if netChange !== null}
						<div class="text-subtle-foreground text-xs">{netChange >= 0 ? '+' : '−'}{formatCentimes(Math.abs(netChange))} sur la période</div>
					{/if}
				</div>
				<div>
					<div class="text-muted-foreground text-xs">Argent réel <span>(hors créances)</span></div>
					<div class="text-lg font-semibold"><Amount cents={net - receivables} tone="balance" /></div>
				</div>
				<a href="/reports" class="text-positive mt-auto text-[13px] hover:underline">Ouvrir les rapports</a>
			</section>
		</div>

		<div class="flex flex-wrap gap-4">
			<section aria-label="Prévision" class="bg-card min-w-0 flex-[2_1_520px] rounded-2xl border p-5">
				<div class="mb-2 flex flex-wrap justify-between gap-2">
					<div>
						<h2 class="text-[15px] font-semibold">Solde prévu, 90 jours</h2>
						<p class="text-muted-foreground text-xs">
							Comptes budgétés · échéances
							{#if forecast && forecast.average_daily_rate !== 0}
								+ dépense courante moyenne (≈ {formatCentimes(-forecast.average_daily_rate)} par jour sur {forecast.average_lookback_months} mois)
							{/if}
						</p>
					</div>
					{#if forecast?.first_negative_date}
						<div class="text-negative text-right text-[13px] font-semibold">Négatif dès le {formatDate(forecast.first_negative_date)}</div>
					{:else if forecast?.low_point}
						<div class="text-right text-[13px]"><div class="text-muted-foreground">Point bas</div><div class="font-semibold">{formatCentimes(forecast.low_point.balance)} · {formatDate(forecast.low_point.date)}</div></div>
					{/if}
				</div>
				<TrendChart points={forecastPoints} caption="solde prévu" />
			</section>

			<section aria-label="À venir" class="bg-card flex min-w-0 flex-[1_1_300px] flex-col rounded-2xl border p-5">
				<div class="mb-1.5 flex items-baseline justify-between"><h2 class="text-[15px] font-semibold">À venir</h2><a href="/schedules" class="text-positive text-[13px] hover:underline">Échéances</a></div>
				{#each (upcoming?.occurrences ?? []).filter((o) => !o.is_posted && !o.is_skipped).slice(0, 6) as o (o.schedule_id + o.date)}
					{@const dm = dayMonth(o.date)}
					<div class="border-border-soft flex items-center gap-3 border-t py-2.5">
						<span class="w-10 shrink-0 text-center"><span class="block text-base leading-none font-semibold">{dm.day}</span><span class="text-muted-foreground block text-[11px]">{dm.month}</span></span>
						<span class="min-w-0 flex-1"><span class="block truncate text-sm">{o.description ?? 'Échéance'}</span><span class="text-muted-foreground block text-xs">{o.category_id ? (categoryName.get(o.category_id) ?? '') : o.type === 'TRANSFER' ? 'Virement' : ''} · {o.auto_post ? 'automatique' : 'à confirmer'}</span></span>
						<span class="text-sm font-semibold"><Amount cents={o.amount} tone="signed" /></span>
					</div>
				{:else}
					<p class="text-muted-foreground py-4 text-sm">Aucune échéance dans les 30 jours.</p>
				{/each}
			</section>
		</div>

		<div class="flex flex-wrap items-start gap-4">
			<section aria-label="Observations" class="bg-card flex min-w-0 flex-[1_1_420px] flex-col gap-2.5 rounded-2xl border p-5">
				<h2 class="text-[15px] font-semibold">Observations du mois</h2>
				{#each insights?.insights ?? [] as insight (insight.id)}
					{@const msg = insightMessage(insight, insights?.as_of ?? '')}
					<div class="bg-muted flex items-start gap-3 rounded-xl p-3">
						<span class={cn('mt-1.5 size-2.5 shrink-0 rounded-full', msg.tone === 'warn' ? 'bg-negative-strong' : msg.tone === 'good' ? 'bg-primary' : 'bg-muted-foreground')}></span>
						<span class="min-w-0 flex-1"><span class="block text-sm font-semibold">{msg.title}</span><span class="text-subtle-foreground mt-0.5 block text-[13px]">{msg.body}</span></span>
						<span class="flex flex-col items-end gap-1">
							<a href={msg.href} class="text-positive text-[13px] whitespace-nowrap hover:underline">{msg.action}</a>
							<button type="button" class="text-muted-foreground text-xs hover:underline" onclick={() => dismissInsight(insight.id)}>Ignorer</button>
						</span>
					</div>
				{:else}
					<p class="text-muted-foreground flex items-center gap-2 text-sm"><Sparkles class="size-4" />Rien à signaler ce mois-ci.</p>
				{/each}
			</section>

			<section aria-label="Dernières transactions" class="bg-card min-w-0 flex-[1_1_420px] rounded-2xl border p-5">
				<div class="mb-1.5 flex items-baseline justify-between"><h2 class="text-[15px] font-semibold">Dernières transactions</h2><a href="/transactions" class="text-positive text-[13px] hover:underline">Tout voir</a></div>
				{#each recent as t (t.id)}
					<a href={`/transactions?open=${t.id}`} class="border-border-soft grid grid-cols-[64px_minmax(0,1fr)_auto] items-center gap-3 border-t py-2.5 text-sm">
						<span class="text-muted-foreground text-xs">{formatDate(t.date).slice(0, 5)}</span>
						<span class="min-w-0"><span class="block truncate">{(t.payee_id && payeeName.get(t.payee_id)) || t.description || 'Transaction'}</span><span class="text-muted-foreground block text-xs">{t.type === 'TRANSFER' ? 'Virement' : t.is_split ? `Ventilée (${t.splits.length})` : t.category_id ? categoryName.get(t.category_id) : 'Sans catégorie'}</span></span>
						<span class="font-semibold"><Amount cents={t.amount} tone="signed" /></span>
					</a>
				{:else}
					<p class="text-muted-foreground py-4 text-sm">Aucune transaction pour l’instant.</p>
				{/each}
			</section>
		</div>
	{/if}
</div>
